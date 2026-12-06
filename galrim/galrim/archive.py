"""받은 기사를 최근 7일치만 쌓아 둔다."""

import json
from datetime import datetime, timedelta, timezone

from .collect import outlet_name
from .paths import ARCHIVE
from .store import load_window_articles, save_window_articles

WINDOW = timedelta(days=7)
KEPT = ("nouns", "nounsKey", "body", "bodyTried", "bodyNouns", "finalUrl")


def moment(article: dict) -> datetime | None:
    for key in ("publishedAt", "firstSeen"):
        value = article.get(key)
        if not value:
            continue
        try:
            stamp = datetime.fromisoformat(value)
        except ValueError:
            continue
        return stamp if stamp.tzinfo else stamp.replace(tzinfo=timezone.utc)
    return None


def merge(stored: dict[str, dict], fresh: list[dict], now: datetime) -> dict[str, dict]:
    merged = dict(stored)
    for article in fresh:
        old = merged.get(article["id"])
        row = dict(article)
        row["firstSeen"] = old["firstSeen"] if old else now.isoformat()
        if row.get("source"):
            row["source"] = outlet_name(row["source"])
        if old and old.get("title") == row["title"]:
            row.update({key: old[key] for key in KEPT if key in old})
        merged[article["id"]] = row
    cutoff = now - WINDOW
    return {key: row for key, row in merged.items() if (moment(row) or now) >= cutoff}


def load_archive() -> dict[str, dict]:
    rows = load_window_articles()
    if rows:
        return rows
    if not ARCHIVE.exists():
        return {}
    try:
        raw = json.loads(ARCHIVE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return {row["id"]: row for row in raw if isinstance(row, dict) and row.get("id")}


def save_archive(stored: dict[str, dict]) -> None:
    save_window_articles(stored)
    ARCHIVE.parent.mkdir(parents=True, exist_ok=True)
    rows = sorted(stored.values(), key=lambda row: row.get("publishedAt") or row.get("firstSeen") or "")
    ARCHIVE.write_text(json.dumps(rows, ensure_ascii=False), encoding="utf-8")
