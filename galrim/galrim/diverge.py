"""한 사건 묶음에서 숫자나 결론이 매체마다 다른 문장만 고른다."""

import re
from functools import lru_cache

from .nouns import GENERIC, nouns

FIGURE = r"\d+(?:,\d{3})*(?:\.\d+)?"
NUMBER = re.compile(
    rf"(?<![\d.])(?P<body>{FIGURE}(?:\s*[조억만천](?:\s*{FIGURE})?)*)\s*(?P<approx>여|가량)?\s*"
    r"(?P<unit>원|달러|명|%|퍼센트|건)?"
)
SCALE = {"천": 1_000, "만": 10_000, "억": 100_000_000, "조": 1_000_000_000_000}
HEDGE = re.compile(r"\s*(?:대(?=[\s,.…·로의를에]|$)|가까이|육박|안팎|가량|남짓|이상|넘게|넘어|이하|미만|내외|정도)")
BEFORE = 16
AFTER = 6
MIN_SHARED = 2
MIN_CONTEXT = 0.25
TOP_CANDIDATES = 3
TOPICS = (
    "사망", "부상", "실종", "확진", "감염", "대피", "이재민", "피해액", "피해",
    "매출", "영업이익", "수주", "계약", "예산", "지원금", "지원", "벌금", "징역",
    "화재", "침수", "지급", "위자료", "유가", "물가", "환율", "금리",
)
POLES = {
    "폐쇄": "done", "중단": "done", "유지": "keep", "재개": "resume",
    "검토": "pending", "추진": "pending", "보류": "pending",
    "거부": "no", "거절": "no", "부인": "no", "반대": "no",
    "수용": "yes", "동의": "yes", "인정": "yes", "찬성": "yes",
    "상승": "up", "증가": "up", "급등": "up",
    "하락": "down", "감소": "down", "급락": "down",
    "유죄": "guilty", "무죄": "innocent", "합의": "deal", "결렬": "break",
    "확정": "fixed", "철회": "back", "함락": "fall", "사퇴": "resign", "유임": "stay",
}
UNKNOWN = "출처 미상"
NEGATED = re.compile(r"(?:(?:하|를|은|는|도)?지?)?(?:못|않|안|아니|없)")
NEGATION_TAIL = re.compile(r"\s*(?:없이|하지\s*못|하지\s*않|지\s*못|지\s*않|못|않|없)")


END = re.compile(r"(?:[다요죠]\.|[?!])[\"”’'」)]*(?=\s|$)")


def _sentence(text: str, start: int) -> str:
    """숫자가 든 한 문장을 원문 그대로 돌려준다. 인용 검사가 이 문장을 원문에서 다시 찾는다."""
    left, right = 0, len(text)
    for found in END.finditer(text):
        if found.end() <= start:
            left = found.end()
        else:
            right = found.end()
            break
    sentence = text[left:right].strip()
    if len(sentence) > 240:
        middle = start - left
        sentence = sentence[max(0, middle - 120):middle + 120].strip()
    return sentence


def _amount(body: str) -> tuple[float, float]:
    """한글 단위를 섞은 수를 값과 표기 자릿수로 바꾼다. 4조1천억은 4.1조와 같다."""
    total = group = 0.0
    pending = None
    step = 1.0
    for token in re.findall(r"\d[\d,]*(?:\.\d+)?|[조억만천]", body):
        if token[0].isdigit():
            if pending is not None:
                group += pending
            digits = token.replace(",", "")
            pending = float(digits)
            if "." in digits:
                step = 10 ** -len(digits.split(".")[1])
            else:
                stripped = digits.rstrip("0")
                step = float(10 ** (len(digits) - len(stripped))) if stripped else 1.0
        elif token == "천":
            group += (pending if pending is not None else 1) * 1_000
            pending = None
            step *= 1_000
        else:
            total += (group + (pending or 0)) * SCALE[token]
            group, pending = 0.0, None
            step *= SCALE[token]
    total += group + (pending or 0)
    return total, step


def _money(won: float) -> str:
    won = round(won)
    if won >= 100_000_000 and won % 100_000_000 == 0:
        return f"{won // 100_000_000}억"
    if won >= 10_000 and won % 10_000 == 0:
        return f"{won // 10_000}만"
    return str(won)


def _show(amount: float) -> str:
    return str(int(amount)) if amount == int(amount) else f"{amount:g}"


def same_value(a: dict, b: dict) -> bool:
    """표기 자릿수 안의 차이는 반올림으로 본다. 103.6조와 103조, 4%대와 5% 가까이는 같다."""
    gap = abs(a["amount"] - b["amount"])
    step = max(a["step"], b["step"])
    return gap <= step if a["hedged"] or b["hedged"] else gap < step


def _anchors(text: str, match: re.Match, tokens: set[str]) -> set[str]:
    before = text[max(0, match.start() - BEFORE):match.start()]
    after = text[match.end():match.end() + AFTER]
    found = {word for word in tokens if word in before and word not in GENERIC}
    found |= {word for word in TOPICS if word in before or word in after}
    return found


def mentions(article: dict, tokens: set[str] | None = None) -> list[dict]:
    """제목과 본문을 따로 읽는다. 본문이 있으면 잘린 앞부분은 쓰지 않는다."""
    found = []
    parts = ("title", "body") if article.get("body") else ("title", "summary")
    for part in parts:
        text = " ".join((article.get(part) or "").split())
        if text:
            found.extend(item | {"part": part} for item in _part_mentions(article, text, tokens or set()))
    return found


def _part_mentions(article: dict, text: str, tokens: set[str]) -> list[dict]:
    found = []
    for match in NUMBER.finditer(text):
        body = match.group("body").strip()
        unit = match.group("unit") or ""
        if re.match(r"\s*(?:…|\.\.\.)", text[match.end():]):
            continue
        if not unit and not re.search("[조억]", body):
            continue
        anchors = _anchors(text, match, tokens)
        if not anchors:
            continue
        amount, step = _amount(body)
        hedged = bool(match.group("approx") or HEDGE.match(text, match.end())
                      or re.search(r"(?:약|최대|최소)\s*$", text[:match.start()]))
        unit = {"": "원", "퍼센트": "%"}.get(unit, unit)
        value = _money(amount) if unit == "원" else _show(amount)
        found.append({
            "value": value[:-1] if unit == "원" and value[-1] in "억만" else value,
            "unit": value[-1] + unit if unit == "원" and value[-1] in "억만" else unit,
            "amount": amount,
            "step": step,
            "hedged": hedged,
            "raw": match.group(0).strip(),
            "anchors": sorted(anchors),
            "topic": "",
            "sentence": _sentence(text, match.start()),
            "source": article.get("source") or "출처 미상",
            "articleId": article["id"],
        })
    return found


def _pole(text: str, word: str, pos: int) -> str:
    after = re.sub(r"\s+", "", text[pos + len(word):pos + len(word) + 8])
    pole = POLES[word]
    if NEGATED.match(after) and pole in {"yes", "no"}:
        return "no" if pole == "yes" else "yes"
    if NEGATED.match(after):
        return "not-" + pole
    return pole


def claim_sides(article: dict) -> list[dict]:
    title = article.get("title") or ""
    found = []
    for word in POLES:
        pos = title.find(word)
        if pos < 0:
            continue
        tail = NEGATION_TAIL.match(title, pos + len(word))
        raw = word + (re.sub(r"\s+", "", tail.group(0)) if tail else "")
        found.append({
            "value": word,
            "unit": "",
            "key": _pole(title, word, pos),
            "raw": raw,
            "topic": "결론",
            "part": "title",
            "sentence": title.strip(),
            "source": article.get("source") or "출처 미상",
            "articleId": article["id"],
        })
    poles = {item["key"] for item in found}
    if len(poles) != 1:
        return []
    return found[:1]


def _same_event(group: dict, sides: list[dict]) -> bool:
    ids = {side["articleId"] for side in sides}
    sets = [tokens for article, tokens in zip(group["articles"], group["tokens"]) if article["id"] in ids]
    if len(sets) < 2:
        return False
    return bool(set.intersection(*sets) - GENERIC)


@lru_cache(maxsize=20_000)
def _context(sentence: str) -> frozenset[str]:
    return frozenset(nouns(sentence))


def _same_subject(a: dict, b: dict) -> bool:
    """숫자 바로 앞 명사가 절반 넘게 같아야 한다. 코카콜라 지분과 포스코 지분은 다른 대상이다."""
    left, right = set(a["anchors"]), set(b["anchors"])
    return len(left & right) / len(left | right) > 0.5


def _closeness(a: dict, b: dict) -> float:
    left, right = _context(a["sentence"]), _context(b["sentence"])
    shared = left & right
    if len(shared) < MIN_SHARED:
        return 0.0
    return len(shared) / len(left | right)


def _number_splits(group: dict, rows: list[dict]) -> list[dict]:
    """두 매체의 숫자 문장을 짝짓는다. 같은 주제어 옆에 있고, 문장의 명사도 많이 겹쳐야 한다.
    상대 매체가 같은 값을 어디에든 썼으면 갈림이 아니다."""
    rows = [item for item in rows if item["source"] != UNKNOWN]
    written: dict[tuple[str, str], list[dict]] = {}
    for item in rows:
        written.setdefault((item["unit"][-1:], item["source"]), []).append(item)

    def writes(source: str, item: dict) -> bool:
        return any(same_value(item, other) for other in written.get((item["unit"][-1:], source), []))

    pairs = []
    for i, a in enumerate(rows):
        for b in rows[i + 1:]:
            if a["source"] == b["source"] or a["unit"][-1:] != b["unit"][-1:]:
                continue
            shared = set(a["anchors"]) & set(b["anchors"])
            if not shared or not _same_subject(a, b) or same_value(a, b):
                continue
            if writes(a["source"], b) or writes(b["source"], a):
                continue
            score = _closeness(a, b)
            if score >= MIN_CONTEXT:
                word = sorted(shared, key=lambda word: (word not in TOPICS, -len(word), word))[0]
                pairs.append((score, word, a, b))
    pairs.sort(key=lambda pair: -pair[0])
    results, used = [], set()
    for score, word, a, b in pairs:
        marks = {(side["articleId"], side["raw"], word) for side in (a, b)}
        if marks & used or not _same_event(group, [a, b]):
            continue
        used.update(marks)
        sides = [side | {"also": _also(rows, side, word)} for side in (a, b)]
        results.append({"topic": word, "unit": a["unit"], "sides": sides, "closeness": round(score, 2)})
        if len(results) >= TOP_CANDIDATES:
            break
    return results


def _also(rows: list[dict], side: dict, word: str) -> list[str]:
    """같은 주제어 옆에 같은 값을 쓴 다른 매체."""
    found = []
    for item in rows:
        if item["source"] not in found and item["source"] != side["source"] and word in item["anchors"] and same_value(item, side):
            found.append(item["source"])
    return found


def _splits(group: dict, rows: list[dict]) -> list[dict]:
    by_source: dict[str, dict] = {}
    for item in rows:
        if item["source"] != UNKNOWN:
            by_source.setdefault(item["source"], item)
    if len(by_source) < 2 or len({item["key"] for item in by_source.values()}) < 2:
        return []
    sides = list(by_source.values())
    if not _same_event(group, sides) or not _same_anchor(group, sides):
        return []
    return [{"topic": _label(group, sides, "결론"), "unit": "", "sides": sides}]


def _same_anchor(group: dict, sides: list[dict]) -> bool:
    anchors = []
    for side in sides:
        index = next(i for i, article in enumerate(group["articles"]) if article["id"] == side["articleId"])
        title = group["articles"][index]["title"]
        pos = title.find(side["value"])
        window = title[max(0, pos - 18): pos + len(side["value"]) + 6]
        anchors.append({word for word in group["tokens"][index] if word in window and word not in GENERIC})
    return bool(set.intersection(*anchors)) if len(anchors) >= 2 else False


def _label(group: dict, sides: list[dict], topic: str) -> str:
    if topic != "결론":
        return topic
    ids = {side["articleId"] for side in sides}
    titles = []
    sets = []
    for article, tokens in zip(group["articles"], group["tokens"]):
        if article["id"] in ids:
            titles.append(article.get("title") or "")
            sets.append(tokens)
    shared = set.intersection(*sets) - GENERIC if len(sets) >= 2 else set()
    shared = {word for word in shared if all(word in title for title in titles)}
    anchors = []
    for side in sides:
        index = next(i for i, article in enumerate(group["articles"]) if article["id"] == side["articleId"])
        title = group["articles"][index].get("title") or ""
        pos = title.find(side["value"])
        window = title[max(0, pos - 18): pos + len(side["value"]) + 6]
        anchors.append({word for word in group["tokens"][index] if word in window and word not in GENERIC})
    near = set.intersection(*anchors) if len(anchors) >= 2 else set()
    picked = near or shared
    if not picked:
        return "표현"
    return sorted(picked, key=lambda word: (-len(word), word))[0]


def divergences(group: dict) -> list[dict]:
    if group["size"] < 2:
        return []
    words = group.get("anchorTokens") or group["tokens"]
    numbers = [item for article, tokens in zip(group["articles"], words) for item in mentions(article, tokens)]
    claims = [item for article in group["articles"] for item in claim_sides(article)]
    results = _number_splits(group, numbers) + _splits(group, claims)
    results.sort(key=lambda item: item["topic"])
    return results
