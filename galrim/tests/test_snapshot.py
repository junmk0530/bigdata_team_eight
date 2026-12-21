import sqlite3
import tempfile
import unittest
import zipfile
from contextlib import closing
from pathlib import Path

from galrim import snapshot


def _fill(data: Path) -> None:
    data.mkdir(parents=True)
    with closing(sqlite3.connect(data / "galrim.db")) as db:
        db.execute("CREATE TABLE t (v TEXT)")
        db.execute("INSERT INTO t VALUES ('기사')")
        db.commit()
    for name in snapshot.JSON_FILES:
        (data / name).write_text('{"name": "%s"}' % name, encoding="utf-8")


class SnapshotTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.archive = self.root / "snap" / "data.zip"
        _fill(self.root / "src")
        snapshot.pack(self.root / "src", self.archive)

    def tearDown(self):
        self.temp.cleanup()

    def test_round_trip(self):
        target = self.root / "dst"
        manifest = snapshot.restore(target, self.archive)
        self.assertEqual(set(manifest["files"]), set(snapshot.FILES))
        with closing(sqlite3.connect(target / "galrim.db")) as db:
            self.assertEqual(db.execute("SELECT v FROM t").fetchone()[0], "기사")
        self.assertIn("live.json", (target / "live.json").read_text(encoding="utf-8"))

    def test_refuses_to_overwrite_without_force(self):
        target = self.root / "dst"
        snapshot.restore(target, self.archive)
        with self.assertRaises(FileExistsError):
            snapshot.restore(target, self.archive)
        snapshot.restore(target, self.archive, force=True)

    def test_overwrites_db_without_articles(self):
        target = self.root / "dst"
        target.mkdir()
        with closing(sqlite3.connect(target / "galrim.db")) as db:
            db.execute("CREATE TABLE articles (id TEXT)")
            db.commit()
        snapshot.restore(target, self.archive)
        with closing(sqlite3.connect(target / "galrim.db")) as db:
            self.assertEqual(db.execute("SELECT v FROM t").fetchone()[0], "기사")

    def test_detects_tampered_file(self):
        tampered = self.root / "bad.zip"
        with zipfile.ZipFile(self.archive) as source, zipfile.ZipFile(tampered, "w") as target:
            for info in source.infolist():
                body = source.read(info)
                target.writestr(info.filename, b"{}" if info.filename == "live.json" else body)
        with self.assertRaises(ValueError):
            snapshot.restore(self.root / "dst", tampered)

    def test_missing_archive(self):
        with self.assertRaises(FileNotFoundError):
            snapshot.restore(self.root / "dst", self.root / "none.zip")


if __name__ == "__main__":
    unittest.main()
