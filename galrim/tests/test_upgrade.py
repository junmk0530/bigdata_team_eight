import tempfile
import unittest
from pathlib import Path

from galrim.analytics import summarize
from galrim.benchmark import compare_methods
from galrim.cluster import cluster_baseline, cluster_hybrid
from galrim.compose import accept_claims, parse_json_payload, verify_splits
from galrim.page import render_analytics
from galrim.store import (
    db_summary,
    latest_cluster_run,
    load_all_comparisons,
    load_window_articles,
    save_cluster_run,
    save_comparison_record,
    save_window_articles,
)

try:
    from sandbox import IsolatedData
except ImportError:
    from tests.sandbox import IsolatedData

_DATA = IsolatedData()


def setUpModule():
    _DATA.start()


def tearDownModule():
    _DATA.stop()


def _art(aid: str, title: str, source: str, cat: str = "정치") -> dict:
    return {
        "id": aid,
        "title": title,
        "summary": "",
        "body": title,
        "source": source,
        "category": cat,
        "publishedAt": "2026-12-02T01:00:00+00:00",
        "firstSeen": "2026-12-02T01:00:00+00:00",
        "url": "",
        "finalUrl": "",
        "bodyTried": True,
    }


class UpgradeTests(unittest.TestCase):
    def test_json_parser_recovers_fenced_and_wrapped_payload(self):
        wrapped = '설명입니다.\n```json\n{"splits": [], "ok": true}\n```'
        self.assertEqual(parse_json_payload(wrapped), {"splits": [], "ok": True})

    def test_accept_claims_filters_unknown_sources_and_invalid_tones(self):
        packed = [{"source": "한겨레", "title": "t", "text": "b"}]
        raw = {
            "claims": [
                {"source": "한겨레", "headline_angle": "재정 부담 우려", "tone": "우려·비판", "key_figures": ["825조"], "main_claim": "요지", "quoted_actor": "야당"},
                {"source": "없는매체", "headline_angle": "x", "tone": "이상한톤"},
            ]
        }
        claims = accept_claims(raw, packed)
        self.assertEqual(len(claims), 1)
        self.assertEqual(claims[0]["tone"], "우려·비판")
        self.assertEqual(claims[0]["keyFigures"], ["825조"])

    def test_verify_splits_counts_passed_and_dropped_and_preserves_type(self):
        packed = [
            {"source": "조선일보", "title": "예산안", "text": "여당은 민생 예산 확충의 성과라고 강조했다."},
            {"source": "한겨레", "title": "예산안", "text": "야당은 지역화폐 삭감과 재정 불균형을 비판했다."},
        ]
        raw = {
            "splits": [
                {
                    "type": "framing",
                    "topic": "예산안 평가 각도",
                    "text": "조선일보는 민생 성과, 한겨레는 삭감 비판을 강조했다.",
                    "sides": [
                        {"source": "조선일보", "sentence": "여당은 민생 예산 확충의 성과라고 강조했다.", "raw": "민생 예산 확충의 성과"},
                        {"source": "한겨레", "sentence": "야당은 지역화폐 삭감과 재정 불균형을 비판했다.", "raw": "지역화폐 삭감"},
                    ],
                },
                {
                    "type": "number",
                    "topic": "허위 인용",
                    "text": "999조원 차이",
                    "sides": [
                        {"source": "조선일보", "sentence": "원문에 없는 문장", "raw": "999조원"},
                        {"source": "한겨레", "sentence": "야당은 지역화폐 삭감과 재정 불균형을 비판했다.", "raw": "삭감"},
                    ],
                },
            ]
        }
        kept, stats = verify_splits(raw, packed)
        self.assertEqual(len(kept), 1)
        self.assertEqual(kept[0]["type"], "framing")
        self.assertEqual(stats, {"checked": 2, "passed": 1, "dropped": 1, "reasons": {"quote": 1}})

    def test_hybrid_upgma_splits_chained_events_unlike_union_find(self):
        # Two distinct sub-events linked by a single bridge article sharing two words with each side
        articles = [
            _art("a1", "여야 예산안 감액 협상 합의", "연합뉴스"),
            _art("a2", "여야 예산안 감액 협상 타결", "조선일보"),
            _art("a3", "여야 예산안 감액 협상 본회의", "한겨레"),
            _art("br", "여야 예산안 지역화폐 국채 발행", "경향신문"),
            _art("b1", "국채 발행 축소 미래대응기금 재원", "한국경제"),
            _art("b2", "국채 발행 축소 미래대응기금 활용", "매일경제"),
            _art("b3", "국채 발행 축소 미래대응기금 확대", "머니투데이"),
        ]
        tokens = [
            {"여야", "예산안", "감액", "협상", "합의"},
            {"여야", "예산안", "감액", "협상", "타결"},
            {"여야", "예산안", "감액", "협상", "본회의"},
            {"여야", "예산안", "국채", "발행", "축소"},
            {"국채", "발행", "축소", "미래대응기금", "재원"},
            {"국채", "발행", "축소", "미래대응기금", "활용"},
            {"국채", "발행", "축소", "미래대응기금", "확대"},
        ]
        base_groups, _ = cluster_baseline(articles, tokens)
        hyb_groups, report = compare_methods(articles, tokens)
        self.assertEqual(base_groups[0]["size"], 7)
        self.assertLess(hyb_groups[0]["size"], 7)
        self.assertGreater(report["hybrid"]["weightedCohesion"], report["baseline"]["weightedCohesion"])

    def test_sqlite_store_roundtrip_and_analytics_render(self):
        with tempfile.TemporaryDirectory() as tmp:
            db = Path(tmp) / "test.db"
            save_window_articles({"1": _art("1", "기사1", "KBS"), "2": _art("2", "기사2", "MBC")}, db_path=db)
            loaded = load_window_articles(db_path=db)
            self.assertEqual(set(loaded), {"1", "2"})

            save_comparison_record(
                "i-1",
                {
                    "stamp": "abc",
                    "splits": [{"type": "number", "topic": "액수", "text": "차이", "sides": []}],
                    "claims": [{"source": "KBS", "tone": "사실전달"}],
                    "error": "",
                    "model": "zai",
                    "at": "2026-12-02T01:00:00+00:00",
                    "latencyMs": 1200,
                    "verification": {"checked": 2, "passed": 1, "dropped": 1},
                },
                db_path=db,
            )
            comps = load_all_comparisons(db_path=db)
            self.assertEqual(comps["i-1"]["verification"]["dropped"], 1)

            save_cluster_run("2026-12-02T01:00:00+00:00", 100, {"maxClusterSize": 50}, {"maxClusterSize": 12}, db_path=db)
            latest = latest_cluster_run(db_path=db)
            self.assertEqual(latest["hybrid"]["maxClusterSize"], 12)
            self.assertEqual(db_summary(db_path=db)["windowArticles"], 2)

        html = render_analytics({"issues": [], "windowCount": 0, "bodyCount": 0, "categoryCounts": {}})
        self.assertIn("갈림길 분석 리포트", html)
        self.assertIn("AI 다단계 비교", html)
        self.assertIsInstance(summarize({}), dict)


if __name__ == "__main__":
    unittest.main()
