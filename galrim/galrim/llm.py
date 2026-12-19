"""모델 공급자. galrim/.env의 LLM_PROVIDER로 고르며 각자 자기 키를 넣는다.

- zai: ZAI_API_KEY, ZAI_MODEL
- cursor: CURSOR_API_KEY, CURSOR_MODEL(기본 composer-2.5)
- openai: LLM_API_KEY, LLM_MODEL, LLM_BASE_URL(기본 https://api.openai.com/v1). OpenAI 호환 API면 무엇이든 된다.
"""

import json
import os
import re
import shutil
import subprocess
import urllib.error
import urllib.request

from .paths import DATA, ROOT, load_local_env

ZAI_URL = "https://api.z.ai/api/coding/paas/v4/chat/completions"
OPENAI_URL = "https://api.openai.com/v1"
CURSOR_MODEL = "composer-2.5"
SANDBOX = DATA / "llm_sandbox"
NODE_BRIDGE = ROOT / "cursor_bridge.mjs"
REQUIRED = {
    "zai": ("ZAI_API_KEY", "ZAI_MODEL"),
    "cursor": ("CURSOR_API_KEY",),
    "openai": ("LLM_API_KEY", "LLM_MODEL"),
}
NAMES = {"zai": "Z.ai", "cursor": "Cursor", "openai": "OpenAI 호환"}


MAX_WAIT = 65.0


class LLMError(RuntimeError):
    """wait > 0이면 한도 초과로 그만큼 쉬었다가 다시 시도하면 되는 오류다."""

    def __init__(self, message: str, retryable: bool = False, wait: float = 0.0):
        super().__init__(message)
        self.retryable = retryable
        self.wait = wait


def rate_limit_wait(code: int, detail: str, header: str | None) -> float:
    """429에서 기다릴 시간(초). 하루 한도처럼 기다려도 풀리지 않는 경우는 0."""
    if code != 429:
        return 0.0
    lowered = detail.lower()
    if "perday" in lowered or "per day" in lowered or "daily" in lowered:
        return 0.0
    seconds = 0.0
    if header and header.replace(".", "", 1).isdigit():
        seconds = float(header)
    else:
        found = re.search(r"retry(?:delay|[^0-9]{0,20}in)\D{0,6}(\d+(?:\.\d+)?)\s*s", detail, re.I)
        seconds = float(found.group(1)) if found else 20.0
    return min(max(seconds, 5.0), MAX_WAIT)


def provider() -> str:
    """LLM_PROVIDER가 없으면 키가 있는 공급자를 고른다. 예전 .env는 그대로 Z.ai로 돈다."""
    load_local_env()
    chosen = os.environ.get("LLM_PROVIDER", "").strip().lower()
    if chosen:
        return chosen
    for name, keys in REQUIRED.items():
        if os.environ.get(keys[0]):
            return name
    return ""


def missing() -> str:
    name = provider()
    if not name:
        return "galrim/.env에 LLM_PROVIDER와 그 공급자의 키를 넣어 주세요. (.env.example 참고)"
    if name not in REQUIRED:
        return f"LLM_PROVIDER={name}는 지원하지 않습니다. zai, cursor, openai 중 하나를 쓰세요."
    absent = [key for key in REQUIRED[name] if not os.environ.get(key)]
    return f"galrim/.env에 {', '.join(absent)}가 없습니다." if absent else ""


def model_name() -> str:
    name = provider()
    if name == "zai":
        return os.environ.get("ZAI_MODEL", "")
    if name == "cursor":
        return os.environ.get("CURSOR_MODEL") or CURSOR_MODEL
    return os.environ.get("LLM_MODEL", "")


def label() -> str:
    name = provider()
    return f"{NAMES.get(name, name)} {model_name()}".strip() if name else "모델 미설정"


def complete(instruction: str, user_text: str, max_tokens: int) -> str:
    """지시문과 입력을 보내고 모델이 쓴 텍스트를 그대로 돌려준다."""
    name = provider()
    problem = missing()
    if problem:
        raise LLMError(problem)
    if name == "cursor":
        return _cursor(instruction, user_text)
    if name == "zai":
        url, key, extra = ZAI_URL, os.environ["ZAI_API_KEY"], {"thinking": {"type": "enabled"}, "reasoning_effort": "low"}
    else:
        base = (os.environ.get("LLM_BASE_URL") or OPENAI_URL).rstrip("/")
        url, key, extra = f"{base}/chat/completions", os.environ["LLM_API_KEY"], {}
    payload = {
        "model": model_name(),
        "temperature": 0.1,
        "max_tokens": max_tokens,
        "response_format": {"type": "json_object"},
        "messages": [{"role": "system", "content": instruction}, {"role": "user", "content": user_text}],
    } | extra
    return _chat(url, key, payload)


def _chat(url: str, key: str, payload: dict) -> str:
    request = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=120) as response:
            data = json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as error:
        detail = " ".join(error.read().decode("utf-8", "replace").split())[:600]
        wait = rate_limit_wait(error.code, detail, error.headers.get("Retry-After"))
        raise LLMError(f"HTTP {error.code} {detail}", retryable=error.code >= 500 or wait > 0, wait=wait) from None
    except (urllib.error.URLError, TimeoutError) as error:
        raise LLMError(f"연결 실패 {error}", retryable=True) from None
    return (data.get("choices") or [{}])[0].get("message", {}).get("content") or ""


def _cursor_prompt(instruction: str, user_text: str) -> str:
    """시스템 프롬프트 교체는 계정에 따라 막혀 있어서, 지시문을 메시지 앞에 붙여 보낸다."""
    return f"{instruction}\n\n[입력 JSON]\n{user_text}\n\n위 지시를 따라 JSON 객체 하나만 답한다. 설명이나 코드펜스는 붙이지 않는다."


def _cursor(instruction: str, user_text: str) -> str:
    """도구를 모두 끈 로컬 에이전트로 부른다. 빈 폴더를 작업 위치로 줘서 프로젝트 파일과 .env를 읽지 못하게 한다.

    Python cursor-sdk는 Windows에서 실행되지 않아(os.get_blocking), Windows에서는 같은 SDK의 Node 판을 쓴다.
    """
    SANDBOX.mkdir(parents=True, exist_ok=True)
    prompt = _cursor_prompt(instruction, user_text)
    if os.name == "nt":
        return _cursor_node(prompt)
    return _cursor_python(prompt)


def _finish(status: str, text: str, detail: str) -> str:
    if status != "finished":
        raise LLMError(f"Cursor 실행 {status} {detail}".strip()[:240], retryable=False)
    return text or ""


def _cursor_python(prompt: str) -> str:
    try:
        from cursor_sdk import Agent, AgentOptions, CursorAgentError, LocalAgentOptions
    except ImportError:
        raise LLMError("cursor-sdk가 없습니다. pip install cursor-sdk 후 다시 실행하세요.") from None
    options = AgentOptions(
        api_key=os.environ["CURSOR_API_KEY"],
        model=model_name(),
        local=LocalAgentOptions(cwd=str(SANDBOX)),
        tools=[],
    )
    try:
        result = Agent.prompt(prompt, options)
    except CursorAgentError as error:
        raise LLMError(f"Cursor {type(error).__name__} {error}"[:200], retryable=bool(getattr(error, "is_retryable", False))) from None
    return _finish(result.status, result.result or "", str(getattr(result, "error", "") or ""))


def _cursor_node(prompt: str) -> str:
    node = shutil.which("node")
    if not node or not NODE_BRIDGE.exists() or not (NODE_BRIDGE.parent / "node_modules" / "@cursor" / "sdk").exists():
        raise LLMError("Windows에서 Cursor를 쓰려면 Node.js 설치 후 galrim 폴더에서 npm install을 실행하세요.")
    env = {**os.environ, "NODE_NO_WARNINGS": "1"}
    payload = json.dumps({"prompt": prompt, "model": model_name(), "cwd": str(SANDBOX)})
    try:
        done = subprocess.run(
            [node, str(NODE_BRIDGE)], input=payload, capture_output=True, text=True,
            encoding="utf-8", env=env, timeout=180, cwd=str(NODE_BRIDGE.parent),
        )
    except subprocess.TimeoutExpired:
        raise LLMError("Cursor 호출 시간 초과", retryable=True) from None
    try:
        data = json.loads(done.stdout.strip().splitlines()[-1])
    except (IndexError, json.JSONDecodeError):
        raise LLMError(f"Cursor 브리지 응답 없음 {done.stderr.strip()[-160:]}") from None
    if not data.get("ok"):
        raise LLMError(data.get("error", "Cursor 호출 실패"), retryable=bool(data.get("retryable")))
    return _finish(data.get("status", ""), data.get("text", ""), data.get("error", ""))
