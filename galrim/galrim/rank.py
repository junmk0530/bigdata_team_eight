"""RSS에는 조회수가 없으므로 보도량으로 이번 주 이슈 순위를 매긴다."""

OUTLET_WEIGHT = 3
ARTICLE_WEIGHT = 1
UNKNOWN = "출처 미상"
TOP = 10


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
