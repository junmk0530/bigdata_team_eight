import tempfile
import unittest
from pathlib import Path

from galrim import labelsync, store

SPLIT = {"real", "basis", "same", "unsupported"}
PAIR = {"same", "different"}


def make(tmp):
    return Path(tmp) / "t.db"


class LabelSyncTest(unittest.TestCase):
    def label(self, db, who, key="s1", label="real", at="2026-12-19T10:00:00"):
        store.save_split_label(key, who, "i1", "number", label, "메모", at, db)

    def test_export_only_named_annotator(self):
        with tempfile.TemporaryDirectory() as tmp:
            db = make(tmp)
            self.label(db, "kim")
            self.label(db, "lee", label="same")
            store.save_pair_label("p1", "kim", "same", "2026-12-19T10:00:00", db)
            out = labelsync.export_labels("kim", "now", db)
            self.assertEqual([r["label"] for r in out["splitLabels"]], ["real"])
            self.assertEqual(len(out["pairLabels"]), 1)
            self.assertEqual(labelsync.annotators(db), ["kim", "lee"])

    def test_roundtrip_between_two_databases(self):
        with tempfile.TemporaryDirectory() as tmp:
            src, dst = Path(tmp) / "a.db", Path(tmp) / "b.db"
            self.label(src, "kim", "s1", "real")
            self.label(src, "kim", "s2", "basis")
            store.save_pair_label("p1", "kim", "different", "2026-12-19T10:00:00", src)
            payload = labelsync.export_labels("kim", "now", src)
            stats = labelsync.import_labels(payload, {"s1", "s2"}, {"p1"}, SPLIT, PAIR, dst)
            self.assertEqual((stats["splitAdded"], stats["pairAdded"]), (2, 1))
            self.assertEqual(len(store.load_split_labels(dst)), 2)
            self.assertEqual(store.load_pair_labels(dst)[0]["label"], "different")

    def test_unknown_keys_and_bad_labels_are_filtered(self):
        with tempfile.TemporaryDirectory() as tmp:
            src, dst = Path(tmp) / "a.db", Path(tmp) / "b.db"
            self.label(src, "kim", "s1", "real")
            self.label(src, "kim", "zzz", "real")
            self.label(src, "kim", "s2", "nonsense")
            payload = labelsync.export_labels("kim", "now", src)
            stats = labelsync.import_labels(payload, {"s1", "s2"}, set(), SPLIT, PAIR, dst)
            self.assertEqual((stats["splitAdded"], stats["splitUnknown"], stats["invalid"]), (1, 1, 1))

    def test_later_label_wins_and_reimport_is_idempotent(self):
        with tempfile.TemporaryDirectory() as tmp:
            src, dst = Path(tmp) / "a.db", Path(tmp) / "b.db"
            self.label(dst, "kim", "s1", "basis", at="2026-12-19T12:00:00")
            self.label(src, "kim", "s1", "real", at="2026-12-19T09:00:00")
            self.label(src, "kim", "s2", "same", at="2026-12-19T09:00:00")
            payload = labelsync.export_labels("kim", "now", src)
            first = labelsync.import_labels(payload, {"s1", "s2"}, set(), SPLIT, PAIR, dst)
            self.assertEqual((first["splitAdded"], first["splitKept"]), (1, 1))
            labels = {row["splitKey"]: row["label"] for row in store.load_split_labels(dst)}
            self.assertEqual(labels, {"s1": "basis", "s2": "same"})
            second = labelsync.import_labels(payload, {"s1", "s2"}, set(), SPLIT, PAIR, dst)
            self.assertEqual((second["splitAdded"], second["splitKept"]), (0, 2))

    def test_rejects_wrong_format(self):
        with self.assertRaises(ValueError):
            labelsync.import_labels({"version": 9, "annotator": "x"}, set(), set(), SPLIT, PAIR)
        with self.assertRaises(ValueError):
            labelsync.import_labels({"version": 1, "annotator": " "}, set(), set(), SPLIT, PAIR)

    def test_different_annotators_stay_separate(self):
        with tempfile.TemporaryDirectory() as tmp:
            a, b, dst = Path(tmp) / "a.db", Path(tmp) / "b.db", Path(tmp) / "d.db"
            self.label(a, "kim", "s1", "real")
            self.label(b, "lee", "s1", "same")
            for db, who in ((a, "kim"), (b, "lee")):
                labelsync.import_labels(labelsync.export_labels(who, "now", db), {"s1"}, set(), SPLIT, PAIR, dst)
            rows = {row["annotator"]: row["label"] for row in store.load_split_labels(dst)}
            self.assertEqual(rows, {"kim": "real", "lee": "same"})


if __name__ == "__main__":
    unittest.main()
