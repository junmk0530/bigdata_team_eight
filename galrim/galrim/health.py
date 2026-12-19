"""모델 연결 상태. 서버를 켤 때 한 번 점검하고, 실제 호출 결과로 갱신한다."""

import threading
import time

from . import llm
from .compose import HEALTH_HINTS, model_health

_lock = threading.Lock()
_state = {"ok": None, "message": "모델 상태를 확인하는 중입니다.", "checkedAt": "", "model": ""}


def status() -> dict:
    with _lock:
        return dict(_state)


def refresh() -> dict:
    result = model_health()
    with _lock:
        _state.update(result)
    return result


def refresh_async() -> None:
    threading.Thread(target=refresh, daemon=True).start()


def note(comparison: dict) -> None:
    """화면에서 부른 비교 결과로 상태를 바꾼다. 모델과 무관한 오류는 무시한다."""
    error = comparison.get("error") or ""
    checked = time.strftime("%Y-%m-%dT%H:%M:%S%z")
    name = llm.label()
    with _lock:
        if not error:
            _state.update({"ok": True, "message": f"{name} 정상", "checkedAt": checked, "model": name})
        elif error.startswith("모델을 부르지 못했습니다"):
            hint = next((text for code, text in HEALTH_HINTS.items() if code in error), "")
            _state.update({"ok": False, "message": hint or error[:160], "checkedAt": checked, "model": name})
