"""공개 서비스 모드. 켜면 쓰기 기능(수집 버튼, 사람 검수, 상태 재확인)이 닫히고 AI 호출에 한도가 걸린다."""

import os
import threading
import time
from datetime import datetime, timedelta, timezone

from .paths import load_local_env

KST = timezone(timedelta(hours=9))
load_local_env()


def public() -> bool:
    return os.environ.get("GALRIM_PUBLIC", "").strip().lower() in ("1", "true", "yes")


def _number(name: str, default: int) -> int:
    try:
        return max(0, int(os.environ.get(name, "") or default))
    except ValueError:
        return default


class CompareLimiter:
    """AI 비교 호출 제한: 방문자(IP)별 간격, 하루 총량, 동시 1건. 총량은 IP를 속여도 넘지 못한다."""

    def __init__(self, per_visitor_seconds: int, daily: int, clock=time.time) -> None:
        self.per_visitor = per_visitor_seconds
        self.daily = daily
        self.clock = clock
        self._lock = threading.Lock()
        self._last: dict[str, float] = {}
        self._day = ""
        self._count = 0
        self._running = False

    def _today(self) -> str:
        return datetime.fromtimestamp(self.clock(), KST).strftime("%Y-%m-%d")

    def begin(self, visitor: str) -> tuple[bool, str]:
        """(허용 여부, 거절 사유). 허용하면 끝날 때 finish()를 반드시 부른다."""
        with self._lock:
            today = self._today()
            if today != self._day:
                self._day, self._count = today, 0
                self._last = {}
            if self._count >= self.daily:
                return False, f"오늘 AI 비교 호출 한도({self.daily}회)를 다 썼습니다. 내일 다시 이용해 주세요. 저장된 분석은 그대로 볼 수 있습니다."
            if self._running:
                return False, "다른 방문자의 AI 비교가 진행 중입니다. 잠시 뒤에 다시 눌러 주세요."
            now = self.clock()
            wait = self.per_visitor - (now - self._last.get(visitor, -1e12))
            if wait > 0:
                return False, f"AI 비교는 {self.per_visitor}초에 한 번만 누를 수 있습니다. {int(wait) + 1}초 뒤에 다시 눌러 주세요."
            if len(self._last) > 5000:  # 방문자 키를 마구 바꿔 메모리를 늘리는 요청을 막는다
                self._last.clear()
            self._running = True
            self._count += 1
            self._last[visitor] = now
            return True, ""

    def finish(self) -> None:
        with self._lock:
            self._running = False

    def remaining(self) -> int:
        with self._lock:
            return self.daily if self._today() != self._day else max(0, self.daily - self._count)


def build_limiter() -> CompareLimiter:
    return CompareLimiter(_number("GALRIM_COMPARE_INTERVAL", 90), _number("GALRIM_COMPARE_DAILY", 120))
