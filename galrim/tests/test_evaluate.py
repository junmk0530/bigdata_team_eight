import tempfile
import unittest
from pathlib import Path
from unittest import mock

from galrim.compose import CONTROL_SOURCES, control_pack, verify_splits
from galrim.evaluate import (
    control_report,
    fleiss_kappa,
    majority,
    pair_report,
    review_queue,
    split_key,
    split_report,
)
from galrim.page import render_review, render_review_pairs
from galrim.store import load_pair_labels, load_split_labels, save_pair_label, save_split_label

PACKED = [
    {"source": "뉴시스", "title": "국고채", "text": "국고채 발행 규모를 17조7000억원 줄였다."},
    {"source": "뉴스핌", "title": "국고채", "text": "국고채 발행 규모를 17조5000억원 줄였다."},
]


def _split(raw_left: str, raw_right: str) -> dict:
    return {
        "type": "number",
        "topic": "국고채 축소 폭",
        "basis": "같은 정부안의 같은 항목",
        "text": "",
        "sides": [
            {"source": "뉴시스", "sentence": "국고채 발행 규모를 17조7000억원 줄였다.", "raw": raw_left},
            {"source": "뉴스핌", "sentence": "국고채 발행 규모를 17조5000억원 줄였다.", "raw": raw_right},
        ],
    }


class VerifyRuleTests(unittest.TestCase):
    def test_keeps_differing_raws_and_basis(self):
        kept, stats = verify_splits({"splits": [_split("17조7000억원", "17조5000억원")]}, PACKED)
        self.assertEqual(len(kept), 1)
        self.assertEqual(kept[0]["basis"], "같은 정부안의 같은 항목")
        self.assertEqual(stats["dropped"], 0)

    def test_drops_empty_raw(self):
        kept, stats = verify_splits({"splits": [_split("17조7000억원", "")]}, PACKED)
        self.assertIsNone(kept)
        self.assertEqual(stats["reasons"], {"raw": 1})

    def test_drops_identical_raws(self):
        kept, stats = verify_splits({"splits": [_split("국고채 발행", "국고채 발행")]}, PACKED)
        self.assertIsNone(kept)
        self.assertEqual(stats["reasons"], {"sameRaw": 1})

    def test_control_pack_duplicates_one_article(self):
        issue = {"articles": [
            {"id": "1", "source": "KBS", "title": "t", "body": "본문 하나"},
            {"id": "2", "source": "MBC", "title": "t", "body": "조금 더 긴 본문 둘"},
        ]}
        packed = control_pack(issue)
        self.assertEqual([row["source"] for row in packed], list(CONTROL_SOURCES))
        self.assertEqual(packed[0]["text"], packed[1]["text"])
        self.assertEqual(packed[0]["text"], "조금 더 긴 본문 둘")


class AgreementTests(unittest.TestCase):
    def test_majority_ignores_ties(self):
        self.assertEqual(majority(["real", "real", "basis"]), "real")
        self.assertIsNone(majority(["real", "basis"]))
        self.assertIsNone(majority([]))

    def test_fleiss_kappa_extremes(self):
        self.assertEqual(fleiss_kappa([["a", "a"], ["b", "b"]]), 1.0)
        self.assertEqual(fleiss_kappa([["a", "b"], ["a", "b"]]), -1.0)
        self.assertIsNone(fleiss_kappa([["a"]]))

    def test_split_report_precision_by_type(self):
        labels = [
            {"splitKey": "k1", "annotator": "가", "type": "number", "label": "real"},
            {"splitKey": "k1", "annotator": "나", "type": "number", "label": "real"},
            {"splitKey": "k2", "annotator": "가", "type": "number", "label": "basis"},
            {"splitKey": "k2", "annotator": "나", "type": "number", "label": "basis"},
            {"splitKey": "k3", "annotator": "가", "type": "framing", "label": "real"},
            {"splitKey": "k3", "annotator": "나", "type": "framing", "label": "unsupported"},
        ]
        report = split_report(labels)
        number = next(row for row in report["types"] if row["type"] == "number")
        self.assertEqual(number["precisionPct"], 50.0)
        self.assertEqual(report["undecided"], 1)
        self.assertEqual(report["annotators"], ["가", "나"])

    def test_pair_report_weights_strata_by_population(self):
        samples = [
            {"pairKey": "a|b", "stratum": "both", "stratumSize": 100, "leftId": "a", "rightId": "b", "cosine": 0.5},
            {"pairKey": "c|d", "stratum": "baselineOnly", "stratumSize": 900, "leftId": "c", "rightId": "d", "cosine": 0.2},
            {"pairKey": "e|f", "stratum": "neither", "stratumSize": 50, "leftId": "e", "rightId": "f", "cosine": 0.1},
        ]
        labels = [
            {"pairKey": "a|b", "annotator": "가", "label": "same"},
            {"pairKey": "c|d", "annotator": "가", "label": "different"},
            {"pairKey": "e|f", "annotator": "가", "label": "same"},
        ]
        report = pair_report(samples, labels)
        self.assertEqual(report["baseline"]["precision"], 0.1)
        self.assertEqual(report["hybrid"]["precision"], 1.0)
        self.assertEqual(report["hybrid"]["recall"], round(100 / 150, 3))

    def test_control_report_ignores_failed_calls(self):
        runs = [
            {"checked": 0, "passed": 0, "error": ""},
            {"checked": 2, "passed": 1, "error": ""},
            {"checked": 0, "passed": 0, "error": "모델을 부르지 못했습니다."},
        ]
        report = control_report(runs)
        self.assertEqual(report["runs"], 2)
        self.assertEqual(report["falsePositivePct"], 50.0)

    def test_control_report_groups_by_model_and_prompt(self):
        runs = [
            {"checked": 1, "passed": 1, "error": "", "model": "A", "promptId": "p1"},
            {"checked": 0, "passed": 0, "error": "", "model": "A", "promptId": "p1"},
            {"checked": 0, "passed": 0, "error": "", "model": "B", "promptId": "p1"},
            {"checked": 0, "passed": 0, "error": ""},
        ]
        report = control_report(runs)
        self.assertEqual(report["runs"], 4)
        self.assertEqual(report["byModel"]["A · 프롬프트 p1"]["falsePositivePct"], 50.0)
        self.assertEqual(report["byModel"]["B · 프롬프트 p1"]["falsePositivePct"], 0.0)
        self.assertIn("? · 프롬프트 ?", report["byModel"])


class ReviewStoreTests(unittest.TestCase):
    def test_labels_roundtrip_and_overwrite(self):
        with tempfile.TemporaryDirectory() as tmp:
            db = Path(tmp) / "t.db"
            save_split_label("k1", "가", "i-1", "number", "basis", "", "t", db_path=db)
            save_split_label("k1", "가", "i-1", "number", "real", "재확인", "t", db_path=db)
            save_pair_label("a|b", "나", "same", "t", db_path=db)
            labels = load_split_labels(db_path=db)
            self.assertEqual(len(labels), 1)
            self.assertEqual(labels[0]["label"], "real")
            self.assertEqual(load_pair_labels(db_path=db)[0]["label"], "same")

    def test_split_key_ignores_side_order(self):
        split = _split("17조7000억원", "17조5000억원")
        flipped = dict(split, sides=list(reversed(split["sides"])))
        self.assertEqual(split_key("i-1", split), split_key("i-1", flipped))

    def test_split_key_separates_splits_quoting_the_same_sentences(self):
        # 실제 데이터에서 S&P500과 다우존스30 갈림이 같은 문장을 인용해 키가 겹쳤다.
        first = dict(_split("17조7000억원", "17조5000억원"), topic="S&P500 마감")
        second = dict(first, topic="다우존스30 마감")
        self.assertNotEqual(split_key("i-1", first), split_key("i-1", second))
        changed_raw = dict(first, sides=[dict(side, raw=side["raw"] + "x") for side in first["sides"]])
        self.assertNotEqual(split_key("i-1", first), split_key("i-1", changed_raw))

    def test_review_queue_collapses_exact_duplicates(self):
        split = _split("17조7000억원", "17조5000억원")
        issue = {"id": "i-1", "headline": "h", "articles": []}
        with mock.patch("galrim.evaluate.load_comparisons", return_value={"i-1": {}}), \
                mock.patch("galrim.evaluate.resolve_comparison", return_value={"splits": [split, dict(split)]}):
            queue = review_queue({"issues": [issue]})
        self.assertEqual(len(queue), 1)

    def test_review_pages_render_blind(self):
        issue = {"id": "i-1", "headline": "국고채", "articles": []}
        split = _split("17조7000억원", "17조5000억원")
        others = [{"splitKey": split_key("i-1", split), "annotator": "나", "label": "basis", "note": "", "type": "number"}]
        html = render_review(None, "가", [{"key": split_key("i-1", split), "issue": issue, "split": split}], others)
        self.assertIn("국고채 축소 폭", html)
        self.assertNotIn("checked", html)
        pairs = render_review_pairs(None, "가", [], {}, [])
        self.assertIn("sample-pairs", pairs)


if __name__ == "__main__":
    unittest.main()
