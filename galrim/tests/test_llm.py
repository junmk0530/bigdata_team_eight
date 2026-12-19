import os
import unittest
from unittest import mock

from galrim import compose, llm


def env(**values):
    return mock.patch.dict(os.environ, values, clear=True)


class ProviderTest(unittest.TestCase):
    def setUp(self):
        patcher = mock.patch.object(llm, "load_local_env", lambda: None)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_old_env_keeps_zai(self):
        with env(ZAI_API_KEY="k", ZAI_MODEL="m"):
            self.assertEqual(llm.provider(), "zai")
            self.assertEqual(llm.missing(), "")
            self.assertEqual(llm.label(), "Z.ai m")

    def test_explicit_provider_wins(self):
        with env(LLM_PROVIDER="cursor", ZAI_API_KEY="k", ZAI_MODEL="m", CURSOR_API_KEY="c"):
            self.assertEqual(llm.provider(), "cursor")
            self.assertEqual(llm.label(), "Cursor composer-2.5")

    def test_missing_key_is_named(self):
        with env(LLM_PROVIDER="openai", LLM_API_KEY="k"):
            self.assertIn("LLM_MODEL", llm.missing())
            self.assertFalse(compose.model_ready())

    def test_unknown_provider(self):
        with env(LLM_PROVIDER="foo"):
            self.assertIn("지원하지 않습니다", llm.missing())

    def test_nothing_set(self):
        with env():
            self.assertEqual(llm.provider(), "")
            self.assertEqual(llm.label(), "모델 미설정")
            result = compose.run_packed([{"source": "가"}, {"source": "나"}], "s")
            self.assertIn("LLM_PROVIDER", result["error"])

    def test_openai_uses_base_url(self):
        sent = {}

        def fake_chat(url, key, payload):
            sent.update(url=url, payload=payload)
            return '{"ok": true}'

        with env(LLM_PROVIDER="openai", LLM_API_KEY="k", LLM_MODEL="m", LLM_BASE_URL="http://localhost:11434/v1/"):
            with mock.patch.object(llm, "_chat", fake_chat):
                self.assertEqual(compose.call_model({"a": 1}, "p", retries=0), {"ok": True})
        self.assertEqual(sent["url"], "http://localhost:11434/v1/chat/completions")
        self.assertNotIn("thinking", sent["payload"])

    def test_client_error_is_not_retried(self):
        calls = []

        def fail(url, key, payload):
            calls.append(1)
            raise llm.LLMError("HTTP 401 bad")

        with env(ZAI_API_KEY="k", ZAI_MODEL="m"), mock.patch.object(llm, "_chat", fail):
            with self.assertRaises(llm.LLMError):
                compose.call_model({"a": 1}, "p", retries=2)
        self.assertEqual(len(calls), 1)

    def test_server_error_is_retried(self):
        calls = []

        def flaky(url, key, payload):
            calls.append(1)
            if len(calls) == 1:
                raise llm.LLMError("HTTP 503", retryable=True)
            return '{"ok": 1}'

        with env(ZAI_API_KEY="k", ZAI_MODEL="m"), mock.patch.object(llm, "_chat", flaky), \
                mock.patch.object(compose.time, "sleep", lambda _: None):
            self.assertEqual(compose.call_model({"a": 1}, "p", retries=1), {"ok": 1})
        self.assertEqual(len(calls), 2)


class RateLimitTest(unittest.TestCase):
    def test_wait_from_message(self):
        detail = '{"error":{"code":429,"details":[{"retryDelay":"23s"}]}}'
        self.assertEqual(llm.rate_limit_wait(429, detail, None), 23.0)

    def test_wait_from_header_and_cap(self):
        self.assertEqual(llm.rate_limit_wait(429, "x", "7"), 7.0)
        self.assertEqual(llm.rate_limit_wait(429, "x", "500"), llm.MAX_WAIT)

    def test_daily_quota_is_not_waited(self):
        self.assertEqual(llm.rate_limit_wait(429, "QuotaFailure RequestsPerDay", None), 0.0)

    def test_other_codes_do_not_wait(self):
        self.assertEqual(llm.rate_limit_wait(400, "x", None), 0.0)

    def test_rate_limit_waits_then_succeeds(self):
        calls, slept = [], []

        def limited(url, key, payload):
            calls.append(1)
            if len(calls) <= 2:
                raise llm.LLMError("HTTP 429", retryable=True, wait=9.0)
            return '{"ok": 1}'

        with env(ZAI_API_KEY="k", ZAI_MODEL="m"), mock.patch.object(llm, "_chat", limited), \
                mock.patch.object(compose.time, "sleep", slept.append), \
                mock.patch.object(llm, "load_local_env", lambda: None):
            self.assertEqual(compose.call_model({"a": 1}, "p", retries=1), {"ok": 1})
        self.assertEqual(slept, [9.0, 9.0])

    def test_health_check_does_not_wait(self):
        slept = []

        def limited(url, key, payload):
            raise llm.LLMError("HTTP 429", retryable=True, wait=9.0)

        with env(ZAI_API_KEY="k", ZAI_MODEL="m"), mock.patch.object(llm, "_chat", limited), \
                mock.patch.object(compose.time, "sleep", slept.append), \
                mock.patch.object(llm, "load_local_env", lambda: None):
            with self.assertRaises(llm.LLMError):
                compose.call_model({"a": 1}, "p", retries=0)
        self.assertEqual(slept, [])


if __name__ == "__main__":
    unittest.main()
