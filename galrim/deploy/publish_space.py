"""갈림길을 Hugging Face Space에 올린다.

  python deploy/publish_space.py stage              # 올릴 파일만 임시 폴더(galrim_stage)에 만든다(업로드 없음, Docker 시험용)
  python deploy/publish_space.py publish [--space 이름] [--data 이름]

- 앱 코드는 공개 Space 저장소에, 기사 본문이 든 데이터는 **비공개 데이터셋**에 올린다.
  Space는 그 데이터셋을 /snapshot에 읽기 전용으로 마운트하고, 시작할 때 /app/data로 복사한다.
- 로그인은 미리 `hf auth login`으로 해 둔다. 토큰을 이 스크립트에 넣지 않는다.
- AI 키는 .env의 LLM_API_KEY를 Space 시크릿으로 넣는다. 값은 출력하지 않는다.
"""

import argparse
import re
import shutil
import sqlite3
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
STAGE_BASE = Path(tempfile.gettempdir()) / "galrim_stage"  # OneDrive 밖에 둔다
STAGE = STAGE_BASE
APP_STAGE, DATA_STAGE = STAGE / "app", STAGE / "data"
DATA_FILES = ("live.json", "archive.json", "comparisons.json", "composed.json")
SPACE_VARIABLES = {
    "GALRIM_PUBLIC": "1",
    "GALRIM_HOST": "0.0.0.0",
    "GALRIM_COLLECT_MINUTES": "120",
    "GALRIM_COMPARE_INTERVAL": "90",
    "GALRIM_COMPARE_DAILY": "120",
    "LLM_PROVIDER": "openai",
}
ENV_VARIABLES = ("LLM_BASE_URL", "LLM_MODEL")
ENV_SECRETS = ("LLM_API_KEY",)


def read_env() -> dict[str, str]:
    values = {}
    path = ROOT / ".env"
    if path.exists():
        for raw in path.read_text(encoding="utf-8").splitlines():
            line = raw.strip()
            if line and not line.startswith("#") and "=" in line:
                key, value = line.split("=", 1)
                if value.strip():
                    values[key.strip()] = value.strip().strip('"').strip("'")
    return values


def secret_values() -> list[str]:
    """.env의 키 이름이 KEY·TOKEN·PASS·SECRET인 값들. 올릴 파일에 이 값이 들어 있으면 중단한다."""
    return [
        value for name, value in read_env().items()
        if re.search(r"KEY|TOKEN|PASS|SECRET", name) and len(value) >= 8
    ]


def scan(folder: Path) -> list[str]:
    secrets = [value.encode("utf-8") for value in secret_values()]
    hits = []
    for path in folder.rglob("*"):
        if path.is_file():
            data = path.read_bytes()
            if any(secret in data for secret in secrets):
                hits.append(str(path.relative_to(folder)))
    return hits


def stage() -> None:
    global STAGE, APP_STAGE, DATA_STAGE
    # 이전 스테이징 폴더를 다른 프로그램(Docker 등)이 잡고 있으면 지우지 못하므로, 그럴 땐 새 이름을 쓴다.
    STAGE = STAGE_BASE
    for attempt in range(1, 20):
        try:
            if STAGE.exists():
                shutil.rmtree(STAGE)
            break
        except OSError:
            STAGE = STAGE_BASE.with_name(f"{STAGE_BASE.name}_{attempt}")
    APP_STAGE, DATA_STAGE = STAGE / "app", STAGE / "data"
    APP_STAGE.mkdir(parents=True)
    DATA_STAGE.mkdir(parents=True)
    space = ROOT / "deploy" / "space"
    for name in ("Dockerfile", "README.md", "requirements.txt"):
        shutil.copy2(space / name, APP_STAGE / name)
    # 쉘 스크립트는 줄바꿈이 CRLF면 리눅스에서 실행되지 않는다.
    (APP_STAGE / "entrypoint.sh").write_bytes((space / "entrypoint.sh").read_bytes().replace(b"\r\n", b"\n"))
    shutil.copytree(ROOT / "galrim", APP_STAGE / "galrim", ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
    shutil.copytree(ROOT / "prompts", APP_STAGE / "prompts")
    # 서버가 켜져 있어도 일관된 한 파일이 되도록 SQLite 백업 API로 복사한다.
    source = sqlite3.connect(ROOT / "data" / "galrim.db")
    target = sqlite3.connect(DATA_STAGE / "galrim.db")
    with target:
        source.backup(target)
    source.close()
    target.close()
    for name in DATA_FILES:
        if (ROOT / "data" / name).exists():
            shutil.copy2(ROOT / "data" / name, DATA_STAGE / name)
    hits = scan(STAGE)
    if hits:
        shutil.rmtree(STAGE)
        raise SystemExit("올릴 파일에 .env의 키 값이 들어 있어 중단했습니다: " + ", ".join(hits))
    size = sum(path.stat().st_size for path in STAGE.rglob("*") if path.is_file()) / 1e6
    print(f"스테이징 완료: {STAGE} ({size:.0f}MB), 키 값 검사 통과")


def publish(space_name: str, data_name: str) -> None:
    from huggingface_hub import HfApi, Volume

    api = HfApi()
    try:
        user = api.whoami()["name"]
    except Exception:
        raise SystemExit("Hugging Face에 로그인되어 있지 않습니다. 먼저 `hf auth login`을 실행하세요.") from None
    stage()
    space_id, data_id = f"{user}/{space_name}", f"{user}/{data_name}"
    env = read_env()
    missing = [name for name in ENV_SECRETS + ENV_VARIABLES if name not in env]
    if missing:
        print("경고: .env에 없는 값 " + ", ".join(missing) + " — AI 버튼이 동작하지 않을 수 있습니다.")

    api.create_repo(data_id, repo_type="dataset", private=True, exist_ok=True)
    print(f"비공개 데이터셋 {data_id}에 데이터를 올립니다...")
    api.upload_folder(folder_path=str(DATA_STAGE), repo_id=data_id, repo_type="dataset", commit_message="갈림길 데이터 스냅샷")

    api.create_repo(
        space_id, repo_type="space", space_sdk="docker", exist_ok=True,
        space_volumes=[Volume(type="dataset", source=data_id, mount_path="/snapshot")],
    )
    api.set_space_volumes(space_id, [Volume(type="dataset", source=data_id, mount_path="/snapshot")])
    for key, value in {**SPACE_VARIABLES, **{name: env[name] for name in ENV_VARIABLES if name in env}}.items():
        api.add_space_variable(space_id, key, value)
    for name in ENV_SECRETS:
        if name in env:
            api.add_space_secret(space_id, name, env[name])
    print(f"Space {space_id}에 앱을 올립니다(올리면 빌드가 시작됩니다)...")
    api.upload_folder(folder_path=str(APP_STAGE), repo_id=space_id, repo_type="space", commit_message="갈림길 앱 배포")
    print(f"완료. 빌드 상태: https://huggingface.co/spaces/{space_id}")
    print(f"주소: https://{user.lower()}-{space_name.lower()}.hf.space")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("action", choices=("stage", "publish"))
    parser.add_argument("--space", default="galrim")
    parser.add_argument("--data", default="galrim-data")
    args = parser.parse_args()
    stage() if args.action == "stage" else publish(args.space, args.data)


if __name__ == "__main__":
    sys.exit(main())
