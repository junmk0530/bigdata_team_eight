import tempfile
import unittest
from pathlib import Path

from galrim import plant, store


def issue(text, title="제목"):
    return {"articles": [{"id": "1", "source": "가", "title": title, "body": text, "summary": ""}]}


class NumberTest(unittest.TestCase):
    def test_skips_dates_and_small_numbers(self):
        text = "2026년 12월 19일 오후 3시에 5명이 모였고 1,200명이 참석했다."
        self.assertEqual(plant.find_number(text), "1,200")

    def test_skips_year_like_without_comma(self):
        self.assertEqual(plant.find_number("2025 대회에서 40점을 냈다"), "40")

    def test_none_when_nothing_to_plant(self):
        self.assertIsNone(plant.find_number("3월 5일 7시 2명"))

    def test_altered_keeps_format(self):
        self.assertEqual(plant.altered("1,200"), "1,800")
        self.assertEqual(plant.altered("40"), "60")
        self.assertEqual(plant.altered("12.4"), "18.6")
        self.assertEqual(plant.altered("31"), "46")

    def test_replace_does_not_touch_longer_numbers(self):
        out = plant.replace_number("40명, 140명, 40.5%, 40", "40", "60")
        self.assertEqual(out, "60명, 140명, 40.5%, 60")


class PackTest(unittest.TestCase):
    def test_pack_changes_only_the_number(self):
        packed, info = plant.plant_pack(issue("참석자는 1,200명이었고 1,200명 모두 환영했다.", "1,200명 참석"))
        self.assertEqual([row["source"] for row in packed], [plant.ORIGINAL, plant.PLANTED])
        self.assertEqual(info["original"], "1,200")
        self.assertEqual(info["altered"], "1,800")
        self.assertIn("1,200", packed[0]["text"])
        self.assertNotIn("1,200", packed[1]["text"])
        self.assertEqual(packed[1]["text"].count("1,800"), 2)
        self.assertEqual(packed[1]["title"], "1,800명 참석")
        self.assertEqual(packed[0]["text"].replace("1,200", "1,800"), packed[1]["text"])

    def test_no_number_returns_none(self):
        self.assertIsNone(plant.plant_pack(issue("숫자가 없는 기사")))


def comp(splits=None, checked=0, error=""):
    return {"splits": splits or [], "error": error, "verification": {"checked": checked, "passed": len(splits or [])}}


def split(a, b):
    return {"sides": [
        {"source": plant.ORIGINAL, "raw": a, "sentence": f"참석자는 {a}명"},
        {"source": plant.PLANTED, "raw": b, "sentence": f"참석자는 {b}명"},
    ]}


class JudgeTest(unittest.TestCase):
    info = {"original": "1,200", "altered": "1,800"}

    def test_strict(self):
        self.assertEqual(plant.judge(comp([split("1,200", "1,800")], 1), self.info), "strict")
        self.assertEqual(plant.judge(comp([split("1200", "1800")], 1), self.info), "strict")

    def test_loose_when_other_split(self):
        self.assertEqual(plant.judge(comp([split("높다", "낮다")], 1), self.info), "loose")

    def test_miss_dropped_error(self):
        self.assertEqual(plant.judge(comp(), self.info), "miss")
        self.assertEqual(plant.judge(comp(checked=2, error="모델이 고른 갈림이 원문 인용 대조를 통과하지 못해 올리지 않았습니다."), self.info), "dropped")
        self.assertEqual(plant.judge(comp(error="모델을 부르지 못했습니다. (HTTP 429)"), self.info), "error")

    def test_reversed_roles_are_not_strict(self):
        self.assertEqual(plant.judge(comp([split("1,800", "1,200")], 1), self.info), "loose")


class ReportTest(unittest.TestCase):
    def test_report_excludes_errors_from_denominator(self):
        rows = [{"model": "m", "promptId": "p1", "status": s} for s in ("strict", "strict", "loose", "miss", "error")]
        entry = plant.report(rows)["m · 프롬프트 p1"]
        self.assertEqual(entry["runs"], 4)
        self.assertEqual(entry["strictPct"], 50.0)
        self.assertEqual(entry["anySplitPct"], 75.0)

    def test_report_separates_prompt_versions(self):
        rows = [
            {"model": "m", "promptId": "old", "status": "dropped"},
            {"model": "m", "promptId": "new", "status": "strict"},
            {"model": "m", "status": "miss"},
        ]
        report = plant.report(rows)
        self.assertEqual(set(report), {"m · 프롬프트 old", "m · 프롬프트 new", "m · 프롬프트 ?"})
        self.assertEqual(report["m · 프롬프트 new"]["strictPct"], 100.0)
        self.assertEqual(report["m · 프롬프트 old"]["strictPct"], 0.0)

    def test_store_roundtrip(self):
        with tempfile.TemporaryDirectory() as tmp:
            db = Path(tmp) / "t.db"
            store.save_plant_run("t", "1", "m", {"original": "40", "altered": "60"}, "strict", comp([split("40", "60")], 1), db)
            store.save_plant_run("t", "2", "m", {"original": "1", "altered": "2"}, "miss", comp(), db, prompt_id="abc")
            self.assertEqual(store.label_old_plant_runs("old", db), 1)
            rows = store.load_plant_runs(db)
        self.assertEqual((rows[0]["status"], rows[0]["original"], rows[0]["altered"]), ("strict", "40", "60"))
        self.assertEqual([row["promptId"] for row in rows], ["old", "abc"])


if __name__ == "__main__":
    unittest.main()
