"""RSS에는 조회수가 없으므로 보도량으로 이번 주 이슈 순위를 매긴다."""

OUTLET_WEIGHT = 3
ARTICLE_WEIGHT = 1
UNKNOWN = "출처 미상"
TOP = 10
GENERAL = "종합"
FIELD_ORDER = ["정치", "경제", "사회", "국제", "IT과학", "문화", "스포츠", GENERAL]
FIELD_TOP = 5


def outlets(articles: list[dict]) -> list[str]:
    seen = []
    for article in articles:
        source = article.get("source") or UNKNOWN
        if source != UNKNOWN and source not in seen:
            seen.append(source)
    return seen


def score(articles: list[dict]) -> int:
    return len(outlets(articles)) * OUTLET_WEIGHT + len(articles) * ARTICLE_WEIGHT


def ranking(issues: list[dict], top: int = TOP) -> list[dict]:
    newest_first = sorted(issues, key=lambda issue: issue["lastAt"], reverse=True)
    ordered = sorted(newest_first, key=lambda issue: (issue["score"], len(issue["outlets"])), reverse=True)
    return ordered[:top]


def issue_category(articles: list[dict]) -> str:
    """기사가 많이 실린 분야를 이슈의 분야로 쓴다. 종합보다 특정 분야를 남긴다."""
    counts: dict[str, int] = {}
    for article in articles:
        name = article.get("category") or GENERAL
        if name not in FIELD_ORDER:
            name = GENERAL
        counts[name] = counts.get(name, 0) + 1
    specific = {name: count for name, count in counts.items() if name != GENERAL}
    pool = specific or counts or {GENERAL: 0}
    return max(pool, key=lambda name: (pool[name], -FIELD_ORDER.index(name)))


def rankings(issues: list[dict], top: int = FIELD_TOP) -> dict[str, list[dict]]:
    buckets: dict[str, list[dict]] = {}
    for issue in issues:
        buckets.setdefault(issue.get("category") or GENERAL, []).append(issue)
    grouped = {}
    for name in FIELD_ORDER:
        rows = buckets.get(name) or []
        if rows:
            grouped[name] = ranking(rows, top)
    return grouped
