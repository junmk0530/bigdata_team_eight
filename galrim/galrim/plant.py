"""양성 대조군. 기사 한 건의 숫자 하나를 기계적으로 바꾼 복사본을 만들어 모델이 그 차이를 찾는지 본다.

정답은 만들 때 이미 정해지므로 사람 라벨이 필요 없다. 같은 기사를 그대로 복제하는 음성 대조군(오탐)과 짝을 이룬다.
바꾸는 규칙은 고정이다: 연도·날짜·시각을 뺀 첫 번째 숫자(10 이상)를 1.5배로 바꾸고, 그 숫자가 나오는 곳을 모두 바꾼다.
"""

import re

from .compose import pack_issue

ORIGINAL = "대조군A"
PLANTED = "대조군B"
FACTOR = 1.5
NUMBER = re.compile(r"(?<![\d,.])(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?")
NOT_QUANTITY = "년월일시분초"


def _value(text: str) -> float:
    return float(text.replace(",", ""))


def _eligible(match: re.Match, text: str) -> bool:
    raw = match.group()
    nxt = text[match.end(): match.end() + 1]
    value = _value(raw)
    if nxt and nxt in NOT_QUANTITY:
        return False
    if value < 10:
        return False
    if "," not in raw and "." not in raw and 1900 <= value <= 2100:
        return False
    return True


def altered(raw: str) -> str:
    """원래 표기(쉼표·소수 자릿수)를 유지한 채 1.5배로 만든다."""
    decimals = len(raw.split(".")[1]) if "." in raw else 0
    value = round(_value(raw) * FACTOR, decimals)
    text = f"{value:,.{decimals}f}" if "," in raw else f"{value:.{decimals}f}"
    return text


def find_number(text: str) -> str | None:
    for match in NUMBER.finditer(text):
        if _eligible(match, text):
            return match.group()
    return None


def replace_number(text: str, raw: str, new: str) -> str:
    return re.sub(r"(?<![\d,.])" + re.escape(raw) + r"(?![\d,]|\.\d)", new, text)


def plant_pack(issue: dict) -> tuple[list[dict], dict] | None:
    """(모델 입력, 심은 정보). 심을 숫자가 없으면 None."""
    packed = pack_issue(issue)
    if not packed or not packed[0]["text"]:
        return None
    base = packed[0]
    raw = find_number(base["text"])
    if raw is None:
        return None
    new = altered(raw)
    changed = base | {
        "source": PLANTED,
        "title": replace_number(base["title"], raw, new),
        "text": replace_number(base["text"], raw, new),
    }
    info = {"original": raw, "altered": new, "sourceOutlet": base["source"]}
    return [base | {"source": ORIGINAL}, changed], info


def _digits(text: str) -> str:
    return text.replace(",", "")


def judge(comparison: dict, info: dict) -> str:
    """strict: 양쪽 인용이 원래 숫자·바뀐 숫자를 정확히 짚음 / loose: 다른 갈림이라도 검증을 통과해 제시함
    / miss: 제시 없음 / dropped: 제시했으나 검증에서 모두 탈락 / error: 호출 실패."""
    splits = comparison.get("splits") or []
    for split in splits:
        by_source = {side["source"]: _digits(side.get("raw", "") + " " + side.get("sentence", "")) for side in split.get("sides") or []}
        if info["original"].replace(",", "") in by_source.get(ORIGINAL, "") and info["altered"].replace(",", "") in by_source.get(PLANTED, ""):
            return "strict"
    if splits:
        return "loose"
    error = comparison.get("error") or ""
    if error.startswith("모델을 부르지 못했습니다") or (error and not (comparison.get("verification") or {}).get("checked")):
        return "error"
    if (comparison.get("verification") or {}).get("checked"):
        return "dropped"
    return "miss"


def report(rows: list[dict]) -> dict:
    """모델·프롬프트 버전별 재현율. error는 분모에서 뺀다."""
    out: dict[str, dict] = {}
    for row in rows:
        key = f"{row['model'] or '?'} · 프롬프트 {row.get('promptId') or '?'}"
        entry = out.setdefault(key, {"runs": 0, "strict": 0, "loose": 0, "miss": 0, "dropped": 0, "error": 0})
        entry[row["status"]] += 1
    for entry in out.values():
        done = entry["strict"] + entry["loose"] + entry["miss"] + entry["dropped"]
        entry["runs"] = done
        entry["strictPct"] = round(entry["strict"] / done * 100, 1) if done else None
        entry["anySplitPct"] = round((entry["strict"] + entry["loose"]) / done * 100, 1) if done else None
    return out
