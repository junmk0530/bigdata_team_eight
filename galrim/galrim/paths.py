import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
CACHE = DATA / "cache"
LIVE = DATA / "live.json"
ARCHIVE = DATA / "archive.json"
COMPOSED = DATA / "composed.json"
COMPARISONS = DATA / "comparisons.json"
DB = DATA / "galrim.db"
PROMPT = ROOT / "prompts" / "compare.txt"
FIND = ROOT / "prompts" / "find.txt"
EXTRACT = ROOT / "prompts" / "extract.txt"
SYNTHESIZE = ROOT / "prompts" / "synthesize.txt"
ENV = ROOT / ".env"


_from_env_file: set[str] = set()


def load_local_env() -> None:
    if not ENV.exists():
        return
    for raw in ENV.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key, value = key.strip(), value.strip().strip('"').strip("'")
        if key and value:
            # 터미널에서 먼저 지정한 값(예: $env:LLM_PROVIDER)이 .env보다 우선한다. .env 안에서는 아래 줄이 이긴다.
            if key not in os.environ or key in _from_env_file:
                os.environ[key] = value
                _from_env_file.add(key)
