"""다단계 AI 비교 파이프라인(구조화 추출 -> 교차 비교 -> 원문 인용 대조)."""

import hashlib
import json
import re
import time

from . import llm
from .paths import COMPARISONS, EXTRACT, FIND, PROMPT, SYNTHESIZE
from .store import load_all_comparisons, save_comparison_record

DIGITS = re.compile(r"\d+(?:\.\d+)?")
FENCE = re.compile(r"^```(?:json)?\s*|\s*```$", re.I)
VALID_TYPES = {"number", "conclusion", "framing"}
VALID_TONES = {"사실전달", "긍정·기대", "우려·비판", "갈등·대립"}


def grounded_text(item: dict) -> str:
    parts = []
    for side in item["sides"]:
        last = side["source"][-1:] if side["source"] else ""
        particle = "은" if last and "가" <= last <= "힣" and (ord(last) - 0xAC00) % 28 else "는"
        parts.append(f"{side['source']}{particle} \"{side['sentence']}\"라고 썼다.")
    return " ".join(parts)


def _norm(text: str) -> str:
    return " ".join((text or "").split())


def _blob(article: dict) -> str:
    return " ".join(_norm(article.get(part) or "") for part in ("title", "summary", "body"))


def _digits_ok(text: str, articles: list[dict]) -> bool:
    source = " ".join(_blob(article) for article in articles)
    allowed = set(DIGITS.findall(source.replace(",", "")))
    return all(number in allowed for number in DIGITS.findall(text.replace(",", "")))


def _quotes_ok(quotes: list, articles: list[dict]) -> bool:
    blobs = [_blob(article) for article in articles]
    if not quotes:
        return False
    for quote in quotes:
        sentence = quote.get("sentence") if isinstance(quote, dict) else ""
        if not isinstance(sentence, str) or not sentence.strip():
            return False
        if not any(_norm(sentence) in blob for blob in blobs):
            return False
    return True


def judge(raw) -> tuple[bool | None, str]:
    """모델의 비교 가능 판단과 근거. 판단이 없으면 None이다."""
    if not isinstance(raw, dict) or not isinstance(raw.get("comparable"), bool):
        return None, ""
    reason = raw.get("reason") if isinstance(raw.get("reason"), str) else ""
    return raw["comparable"], reason.strip()[:200]


def accept_model(raw: dict, articles: list[dict]) -> dict | None:
    """글은 인용과 숫자가 모두 원문에 있을 때만 쓴다."""
    if not isinstance(raw, dict) or raw.get("comparable") is False:
        return None
    text = raw.get("text")
    quotes = raw.get("quotes")
    if not isinstance(text, str) or not text.strip() or len(text) > 500:
        return None
    if not isinstance(quotes, list) or not _quotes_ok(quotes, articles) or not _digits_ok(text, articles):
        return None
    return {"text": text.strip(), "quotes": quotes, "model": "zai"}


def model_ready() -> bool:
    return not llm.missing()


def parse_json_payload(raw_text: str) -> dict:
    """코드펜스나 앞뒤 설명이 섞여도 JSON 객체를 안전하게 복구한다."""
    text = (raw_text or "").strip()
    if not text:
        raise json.JSONDecodeError("empty content", "", 0)
    cleaned = FENCE.sub("", text).strip()
    try:
        parsed = json.loads(cleaned)
        if isinstance(parsed, dict):
            return parsed
    except json.JSONDecodeError:
        pass
    start = cleaned.find("{")
    end = cleaned.rfind("}")
    if start != -1 and end > start:
        parsed = json.loads(cleaned[start : end + 1])
        if isinstance(parsed, dict):
            return parsed
    raise json.JSONDecodeError("no valid json object", cleaned, 0)


RATE_WAITS = 4


def call_model(body: dict, prompt: str | None = None, max_tokens: int = 3000, retries: int = 1) -> dict | None:
    if not model_ready():
        return None
    instruction = prompt if prompt is not None else PROMPT.read_text(encoding="utf-8").strip()
    user_text = json.dumps(body, ensure_ascii=False)
    last_error: Exception | None = None
    attempt = 0
    waits = 0
    while True:
        try:
            return parse_json_payload(llm.complete(instruction, user_text, max_tokens))
        except llm.LLMError as error:
            last_error = error
            if not error.retryable:
                break
            if error.wait and retries > 0 and waits < RATE_WAITS:
                waits += 1  # 분당 한도는 안내된 시간만큼 쉬었다 다시 부르며, 일반 재시도 횟수를 쓰지 않는다
                time.sleep(error.wait)
                continue
            if attempt >= retries:
                break
            attempt += 1
            time.sleep(1.0)
        except Exception as error:
            last_error = error
            if attempt >= retries:
                break
            attempt += 1
            time.sleep(1.0)
    if last_error:
        raise last_error
    return None


def prompt_id() -> str:
    """지시문 파일 내용으로 만든 짧은 식별자. 프롬프트를 바꾸기 전후의 실험 결과를 구분하는 데 쓴다."""
    text = "".join(path.read_text(encoding="utf-8") for path in (EXTRACT, SYNTHESIZE) if path.exists())
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:6]


def cache_key(body: dict) -> str:
    """지시문이 바뀌면 예전 판단을 다시 쓰지 않는다."""
    prompt = PROMPT.read_text(encoding="utf-8") if PROMPT.exists() else ""
    payload = json.dumps(body, ensure_ascii=False, sort_keys=True) + prompt
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()[:20]


def compose(item: dict, articles: list[dict], cache: dict | None = None) -> dict:
    titles = {article["id"]: article.get("title", "") for article in articles}
    body = {
        "topic": item["topic"],
        "unit": item["unit"],
        "sides": [
            {"source": side["source"], "title": titles.get(side["articleId"], ""), "sentence": side["sentence"]}
            for side in item["sides"]
        ],
    }
    key = cache_key(body)
    if cache is not None and key in cache:
        return cache[key]
    quotes = [{"source": side["source"], "sentence": side["sentence"]} for side in body["sides"]]
    fallback = {"text": grounded_text(item), "quotes": quotes, "model": "quote"}
    if not model_ready():
        return fallback | {"comparable": None, "checked": False}
    try:
        raw = call_model(body)
    except Exception:
        raw = None
    comparable, reason = judge(raw)
    if comparable is None:
        return fallback | {"comparable": None, "checked": False, "unverified": True}
    result = (accept_model(raw, articles) or fallback) | {"comparable": comparable, "reason": reason, "checked": True}
    if cache is not None:
        cache[key] = result
    return result


TEXT_LIMIT = 1400
MAX_OUTLETS = 8
UNKNOWN = "출처 미상"


def pack_issue(issue: dict) -> list[dict]:
    """언론사마다 본문이 가장 긴 기사 하나씩. 모델에 보내는 입력이다."""
    best: dict[str, dict] = {}
    for article in issue.get("articles") or []:
        source = article.get("source") or UNKNOWN
        if source == UNKNOWN:
            continue
        text = _norm(article.get("body") or article.get("summary") or "")[:TEXT_LIMIT]
        title = _norm(article.get("title") or "")
        row = {"source": source, "title": title, "publishedAt": article.get("publishedAt") or "", "text": text}
        current = best.get(source)
        if current is None or len(text) > len(current["text"]):
            best[source] = row
    return sorted(best.values(), key=lambda row: len(row["text"]), reverse=True)[:MAX_OUTLETS]


def issue_stamp(issue: dict) -> str:
    ids = sorted(article["id"] for article in issue.get("articles") or [])
    return hashlib.sha256("|".join(ids).encode("utf-8")).hexdigest()[:16]


def _quoted_digits_ok(text: str, sentences: list[str]) -> bool:
    allowed = set(DIGITS.findall(" ".join(sentences).replace(",", "")))
    return all(number in allowed for number in DIGITS.findall(text.replace(",", "")))


def accept_claims(raw, packed: list[dict]) -> list[dict]:
    """1단계 구조화 추출 결과를 검증해 입력에 있는 언론사만 남긴다."""
    if not isinstance(raw, dict) or not isinstance(raw.get("claims"), list):
        return []
    valid_sources = {row["source"] for row in packed}
    seen = set()
    kept = []
    for item in raw["claims"]:
        if not isinstance(item, dict):
            continue
        source = item.get("source")
        if not isinstance(source, str) or source not in valid_sources or source in seen:
            continue
        seen.add(source)
        tone = item.get("tone") if item.get("tone") in VALID_TONES else "사실전달"
        figures = [
            _norm(str(val))[:40]
            for val in (item.get("key_figures") or [])
            if isinstance(val, (str, int, float)) and str(val).strip()
        ][:3]
        kept.append({
            "source": source,
            "headlineAngle": _norm(str(item.get("headline_angle") or ""))[:36],
            "tone": tone,
            "keyFigures": figures,
            "mainClaim": _norm(str(item.get("main_claim") or ""))[:180],
            "quotedActor": _norm(str(item.get("quoted_actor") or ""))[:32],
        })
    return kept


DROP_REASONS = ("quote", "raw", "sameRaw", "sources", "digits")


def _check_split(item, blobs: dict[str, str]) -> tuple[dict | None, str]:
    if not isinstance(item, dict) or not isinstance(item.get("sides"), list):
        return None, "sources"
    sides = []
    for side in item["sides"]:
        if not isinstance(side, dict):
            continue
        source = side.get("source")
        sentence = _norm(side.get("sentence") or "") if isinstance(side.get("sentence"), str) else ""
        if not isinstance(source, str) or not sentence or sentence not in blobs.get(source, ""):
            return None, "quote"
        raw_word = _norm(side.get("raw") or "") if isinstance(side.get("raw"), str) else ""
        if not raw_word or raw_word not in sentence:
            return None, "raw"
        sides.append({"source": source, "sentence": sentence, "raw": raw_word, "value": raw_word, "part": "body"})
    if len({side["source"] for side in sides}) < 2:
        return None, "sources"
    if len({side["raw"].replace(" ", "") for side in sides}) < 2:
        return None, "sameRaw"
    text = item.get("text") if isinstance(item.get("text"), str) else ""
    text = text.strip()[:500]
    if text and not _quoted_digits_ok(text, [side["sentence"] for side in sides]):
        return None, "digits"
    split_type = item.get("type") if item.get("type") in VALID_TYPES else ""
    if not split_type:
        has_digits = any(DIGITS.search(side["raw"]) for side in sides)
        split_type = "number" if has_digits else "conclusion"
    topic = item.get("topic") if isinstance(item.get("topic"), str) else ""
    basis = item.get("basis") if isinstance(item.get("basis"), str) else ""
    return {
        "type": split_type,
        "topic": topic.strip()[:40] or "갈림",
        "unit": "",
        "basis": _norm(basis)[:200],
        "text": text,
        "sides": sides,
        "model": "llm",
    }, ""


def verify_splits(raw, packed: list[dict]) -> tuple[list[dict] | None, dict]:
    """모델이 고른 갈림 중 인용·표현·숫자가 원문과 맞는 것만 남긴다. 갈림이 맞는지는 사람 검수로 따로 잰다."""
    if not isinstance(raw, dict) or not isinstance(raw.get("splits"), list):
        return None, {"checked": 0, "passed": 0, "dropped": 0}
    blobs = {row["source"]: _norm(f"{row['title']} {row['text']}") for row in packed}
    total_raw = len(raw["splits"])
    kept = []
    reasons = dict.fromkeys(DROP_REASONS, 0)
    for item in raw["splits"]:
        split, reason = _check_split(item, blobs)
        if split is None:
            reasons[reason] += 1
        else:
            kept.append(split)
    stats = {"checked": total_raw, "passed": len(kept), "dropped": max(0, total_raw - len(kept))}
    if stats["dropped"]:
        stats["reasons"] = {key: count for key, count in reasons.items() if count}
    if total_raw and not kept:
        return None, stats
    return kept, stats


def accept_splits(raw, packed: list[dict]) -> list[dict] | None:
    kept, _ = verify_splits(raw, packed)
    return kept


CONTROL_SOURCES = ("대조군A", "대조군B")


def control_pack(issue: dict) -> list[dict]:
    """같은 기사 한 건을 두 매체 이름으로 복제한다. 여기서 나온 갈림은 모두 오탐이다."""
    packed = pack_issue(issue)
    if not packed or not packed[0]["text"]:
        return []
    row = packed[0]
    return [row | {"source": name} for name in CONTROL_SOURCES]


def ask_issue(issue: dict) -> dict:
    """2단계 에이전트 파이프라인(구조화 추출 -> 3유형 교차 비교 -> 근거 검증)을 실행한다."""
    return run_packed(pack_issue(issue), issue_stamp(issue))


def run_packed(packed: list[dict], stamp: str) -> dict:
    empty_ver = {"checked": 0, "passed": 0, "dropped": 0}
    if len(packed) < 2:
        return {
            "stamp": stamp, "splits": [], "claims": [], "error": "비교할 언론사가 두 곳 미만입니다.",
            "model": "", "latencyMs": 0, "verification": empty_ver,
        }
    if not model_ready():
        return {
            "stamp": stamp, "splits": [], "claims": [],
            "error": llm.missing(),
            "model": "", "latencyMs": 0, "verification": empty_ver,
        }

    model = llm.label()
    t0 = time.perf_counter()
    claims: list[dict] = []
    if EXTRACT.exists():
        try:
            raw_claims = call_model({"articles": packed}, EXTRACT.read_text(encoding="utf-8").strip(), max_tokens=6000)
            claims = accept_claims(raw_claims, packed)
        except Exception:
            claims = []

    prompt_file = SYNTHESIZE if SYNTHESIZE.exists() else FIND
    payload = {"articles": packed}
    if claims:
        payload["extracted_claims"] = claims
    try:
        raw = call_model(payload, prompt_file.read_text(encoding="utf-8").strip(), max_tokens=8000)
    except Exception as error:
        return {
            "stamp": stamp, "splits": [], "claims": claims,
            "error": f"모델을 부르지 못했습니다. ({error})"[:240],
            "model": model, "latencyMs": int((time.perf_counter() - t0) * 1000), "verification": empty_ver,
        }

    splits, ver = verify_splits(raw, packed)
    latency_ms = int((time.perf_counter() - t0) * 1000)
    if splits is None:
        return {
            "stamp": stamp, "splits": [], "claims": claims,
            "error": "모델이 고른 갈림이 원문 인용 대조를 통과하지 못해 올리지 않았습니다.",
            "model": model, "latencyMs": latency_ms, "verification": ver,
        }
    return {
        "stamp": stamp, "splits": splits, "claims": claims,
        "error": "", "model": model, "latencyMs": latency_ms, "verification": ver,
    }


def load_comparisons() -> dict:
    stored = load_all_comparisons()
    if stored:
        return stored
    if not COMPARISONS.exists():
        return {}
    try:
        data = json.loads(COMPARISONS.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def save_comparison(issue_id: str, comparison: dict) -> None:
    save_comparison_record(issue_id, comparison)
    stored = load_all_comparisons()
    COMPARISONS.parent.mkdir(parents=True, exist_ok=True)
    COMPARISONS.write_text(json.dumps(stored, ensure_ascii=False, indent=2), encoding="utf-8")


def _quotes_still_present(splits: list[dict], issue: dict) -> bool:
    blobs: dict[str, list[str]] = {}
    for article in issue.get("articles") or []:
        blobs.setdefault(article.get("source") or "", []).append(_blob(article))
    for split in splits:
        for side in split.get("sides") or []:
            sentence = _norm(side.get("sentence") or "")
            if not sentence or not any(sentence in blob for blob in blobs.get(side.get("source") or "", [])):
                return False
    return True


def resolve_comparison(saved, issue: dict) -> dict | None:
    """묶음이 바뀌어도 인용 문장이 지금 기사에 모두 남아 있으면 이전 분석을 쓴다."""
    if not isinstance(saved, dict):
        return None
    if saved.get("stamp") == issue_stamp(issue):
        return saved
    splits = saved.get("splits") or []
    if saved.get("error") or not splits or not _quotes_still_present(splits, issue):
        return None
    return saved | {"stale": True}


def comparison_for(issue: dict) -> dict | None:
    return resolve_comparison(load_comparisons().get(issue.get("id")), issue)


def compared_issue_ids(issues: list[dict]) -> set[str]:
    stored = load_comparisons()
    found = set()
    for issue in issues:
        saved = resolve_comparison(stored.get(issue["id"]), issue)
        if saved and saved.get("splits"):
            found.add(issue["id"])
    return found


def keep_previous(issue_id: str, fresh: dict) -> dict | None:
    """새 호출이 실패했을 때 저장된 갈림이 있으면 덮어쓰지 않고 그것을 돌려준다."""
    if not fresh.get("error"):
        return None
    saved = load_comparisons().get(issue_id)
    if isinstance(saved, dict) and saved.get("splits") and not saved.get("error"):
        return saved
    return None


HEALTH_HINTS = {
    "1113": "Z.ai 잔액이 없습니다. 충전 전까지 저장된 분석만 보여 줍니다.",
    "1210": "Z.ai 호출 옵션이 바뀌었습니다. llm.py의 thinking 설정을 확인하세요.",
    "AuthenticationError": "Cursor 키가 맞지 않습니다. Cursor 대시보드에서 새 키를 받아 넣어 주세요.",
    "RateLimitError": "Cursor 사용 한도에 걸렸습니다. 잠시 뒤 다시 확인하세요.",
    "HTTP 401": "API 키가 맞지 않습니다.",
    "HTTP 429": "API 사용 한도나 잔액이 부족합니다.",
}


def model_health() -> dict:
    """아주 짧은 호출 한 번으로 키·잔액·호출 형식을 확인한다."""
    checked = time.strftime("%Y-%m-%dT%H:%M:%S%z")
    name = llm.label()
    if not model_ready():
        return {"ok": False, "message": llm.missing(), "checkedAt": checked, "model": name}
    try:
        call_model({"ping": True}, '{"ok":true} 이 JSON만 반환한다.', max_tokens=1500, retries=0)
    except Exception as error:
        detail = str(error)
        hint = next((text for code, text in HEALTH_HINTS.items() if code in detail), "")
        return {"ok": False, "message": hint or f"{name} 호출 실패: {detail[:120]}", "checkedAt": checked, "model": name}
    return {"ok": True, "message": f"{name} 정상", "checkedAt": checked, "model": name}
