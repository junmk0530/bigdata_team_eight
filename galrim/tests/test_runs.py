import tempfile
import unittest
from pathlib import Path
from unittest import mock

from galrim import runs, store


def rec(stamp="s", splits=0, error="", model="m", latency=1000, checked=None, reasons=None):
    return {
        "stamp": stamp, "error": error, "model": model, "latencyMs": latency, "claims": [{}, {}],
        "splits": [{"type": "number"}] * splits,
        "verification": {"checked": checked if checked is not None else splits, "passed": splits, "reasons": reasons or {}},
    }


class RunsTest(unittest.TestCase):
    def test_summarize(self):
        data = {
            "a": rec(splits=2, checked=3, reasons={"quote": 1}),
            "b": rec(splits=0),
            "c": rec(error="x"),
        }
        row = runs.summarize(data)
        self.assertEqual((row["issues"], row["ok"], row["errors"]), (3, 2, 1))
        self.assertEqual((row["withSplit"], row["splits"]), (1, 2))
        self.assertEqual(row["detectRate"], 0.5)
        self.assertEqual((row["proposed"], row["passed"]), (3, 2))
        self.assertEqual(row["dropReasons"], {"quote": 1})

    def test_pairwise_uses_same_input_only(self):
        a = {"1": rec(splits=1), "2": rec(), "3": rec(splits=1), "4": rec(stamp="old", splits=1), "5": rec(error="x")}
        b = {"1": rec(splits=2), "2": rec(), "3": rec(), "4": rec(stamp="new", splits=1), "5": rec(splits=1)}
        pair = runs.pairwise(a, b)
        self.assertEqual(pair["sameInputIssues"], 3)
        self.assertEqual((pair["both"], pair["onlyA"], pair["onlyB"], pair["neither"]), (1, 1, 0, 1))
        self.assertEqual(pair["sharedTypeIssues"], 1)
        self.assertAlmostEqual(pair["agreement"], 2 / 3, places=3)

    def test_kappa(self):
        self.assertEqual(runs.kappa(5, 0, 0, 5), 1.0)
        self.assertEqual(runs.kappa(0, 5, 5, 0), -1.0)
        self.assertIsNone(runs.kappa(0, 0, 0, 0))
        self.assertIsNone(runs.kappa(4, 0, 0, 0))

    def test_slug(self):
        self.assertEqual(runs.slug("OpenAI 호환 gemini-3.5-flash-lite"), "openai-gemini-3.5-flash-lite")
        self.assertEqual(runs.slug("Cursor composer-2.5"), "cursor-composer-2.5")


class StoreTest(unittest.TestCase):
    def test_runs_do_not_overwrite_each_other(self):
        with tempfile.TemporaryDirectory() as tmp:
            db = Path(tmp) / "t.db"
            store.save_run_record("a", "1", rec(splits=1), "t", db)
            store.save_run_record("b", "1", rec(splits=0), "t", db)
            store.save_run_record("a", "2", rec(splits=2), "t", db)
            self.assertEqual(store.list_runs(db), {"a": 2, "b": 1})
            self.assertEqual(len(store.load_run("a", db)["1"]["splits"]), 1)
            self.assertEqual(len(store.load_run("b", db)["1"]["splits"]), 0)
            store.save_run_record("a", "1", rec(splits=3), "t", db)
            self.assertEqual(len(store.load_run("a", db)["1"]["splits"]), 3)


class PromoteTest(unittest.TestCase):
    def test_use_run_skips_errors_and_strips_meta(self):
        saved = {}
        data = {"1": rec(splits=1) | {"issue": {"headline": "h"}}, "2": rec(error="x")}
        with mock.patch.object(runs, "load_run", lambda tag: data), \
                mock.patch.object(runs, "save_comparison", lambda issue_id, comp: saved.update({issue_id: comp})):
            self.assertEqual(runs.use_run("t"), 1)
        self.assertEqual(list(saved), ["1"])
        self.assertNotIn("issue", saved["1"])

    def test_snapshot_filters_by_model_prefix(self):
        copied = {}
        active = {"1": rec(model="Cursor composer-2.5"), "2": rec(model="OpenAI 호환 gemini"), "3": rec(model="zai")}
        with mock.patch.object(runs, "load_comparisons", lambda: active), \
                mock.patch.object(runs, "save_run_record", lambda tag, iid, comp, at: copied.update({iid: tag})):
            self.assertEqual(runs.snapshot_active("t", "cursor"), 1)
        self.assertEqual(copied, {"1": "t"})


if __name__ == "__main__":
    unittest.main()
