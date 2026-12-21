"""클라우드 판정 화면(review-web)과 주고받는다. 항목을 올리고(push), 판정을 내려받아 이 PC의 DB에 합친다(pull).

접속 주소와 공개 키, 관리자 비밀번호는 .env에서 읽는다. 공개 키는 비밀이 아니지만 관리자 비밀번호는 비밀이다.
"""

import json
import os
import re
import urllib.error
import urllib.request
from collections import defaultdict
from pathlib import Path

from .paths import load_local_env

NEED = ("REVIEW_SUPABASE_URL", "REVIEW_SUPABASE_KEY", "REVIEW_ADMIN_PASS")
CHUNK = 40
EXCERPT = 320


class CloudError(Exception):
    pass


def config() -> tuple[str, str, str]:
    load_local_env()
    absent = [name for name in NEED if not os.environ.get(name, "").strip()]
    if absent:
        raise CloudError(".env에 " + ", ".join(absent) + " 값을 넣어 주세요. (.env.example 참고)")
    url, key, admin = (os.environ[name].strip() for name in NEED)
    return url.rstrip("/"), key, admin


def rpc(name: str, args: dict, timeout: int = 60):
    url, key, _ = config()
    headers = {"apikey": key, "Content-Type": "application/json"}
    if key.startswith("eyJ"):
        headers["Authorization"] = f"Bearer {key}"
    request = urllib.request.Request(
        f"{url}/rest/v1/rpc/{name}", data=json.dumps(args, ensure_ascii=False).encode("utf-8"), headers=headers, method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return json.loads(response.read().decode("utf-8") or "null")
    except urllib.error.HTTPError as error:
        try:
            detail = json.loads(error.read().decode("utf-8")).get("message", "")
        except (ValueError, AttributeError):
            detail = ""
        raise CloudError(f"{name} 호출 실패 (HTTP {error.code}) {detail}".strip()) from None
    except (urllib.error.URLError, TimeoutError, OSError) as error:
        raise CloudError(f"{name} 호출 실패: {error}") from None


def _article_url(article: dict) -> str:
    return article.get("finalUrl") or article.get("url") or ""


def _side_link(issue: dict, side: dict) -> str:
    """갈림 문장이 실린 기사의 원문 주소. 문장이 든 기사를 먼저, 없으면 그 매체의 첫 기사."""
    source, sentence = side.get("source"), side.get("sentence") or ""
    mine = [article for article in issue.get("articles") or [] if article.get("source") == source]
    for article in mine:
        if sentence and sentence in (article.get("body") or article.get("summary") or ""):
            return _article_url(article)
    return _article_url(mine[0]) if mine else ""


def split_items(queue: list[dict]) -> list[dict]:
    """검수 대기열을 클라우드 항목으로. 정답을 암시하지 않도록 모델이 쓴 설명만 싣는다."""
    items = []
    for index, item in enumerate(sorted(queue, key=lambda row: row["key"])):
        split, issue = item["split"], item["issue"]
        items.append({
            "key": item["key"], "ord": index,
            "payload": {
                "issueId": issue["id"], "headline": issue.get("headline") or "", "type": split.get("type") or "conclusion",
                "topic": split.get("topic") or "보도 차이", "text": split.get("text") or "", "basis": split.get("basis") or "",
                "sides": [
                    {"source": side.get("source") or "", "sentence": side.get("sentence") or "", "raw": side.get("raw") or "",
                     "url": _side_link(issue, side)}
                    for side in split.get("sides") or []
                ],
            },
        })
    return items


def pair_items(samples: list[dict], articles: dict[str, dict], limit: int) -> list[dict]:
    """기사 쌍. 어떤 방법에서 뽑혔는지(층)와 코사인은 판정에 영향을 주므로 올리지 않는다."""
    def card(article: dict | None) -> dict:
        if not article:
            return {"source": "", "title": "(기사를 찾을 수 없음)", "excerpt": "", "url": "", "stamp": ""}
        text = (article.get("body") or article.get("summary") or "").strip()
        return {
            "source": article.get("source") or "", "title": article.get("title") or "",
            "excerpt": text[:EXCERPT] + ("…" if len(text) > EXCERPT else ""), "url": _article_url(article),
            "stamp": str(article.get("publishedAt") or article.get("firstSeen") or "")[:16].replace("T", " "),
        }

    ordered = sorted(samples, key=lambda row: row["pairKey"])[:limit]
    return [
        {"key": row["pairKey"], "ord": index,
         "payload": {"left": card(articles.get(row["leftId"])), "right": card(articles.get(row["rightId"]))}}
        for index, row in enumerate(ordered)
    ]


def push(kind: str, items: list[dict], prune: bool = False) -> int:
    _, _, admin = config()
    sent = 0
    for start in range(0, len(items), CHUNK):
        sent += int(rpc("review_seed", {"p_admin": admin, "p_kind": kind, "p_items": items[start:start + CHUNK]}) or 0)
    if prune:
        rpc("review_prune", {"p_admin": admin, "p_kind": kind, "p_keys": [item["key"] for item in items]})
    return sent


def to_payloads(rows: list[dict], exported_at: str) -> dict[str, dict]:
    """클라우드 판정을 검수자별 내보내기 형식(labelsync)으로."""
    grouped: dict[str, dict] = defaultdict(lambda: {"splitLabels": [], "pairLabels": []})
    for row in rows:
        target = grouped[row["annotator"]]
        if row["kind"] == "split":
            target["splitLabels"].append({
                "splitKey": row["key"], "issueId": row.get("issueId") or "", "type": row.get("type") or "",
                "label": row["label"], "note": row.get("note") or "", "at": row["at"],
            })
        else:
            target["pairLabels"].append({"pairKey": row["key"], "label": row["label"], "at": row["at"]})
    return {
        name: {"version": 1, "annotator": name, "exportedAt": exported_at, **body} for name, body in sorted(grouped.items())
    }


def pull(exported_at: str) -> dict[str, dict]:
    _, _, admin = config()
    return to_payloads(rpc("review_export", {"p_admin": admin}) or [], exported_at)


def status() -> dict:
    _, _, admin = config()
    return rpc("review_status", {"p_admin": admin})


def save_files(payloads: dict[str, dict], folder: Path) -> list[Path]:
    folder.mkdir(parents=True, exist_ok=True)
    paths = []
    for name, payload in payloads.items():
        path = folder / f"labels-{re.sub(r'[^0-9A-Za-z가-힣_.-]', '_', name)}.json"
        path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        paths.append(path)
    return paths
