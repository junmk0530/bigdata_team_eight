import tempfile
from pathlib import Path
from unittest import mock

from galrim import compose, store


class IsolatedData:
    """기본 경로의 data/galrim.db와 JSON 대신 빈 임시 폴더를 보게 한다. 테스트가 저장소의 데이터를 읽거나 만들지 않게 한다."""

    def start(self) -> Path:
        self.temp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        root = Path(self.temp.name)
        self.patches = [
            mock.patch.object(store, "DB", root / "galrim.db"),
            mock.patch.object(store, "ARCHIVE", root / "archive.json"),
            mock.patch.object(store, "COMPARISONS", root / "comparisons.json"),
            mock.patch.object(compose, "COMPARISONS", root / "comparisons.json"),
        ]
        for patch in self.patches:
            patch.start()
        return root

    def stop(self) -> None:
        for patch in reversed(self.patches):
            patch.stop()
        self.temp.cleanup()
