"""비교 글은 기사에 있는 문장만 남긴다."""

import hashlib
import json
import os
import re

from .paths import COMPARISONS, FIND, PROMPT, load_local_env

DIGITS = re.compile(r"\d+(?:\.\d+)?")


def grounded_text(item: dict) -> str:
    parts = []
    for side in item["sides"]:
        last = side["source"][-1:] if side["source"] else ""
        particle = "은" if last and "가" <= last <= "힣" and (ord(last) - 0xAC00) % 28 else "는"
        parts.append(f"{side['source']}{particle} \"{side['sentence']}\"라고 썼다.")
    return " ".join(parts)


def _blob(article: dict) -> str:
    return " ".join(" ".join((article.get(part) or "").split()) for part in ("title", "summary", "body"))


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
        if not any(sentence in blob for blob in blobs):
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
    load_local_env()
    return bool(os.environ.get("ZAI_API_KEY") and os.environ.get("ZAI_MODEL"))


def call_model(body: dict, prompt: str | None = None) -> dict | None:
    if not model_ready():
        return None
    key = os.environ["ZAI_API_KEY"]
    model = os.environ["ZAI_MODEL"]
    instruction = prompt if prompt is not None else PROMPT.read_text(encoding="utf-8").strip()
    import urllib.request
    request = urllib.request.Request(
        "https://api.z.ai/api/coding/paas/v4/chat/completions",
        data=json.dumps({
            "model": model,
            "temperature": 0.1,
            "max_tokens": 4000,
            "response_format": {"type": "json_object"},
            "messages": [
                {"role": "system", "content": instruction},
                {"role": "user", "content": json.dumps(body, ensure_ascii=False)},
            ],
        }).encode("utf-8"),
        headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(request, timeout=120) as response:
        data = json.loads(response.read().decode("utf-8"))
    content = data["choices"][0]["message"]["content"]
    return json.loads(content)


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
        text = " ".join(((article.get("body") or article.get("summary") or "")).split())[:TEXT_LIMIT]
        title = " ".join((article.get("title") or "").split())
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


def accept_splits(raw, packed: list[dict]) -> list[dict] | None:
    """모델이 고른 갈림 중, 인용이 그 매체 입력 안에 있는 것만 남긴다."""
    if not isinstance(raw, dict) or not isinstance(raw.get("splits"), list):
        return None
    blobs = {row["source"]: f"{row['title']} {row['text']}" for row in packed}
    kept = []
    for item in raw["splits"]:
        if not isinstance(item, dict) or not isinstance(item.get("sides"), list):
            continue
        sides = []
        for side in item["sides"]:
            if not isinstance(side, dict):
                continue
            source = side.get("source")
            sentence = side.get("sentence")
            if not isinstance(source, str) or not isinstance(sentence, str) or sentence not in blobs.get(source, ""):
                sides = []
                break
            raw_word = side.get("raw") if isinstance(side.get("raw"), str) else ""
            if raw_word and raw_word not in sentence:
                raw_word = ""
            sides.append({"source": source, "sentence": sentence, "raw": raw_word, "value": raw_word, "part": "body"})
        sources = {side["source"] for side in sides}
        if len(sources) < 2:
            continue
        text = item.get("text") if isinstance(item.get("text"), str) else ""
        text = text.strip()[:500]
        if text and not _quoted_digits_ok(text, [side["sentence"] for side in sides]):
            continue
        topic = item.get("topic") if isinstance(item.get("topic"), str) else ""
        kept.append({"topic": topic.strip()[:40] or "갈림", "unit": "", "text": text, "sides": sides, "model": "zai"})
    if raw["splits"] and not kept:
        return None
    return kept


def ask_issue(issue: dict) -> dict:
    """사용자가 요청할 때 이 이슈의 기사를 모델에 보낸다."""
    packed = pack_issue(issue)
    stamp = issue_stamp(issue)
    if len(packed) < 2:
        return {"stamp": stamp, "splits": [], "error": "비교할 언론사가 두 곳 미만입니다.", "model": ""}
    if not model_ready():
        return {"stamp": stamp, "splits": [], "error": "Z.ai 키가 없습니다. galrim/.env에 ZAI_API_KEY와 ZAI_MODEL을 넣어 주세요.", "model": ""}
    try:
        raw = call_model({"articles": packed}, FIND.read_text(encoding="utf-8").strip())
    except Exception as error:
        return {"stamp": stamp, "splits": [], "error": f"모델을 부르지 못했습니다. ({type(error).__name__})", "model": "zai"}
    splits = accept_splits(raw, packed)
    if splits is None:
        return {"stamp": stamp, "splits": [], "error": "모델이 고른 문장을 원문에서 확인하지 못해 올리지 않았습니다.", "model": "zai"}
    return {"stamp": stamp, "splits": splits, "error": "", "model": "zai"}


def load_comparisons() -> dict:
    if not COMPARISONS.exists():
        return {}
    try:
        data = json.loads(COMPARISONS.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def save_comparison(issue_id: str, comparison: dict) -> None:
    stored = load_comparisons()
    stored[issue_id] = comparison
    COMPARISONS.parent.mkdir(parents=True, exist_ok=True)
    COMPARISONS.write_text(json.dumps(stored, ensure_ascii=False, indent=2), encoding="utf-8")


def comparison_for(issue: dict) -> dict | None:
    saved = load_comparisons().get(issue.get("id"))
    if not isinstance(saved, dict) or saved.get("stamp") != issue_stamp(issue):
        return None
    return saved


def compared_issue_ids(issues: list[dict]) -> set[str]:
    stored = load_comparisons()
    found = set()
    for issue in issues:
        saved = stored.get(issue["id"])
        if isinstance(saved, dict) and saved.get("stamp") == issue_stamp(issue) and saved.get("splits"):
            found.add(issue["id"])
    return found
