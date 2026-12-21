#!/bin/bash
# 비공개 데이터셋이 /snapshot에 읽기 전용으로 붙어 있으면 쓰기 가능한 /app/data로 복사해서 시작한다.
# 스냅샷이 없으면 빈 상태로 시작하고 첫 수집 때 데이터를 만든다.
set -e
mkdir -p /app/data
if [ -d /snapshot ]; then
  echo "스냅샷을 복사합니다: $(ls /snapshot | tr '\n' ' ')"
  cp -r /snapshot/. /app/data/ 2>/dev/null || true
fi
exec python -m galrim serve "${PORT:-7860}" "${GALRIM_COLLECT_MINUTES:-120}"
