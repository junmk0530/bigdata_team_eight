"""최근 7일 기사를 이슈로 묶고 보도량 순위를 만든다. 갈림은 사용자가 요청할 때 모델이 찾는다."""

import hashlib
import json
import threading
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone

from .archive import load_archive, merge, moment, save_archive
from .body import Throttled, fetch_body
from .cluster import cluster, hash32
from .collect import fetch_feeds
from .compose import ask_issue, save_comparison
from .nouns import nouns
from .paths import LIVE
from .rank import ARTICLE_WEIGHT, OUTLET_WEIGHT, ranking, score
from .rank import outlets as outlet_names

LOCK = threading.Lock()
LEAD = 300
WORKERS = 10
HIDDEN = {"nouns", "nounsKey", "bodyNouns", "bodyTried"}


def _stamp(article: dict) -> str:
    when = moment(article)
    return when.isoformat() if when else ""


def build(articles: list[dict], tokens: list[set[str]]) -> list[dict]:
    issues = []
    for group in cluster(articles, tokens):
        names = outlet_names(group["articles"])
        if len(names) < 2:
            continue
        ordered = sorted(group["articles"], key=_stamp)
        stamps = [_stamp(article) for article in ordered if _stamp(article)]
        issues.append({
            "id": f"i-{hash32(ordered[0]['id'])}",
            "headline": group["articles"][0]["title"],
            "keywords": group["keywords"],
            "outlets": names,
            "articleCount": len(ordered),
            "score": score(ordered),
            "firstAt": stamps[0] if stamps else "",
            "lastAt": stamps[-1] if stamps else "",
            "articles": ordered,
        })
    return issues


def lead(row: dict) -> str:
    """묶음은 제목과 앞부분으로 만든다. 구글 뉴스처럼 앞부분이 없으면 본문 첫머리를 쓴다."""
    return f"{row['title']} {(row.get('summary') or row.get('body') or '')[:LEAD]}"


def _remember(stored: dict[str, dict], row: dict, key: str, value) -> None:
    row[key] = value
    stored[row["id"]][key] = value


def _tokens(stored: dict[str, dict], rows: list[dict]) -> list[set[str]]:
    grouped = []
    for row in rows:
        text = lead(row)
        stamp = hashlib.sha256(text.encode("utf-8")).hexdigest()[:12]
        if not row.get("nouns") or row.get("nounsKey") != stamp:
            _remember(stored, row, "nouns", sorted(nouns(text)))
            _remember(stored, row, "nounsKey", stamp)
        grouped.append(set(row["nouns"]))
    return grouped


def _bodies(stored: dict[str, dict], rows: list[dict]) -> int:
    """아직 시도하지 않은 기사만 원문을 받는다. 실패한 기사도 다시 받지 않는다."""
    todo = [row for row in rows if not row.get("bodyTried")]

    def one(row: dict) -> tuple[dict, str | None, str]:
        try:
            text, final = fetch_body(row.get("url", ""))
        except Throttled:
            return row, None, ""
        except Exception:
            text, final = "", ""
        return row, text, final

    got = 0
    done = 0
    with ThreadPoolExecutor(max_workers=WORKERS) as pool:
        for row, text, final in pool.map(one, todo):
            done += 1
            if done % 50 == 0:
                print(f"본문 확인 {done}/{len(todo)}", flush=True)
            if text is None:
                continue
            _remember(stored, row, "bodyTried", True)
            _remember(stored, row, "body", text)
            _remember(stored, row, "finalUrl", final)
            got += bool(text)
    return got


def refresh() -> dict:
    with LOCK:
        now = datetime.now(timezone.utc)
        fresh, feeds = fetch_feeds()
        stored = merge(load_archive(), fresh, now)
        rows = [dict(row) for row in stored.values()]
        bodies = _bodies(stored, rows)
        tokens = _tokens(stored, rows)
        save_archive(stored)
        articles = [{key: value for key, value in row.items() if key not in HIDDEN} for row in rows]
        issues = build(articles, tokens)
        result = {
            "fetchedAt": now.isoformat(),
            "fetchedCount": len(fresh),
            "windowCount": len(articles),
            "bodyCount": sum(1 for row in rows if row.get("body")),
            "newBodies": bodies,
            "weights": {"outlet": OUTLET_WEIGHT, "article": ARTICLE_WEIGHT},
            "feeds": feeds,
            "ranking": [issue["id"] for issue in ranking(issues)],
            "issues": issues,
        }
        LIVE.parent.mkdir(parents=True, exist_ok=True)
        LIVE.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
        return result


def load() -> dict | None:
    if not LIVE.exists():
        return None
    result = json.loads(LIVE.read_text(encoding="utf-8"))
    if "issues" not in result:
        return None
    return result


def find(result: dict | None, issue_id: str) -> dict | None:
    if not result:
        return None
    return next((issue for issue in result["issues"] if issue["id"] == issue_id), None)


def ask(issue_id: str) -> dict | None:
    """화면에서 요청한 이슈만 모델에 보낸다. 수집과 동시에 파일을 쓰지 않는다."""
    issue = find(load(), issue_id)
    if issue is None:
        return None
    comparison = ask_issue(issue)
    comparison["at"] = datetime.now(timezone.utc).isoformat()
    with LOCK:
        save_comparison(issue_id, comparison)
    return comparison
