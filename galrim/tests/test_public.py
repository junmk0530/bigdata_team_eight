import http.client
import threading
import unittest
from http.server import ThreadingHTTPServer
from unittest import mock

from galrim import mode, page, web
from galrim.mode import CompareLimiter

try:
    from sandbox import IsolatedData
except ImportError:
    from tests.sandbox import IsolatedData

_DATA = IsolatedData()


def setUpModule():
    _DATA.start()


def tearDownModule():
    _DATA.stop()


class Clock:
    def __init__(self, start=1_800_000_000.0):
        self.now = start

    def __call__(self):
        return self.now


class LimiterTest(unittest.TestCase):
    def test_per_visitor_interval(self):
        clock = Clock()
        limiter = CompareLimiter(90, 100, clock)
        self.assertTrue(limiter.begin("a")[0])
        limiter.finish()
        allowed, reason = limiter.begin("a")
        self.assertFalse(allowed)
        self.assertIn("90초", reason)
        self.assertTrue(limiter.begin("b")[0])  # 다른 방문자는 바로 가능
        limiter.finish()
        clock.now += 91
        self.assertTrue(limiter.begin("a")[0])

    def test_one_at_a_time(self):
        limiter = CompareLimiter(0, 100, Clock())
        self.assertTrue(limiter.begin("a")[0])
        allowed, reason = limiter.begin("b")
        self.assertFalse(allowed)
        self.assertIn("진행 중", reason)
        limiter.finish()
        self.assertTrue(limiter.begin("b")[0])

    def test_daily_cap_survives_changing_visitor_names(self):
        clock = Clock()
        limiter = CompareLimiter(0, 3, clock)
        for index in range(3):
            self.assertTrue(limiter.begin(f"v{index}")[0])
            limiter.finish()
        allowed, reason = limiter.begin("fresh-ip")
        self.assertFalse(allowed)
        self.assertIn("한도", reason)
        self.assertEqual(limiter.remaining(), 0)
        clock.now += 86400  # 다음 날(KST)이면 다시 열린다
        self.assertTrue(limiter.begin("v0")[0])

    def test_rejected_attempts_do_not_consume_quota(self):
        limiter = CompareLimiter(90, 2, Clock())
        self.assertTrue(limiter.begin("a")[0])
        limiter.finish()
        for _ in range(5):
            self.assertFalse(limiter.begin("a")[0])
        self.assertEqual(limiter.remaining(), 1)


def start_server():
    server = ThreadingHTTPServer(("127.0.0.1", 0), web.Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server


def request(server, method, path, headers=None):
    conn = http.client.HTTPConnection("127.0.0.1", server.server_address[1], timeout=10)
    conn.request(method, path, headers=headers or {}, body=b"" if method == "POST" else None)
    response = conn.getresponse()
    body = response.read().decode("utf-8")
    status, location = response.status, response.getheader("Location")
    conn.close()
    return status, body, location


class PublicServerTest(unittest.TestCase):
    def setUp(self):
        self.env = mock.patch.dict("os.environ", {"GALRIM_PUBLIC": "1"})
        self.env.start()
        self.patches = [
            mock.patch.object(web, "load", return_value=None),
            mock.patch.object(web, "LIMITER", CompareLimiter(90, 100, Clock())),
        ]
        for patch in self.patches:
            patch.start()
        self.server = start_server()

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        for patch in self.patches:
            patch.stop()
        self.env.stop()

    def test_internal_routes_are_closed(self):
        for path in ("/review", "/review/pairs", "/review?who=x"):
            self.assertEqual(request(self.server, "GET", path)[0], 404, path)
        for path in ("/refresh", "/health", "/review/split", "/review/pair"):
            self.assertEqual(request(self.server, "POST", path)[0], 403, path)

    def test_public_pages_still_open(self):
        for path in ("/", "/analytics", "/api/summary"):
            self.assertEqual(request(self.server, "GET", path)[0], 200, path)

    def test_compare_is_rate_limited_per_visitor(self):
        fresh = {"splits": [], "error": ""}
        with mock.patch.object(web, "find", return_value={"id": "i-1"}), \
                mock.patch.object(web, "comparison_for", return_value=None), \
                mock.patch.object(web, "ask", return_value=fresh) as ask, \
                mock.patch.object(web.health, "note"):
            first = request(self.server, "POST", "/issue/i-1/compare", {"X-Forwarded-For": "1.1.1.1"})
            second = request(self.server, "POST", "/issue/i-1/compare", {"X-Forwarded-For": "1.1.1.1"})
            other = request(self.server, "POST", "/issue/i-1/compare", {"X-Forwarded-For": "2.2.2.2"})
        self.assertEqual(first[0], 303)
        self.assertEqual(second[0], 429)
        self.assertIn("90초", second[1])
        self.assertEqual(other[0], 303)
        self.assertEqual(ask.call_count, 2)

    def test_saved_analysis_is_never_overwritten_or_billed(self):
        with mock.patch.object(web, "find", return_value={"id": "i-1"}), \
                mock.patch.object(web, "comparison_for", return_value={"splits": [{"type": "number"}]}), \
                mock.patch.object(web, "ask") as ask:
            status, _, location = request(self.server, "POST", "/issue/i-1/compare")
        self.assertEqual((status, location), (303, "/issue/i-1"))
        ask.assert_not_called()
        self.assertEqual(web.LIMITER.remaining(), 100)

    def test_failed_call_releases_the_slot(self):
        with mock.patch.object(web, "find", return_value={"id": "i-1"}), \
                mock.patch.object(web, "comparison_for", return_value=None), \
                mock.patch.object(web, "ask", side_effect=RuntimeError("boom")):
            self.assertEqual(request(self.server, "POST", "/issue/i-1/compare")[0], 502)
        self.assertTrue(web.LIMITER.begin("someone-else")[0])


class LocalServerTest(unittest.TestCase):
    def test_local_mode_keeps_everything_open(self):
        with mock.patch.dict("os.environ", {"GALRIM_PUBLIC": ""}), mock.patch.object(web, "load", return_value=None):
            server = start_server()
            try:
                self.assertEqual(request(server, "GET", "/review")[0], 200)
            finally:
                server.shutdown()
                server.server_close()


class PublicPageTest(unittest.TestCase):
    def test_nav_hides_internal_links_in_public_mode(self):
        with mock.patch.dict("os.environ", {"GALRIM_PUBLIC": "1"}):
            html = page.render_message("t", "m", None)
        self.assertNotIn("/review", html)
        self.assertNotIn("action='/refresh'", html)
        self.assertIn("분석 리포트", html)

    def test_nav_shows_internal_links_locally(self):
        with mock.patch.dict("os.environ", {"GALRIM_PUBLIC": ""}):
            html = page.render_message("t", "m", None)
        self.assertIn("/review", html)
        self.assertIn("action='/refresh'", html)

    def test_public_flag_parsing(self):
        for value, expected in (("1", True), ("true", True), ("YES", True), ("0", False), ("", False)):
            with mock.patch.dict("os.environ", {"GALRIM_PUBLIC": value}):
                self.assertEqual(mode.public(), expected, value)


if __name__ == "__main__":
    unittest.main()
