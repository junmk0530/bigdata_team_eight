import unittest
from unittest import mock

from galrim import health
from galrim.compose import issue_stamp, keep_previous, resolve_comparison


def _issue(*bodies: tuple[str, str, str]) -> dict:
    return {
        "id": "i-1",
        "articles": [{"id": aid, "source": source, "title": "", "summary": "", "body": body} for aid, source, body in bodies],
    }


SPLIT = {
    "type": "number",
    "sides": [
        {"source": "뉴시스", "sentence": "축소 규모는 17조7000억원이다."},
        {"source": "뉴스핌", "sentence": "축소 규모는 17조5000억원이다."},
    ],
}


class FallbackTests(unittest.TestCase):
    def test_same_stamp_is_returned_as_is(self):
        issue = _issue(("a", "뉴시스", "축소 규모는 17조7000억원이다."))
        saved = {"stamp": issue_stamp(issue), "splits": [], "error": ""}
        self.assertIs(resolve_comparison(saved, issue), saved)

    def test_changed_group_keeps_result_when_quotes_survive(self):
        issue = _issue(
            ("a", "뉴시스", "축소 규모는 17조7000억원이다."),
            ("b", "뉴스핌", "정부는 축소 규모는 17조5000억원이다. 라고 밝혔다."),
            ("c", "KBS", "새로 들어온 기사"),
        )
        saved = {"stamp": "old", "splits": [SPLIT], "error": ""}
        resolved = resolve_comparison(saved, issue)
        self.assertTrue(resolved["stale"])

    def test_changed_group_drops_result_when_a_quote_is_gone(self):
        issue = _issue(("a", "뉴시스", "축소 규모는 17조7000억원이다."), ("c", "KBS", "다른 기사"))
        saved = {"stamp": "old", "splits": [SPLIT], "error": ""}
        self.assertIsNone(resolve_comparison(saved, issue))

    def test_failed_call_does_not_replace_saved_splits(self):
        saved = {"i-1": {"stamp": "s", "splits": [SPLIT], "error": ""}}
        with mock.patch("galrim.compose.load_comparisons", return_value=saved):
            self.assertIsNotNone(keep_previous("i-1", {"error": "모델을 부르지 못했습니다. (HTTP 429 1113)"}))
            self.assertIsNone(keep_previous("i-1", {"error": ""}))
            self.assertIsNone(keep_previous("i-2", {"error": "모델을 부르지 못했습니다."}))

    def test_health_note_maps_balance_error(self):
        health.note({"error": "모델을 부르지 못했습니다. (HTTP 429 {\"code\":\"1113\"})"})
        state = health.status()
        self.assertFalse(state["ok"])
        self.assertIn("잔액", state["message"])
        health.note({"error": "비교할 언론사가 두 곳 미만입니다."})
        self.assertFalse(health.status()["ok"])
        health.note({"error": ""})
        self.assertTrue(health.status()["ok"])


if __name__ == "__main__":
    unittest.main()
