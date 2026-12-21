import hashlib
import json
import sqlite3
import tempfile
import zipfile
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path

from .paths import DATA, ROOT

ARCHIVE_PATH = ROOT / "snapshot" / "galrim-data.zip"
JSON_FILES = ("live.json", "archive.json", "comparisons.json", "composed.json")
FILES = ("galrim.db", *JSON_FILES)
MANIFEST = "manifest.json"


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def pack(data_dir: Path = DATA, archive: Path = ARCHIVE_PATH) -> dict:
    missing = [name for name in FILES if not (data_dir / name).exists()]
    if missing:
        raise FileNotFoundError(f"data 폴더에 없는 파일: {', '.join(missing)}")
    archive.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as temp:
        db_copy = Path(temp) / "galrim.db"
        # 서버가 쓰는 중이어도 일관된 사본을 얻으려고 SQLite 백업 API를 쓴다.
        source = sqlite3.connect(data_dir / "galrim.db")
        target = sqlite3.connect(db_copy)
        source.backup(target)
        source.close()
        target.execute("VACUUM")
        target.close()
        sources = {"galrim.db": db_copy, **{name: data_dir / name for name in JSON_FILES}}
        manifest = {
            "createdAt": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "files": {name: {"bytes": path.stat().st_size, "sha256": _sha256(path)} for name, path in sources.items()},
        }
        with zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as bundle:
            for name, path in sources.items():
                bundle.write(path, name)
            bundle.writestr(MANIFEST, json.dumps(manifest, ensure_ascii=False, indent=2))
    return manifest


def _holds_data(path: Path) -> bool:
    if not path.exists():
        return False
    if path.name != "galrim.db":
        return True
    try:
        with closing(sqlite3.connect(path)) as conn:
            return bool(conn.execute("SELECT COUNT(*) FROM articles").fetchone()[0])
    except sqlite3.Error:
        return True


def restore(data_dir: Path = DATA, archive: Path = ARCHIVE_PATH, force: bool = False) -> dict:
    if not archive.exists():
        raise FileNotFoundError(f"스냅샷이 없습니다: {archive}")
    present = [name for name in FILES if _holds_data(data_dir / name)]
    if present and not force:
        raise FileExistsError(
            f"data 폴더에 이미 {', '.join(present)} 이(가) 있습니다. 덮어쓰려면 --force 를 붙이세요."
        )
    data_dir.mkdir(parents=True, exist_ok=True)
    for suffix in ("-wal", "-shm"):
        (data_dir / f"galrim.db{suffix}").unlink(missing_ok=True)
    with zipfile.ZipFile(archive) as bundle:
        manifest = json.loads(bundle.read(MANIFEST))
        for name in manifest["files"]:
            if name not in FILES:
                raise ValueError(f"스냅샷에 예상하지 못한 파일이 있습니다: {name}")
            bundle.extract(name, data_dir)
    for name, meta in manifest["files"].items():
        if _sha256(data_dir / name) != meta["sha256"]:
            raise ValueError(f"{name} 해시가 스냅샷 기록과 다릅니다. 파일이 손상됐을 수 있습니다.")
    return manifest
