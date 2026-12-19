"""SQLite 저장소. 기사 이력, AI 비교 결과, 군집 벤치마크 실행 기록을 보관한다."""

from contextlib import closing
import json
import sqlite3
from pathlib import Path

from .paths import ARCHIVE, COMPARISONS, DB

SCHEMA = """
CREATE TABLE IF NOT EXISTS articles (
    id TEXT PRIMARY KEY,
    title TEXT NOT NULL,
    summary TEXT NOT NULL DEFAULT '',
    body TEXT NOT NULL DEFAULT '',
    source TEXT NOT NULL DEFAULT '출처 미상',
    category TEXT NOT NULL DEFAULT '종합',
    published_at TEXT NOT NULL DEFAULT '',
    first_seen TEXT NOT NULL DEFAULT '',
    url TEXT NOT NULL DEFAULT '',
    final_url TEXT NOT NULL DEFAULT '',
    body_tried INTEGER NOT NULL DEFAULT 0,
    nouns_json TEXT NOT NULL DEFAULT '[]',
    nouns_key TEXT NOT NULL DEFAULT '',
    body_nouns_json TEXT NOT NULL DEFAULT '[]',
    in_window INTEGER NOT NULL DEFAULT 1
);
CREATE INDEX IF NOT EXISTS idx_articles_window ON articles(in_window, category);
CREATE INDEX IF NOT EXISTS idx_articles_source ON articles(source);

CREATE TABLE IF NOT EXISTS comparisons (
    issue_id TEXT PRIMARY KEY,
    stamp TEXT NOT NULL DEFAULT '',
    model TEXT NOT NULL DEFAULT '',
    error TEXT NOT NULL DEFAULT '',
    analyzed_at TEXT NOT NULL DEFAULT '',
    latency_ms INTEGER NOT NULL DEFAULT 0,
    checked_count INTEGER NOT NULL DEFAULT 0,
    passed_count INTEGER NOT NULL DEFAULT 0,
    dropped_count INTEGER NOT NULL DEFAULT 0,
    claims_json TEXT NOT NULL DEFAULT '[]',
    splits_json TEXT NOT NULL DEFAULT '[]'
);

CREATE TABLE IF NOT EXISTS cluster_runs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ran_at TEXT NOT NULL,
    window_count INTEGER NOT NULL,
    baseline_json TEXT NOT NULL,
    hybrid_json TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS split_labels (
    split_key TEXT NOT NULL,
    annotator TEXT NOT NULL,
    issue_id TEXT NOT NULL,
    split_type TEXT NOT NULL DEFAULT '',
    label TEXT NOT NULL,
    note TEXT NOT NULL DEFAULT '',
    labeled_at TEXT NOT NULL,
    PRIMARY KEY (split_key, annotator)
);

CREATE TABLE IF NOT EXISTS pair_samples (
    pair_key TEXT PRIMARY KEY,
    left_id TEXT NOT NULL,
    right_id TEXT NOT NULL,
    stratum TEXT NOT NULL,
    stratum_size INTEGER NOT NULL,
    cosine REAL NOT NULL DEFAULT 0,
    sampled_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS pair_labels (
    pair_key TEXT NOT NULL,
    annotator TEXT NOT NULL,
    label TEXT NOT NULL,
    labeled_at TEXT NOT NULL,
    PRIMARY KEY (pair_key, annotator)
);

CREATE TABLE IF NOT EXISTS comparison_runs (
    run_tag TEXT NOT NULL,
    issue_id TEXT NOT NULL,
    payload_json TEXT NOT NULL,
    saved_at TEXT NOT NULL,
    PRIMARY KEY (run_tag, issue_id)
);

CREATE TABLE IF NOT EXISTS plant_runs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ran_at TEXT NOT NULL,
    issue_id TEXT NOT NULL,
    model TEXT NOT NULL DEFAULT '',
    original TEXT NOT NULL,
    altered TEXT NOT NULL,
    status TEXT NOT NULL,
    checked_count INTEGER NOT NULL DEFAULT 0,
    passed_count INTEGER NOT NULL DEFAULT 0,
    error TEXT NOT NULL DEFAULT ''
);

CREATE TABLE IF NOT EXISTS control_runs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ran_at TEXT NOT NULL,
    issue_id TEXT NOT NULL,
    checked_count INTEGER NOT NULL DEFAULT 0,
    passed_count INTEGER NOT NULL DEFAULT 0,
    error TEXT NOT NULL DEFAULT '',
    splits_json TEXT NOT NULL DEFAULT '[]'
);
"""


def connect(db_path: Path | None = None) -> sqlite3.Connection:
    path = db_path or DB
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(path), timeout=15)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL;")
    conn.executescript(SCHEMA)
    columns = {row["name"] for row in conn.execute("PRAGMA table_info(comparisons)")}
    if "reasons_json" not in columns:
        conn.execute("ALTER TABLE comparisons ADD COLUMN reasons_json TEXT NOT NULL DEFAULT '{}'")
    control_columns = {row["name"] for row in conn.execute("PRAGMA table_info(control_runs)")}
    for column in ("model", "prompt_id"):
        if column not in control_columns:
            conn.execute(f"ALTER TABLE control_runs ADD COLUMN {column} TEXT NOT NULL DEFAULT ''")
    plant_columns = {row["name"] for row in conn.execute("PRAGMA table_info(plant_runs)")}
    if "prompt_id" not in plant_columns:
        conn.execute("ALTER TABLE plant_runs ADD COLUMN prompt_id TEXT NOT NULL DEFAULT ''")
    return conn


def _row_to_article(row: sqlite3.Row) -> dict:
    article = {
        "id": row["id"],
        "title": row["title"],
        "summary": row["summary"],
        "body": row["body"],
        "source": row["source"],
        "category": row["category"],
        "publishedAt": row["published_at"],
        "firstSeen": row["first_seen"],
        "url": row["url"],
        "finalUrl": row["final_url"],
        "bodyTried": bool(row["body_tried"]),
    }
    try:
        nouns = json.loads(row["nouns_json"] or "[]")
    except ValueError:
        nouns = []
    if nouns:
        article["nouns"] = nouns
    if row["nouns_key"]:
        article["nounsKey"] = row["nouns_key"]
    try:
        body_nouns = json.loads(row["body_nouns_json"] or "[]")
    except ValueError:
        body_nouns = []
    if body_nouns:
        article["bodyNouns"] = body_nouns
    return article


def _article_tuple(row: dict, in_window: int = 1) -> tuple:
    return (
        row["id"],
        row.get("title") or "",
        row.get("summary") or "",
        row.get("body") or "",
        row.get("source") or "출처 미상",
        row.get("category") or "종합",
        row.get("publishedAt") or "",
        row.get("firstSeen") or "",
        row.get("url") or "",
        row.get("finalUrl") or "",
        1 if row.get("bodyTried") else 0,
        json.dumps(row.get("nouns") or [], ensure_ascii=False),
        row.get("nounsKey") or "",
        json.dumps(row.get("bodyNouns") or [], ensure_ascii=False),
        in_window,
    )


def _migrate_archive_if_empty(conn: sqlite3.Connection) -> None:
    count = conn.execute("SELECT COUNT(*) FROM articles").fetchone()[0]
    if count or not ARCHIVE.exists():
        return
    try:
        rows = json.loads(ARCHIVE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return
    valid = [row for row in rows if isinstance(row, dict) and row.get("id")]
    if not valid:
        return
    conn.executemany(
        """
        INSERT OR REPLACE INTO articles (
            id, title, summary, body, source, category, published_at, first_seen,
            url, final_url, body_tried, nouns_json, nouns_key, body_nouns_json, in_window
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        [_article_tuple(row, 1) for row in valid],
    )
    conn.commit()


def load_window_articles(db_path: Path | None = None) -> dict[str, dict]:
    with closing(connect(db_path)) as conn:
        if db_path is None:
            _migrate_archive_if_empty(conn)
        rows = conn.execute("SELECT * FROM articles WHERE in_window = 1").fetchall()
        return {row["id"]: _row_to_article(row) for row in rows}


def save_window_articles(stored: dict[str, dict], db_path: Path | None = None) -> None:
    with closing(connect(db_path)) as conn:
        conn.execute("UPDATE articles SET in_window = 0 WHERE in_window = 1")
        if stored:
            conn.executemany(
                """
                INSERT INTO articles (
                    id, title, summary, body, source, category, published_at, first_seen,
                    url, final_url, body_tried, nouns_json, nouns_key, body_nouns_json, in_window
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(id) DO UPDATE SET
                    title=excluded.title,
                    summary=excluded.summary,
                    body=excluded.body,
                    source=excluded.source,
                    category=excluded.category,
                    published_at=excluded.published_at,
                    first_seen=excluded.first_seen,
                    url=excluded.url,
                    final_url=excluded.final_url,
                    body_tried=excluded.body_tried,
                    nouns_json=excluded.nouns_json,
                    nouns_key=excluded.nouns_key,
                    body_nouns_json=excluded.body_nouns_json,
                    in_window=1
                """,
                [_article_tuple(row, 1) for row in stored.values()],
            )
        conn.commit()


def _migrate_comparisons_if_empty(conn: sqlite3.Connection) -> None:
    count = conn.execute("SELECT COUNT(*) FROM comparisons").fetchone()[0]
    if count or not COMPARISONS.exists():
        return
    try:
        data = json.loads(COMPARISONS.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return
    if not isinstance(data, dict):
        return
    rows = []
    for issue_id, item in data.items():
        if not isinstance(item, dict):
            continue
        ver = item.get("verification") or {}
        splits = item.get("splits") or []
        rows.append((
            issue_id,
            item.get("stamp") or "",
            item.get("model") or "",
            item.get("error") or "",
            item.get("at") or "",
            int(item.get("latencyMs") or 0),
            int(ver.get("checked") or len(splits)),
            int(ver.get("passed") or len(splits)),
            int(ver.get("dropped") or 0),
            json.dumps(item.get("claims") or [], ensure_ascii=False),
            json.dumps(splits, ensure_ascii=False),
        ))
    if rows:
        conn.executemany(
            """
            INSERT OR REPLACE INTO comparisons (
                issue_id, stamp, model, error, analyzed_at, latency_ms,
                checked_count, passed_count, dropped_count, claims_json, splits_json
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            rows,
        )
        conn.commit()


def _row_to_comparison(row: sqlite3.Row) -> dict:
    try:
        splits = json.loads(row["splits_json"] or "[]")
    except ValueError:
        splits = []
    try:
        claims = json.loads(row["claims_json"] or "[]")
    except ValueError:
        claims = []
    try:
        reasons = json.loads(row["reasons_json"] or "{}")
    except ValueError:
        reasons = {}
    verification = {
        "checked": row["checked_count"],
        "passed": row["passed_count"],
        "dropped": row["dropped_count"],
    }
    if reasons:
        verification["reasons"] = reasons
    return {
        "stamp": row["stamp"],
        "splits": splits,
        "claims": claims,
        "error": row["error"],
        "model": row["model"],
        "at": row["analyzed_at"],
        "latencyMs": row["latency_ms"],
        "verification": verification,
    }


def load_all_comparisons(db_path: Path | None = None) -> dict[str, dict]:
    with closing(connect(db_path)) as conn:
        if db_path is None:
            _migrate_comparisons_if_empty(conn)
        rows = conn.execute("SELECT * FROM comparisons").fetchall()
        return {row["issue_id"]: _row_to_comparison(row) for row in rows}


def save_comparison_record(issue_id: str, comparison: dict, db_path: Path | None = None) -> None:
    ver = comparison.get("verification") or {}
    splits = comparison.get("splits") or []
    with closing(connect(db_path)) as conn:
        conn.execute(
            """
            INSERT OR REPLACE INTO comparisons (
                issue_id, stamp, model, error, analyzed_at, latency_ms,
                checked_count, passed_count, dropped_count, claims_json, splits_json, reasons_json
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                issue_id,
                comparison.get("stamp") or "",
                comparison.get("model") or "",
                comparison.get("error") or "",
                comparison.get("at") or "",
                int(comparison.get("latencyMs") or 0),
                int(ver.get("checked") or 0),
                int(ver.get("passed") or len(splits)),
                int(ver.get("dropped") or 0),
                json.dumps(comparison.get("claims") or [], ensure_ascii=False),
                json.dumps(splits, ensure_ascii=False),
                json.dumps(ver.get("reasons") or {}, ensure_ascii=False),
            ),
        )
        conn.commit()


def save_run_record(tag: str, issue_id: str, comparison: dict, saved_at: str, db_path: Path | None = None) -> None:
    """모델 비교용 실행 결과. 화면에 쓰는 comparisons와 따로 둬서 서로 덮어쓰지 않는다."""
    with closing(connect(db_path)) as conn:
        conn.execute(
            "INSERT OR REPLACE INTO comparison_runs (run_tag, issue_id, payload_json, saved_at) VALUES (?, ?, ?, ?)",
            (tag, issue_id, json.dumps(comparison, ensure_ascii=False), saved_at),
        )
        conn.commit()


def load_run(tag: str, db_path: Path | None = None) -> dict[str, dict]:
    with closing(connect(db_path)) as conn:
        rows = conn.execute("SELECT issue_id, payload_json FROM comparison_runs WHERE run_tag = ?", (tag,)).fetchall()
    found = {}
    for row in rows:
        try:
            found[row["issue_id"]] = json.loads(row["payload_json"])
        except ValueError:
            continue
    return found


def list_runs(db_path: Path | None = None) -> dict[str, int]:
    with closing(connect(db_path)) as conn:
        rows = conn.execute("SELECT run_tag, COUNT(*) AS n FROM comparison_runs GROUP BY run_tag ORDER BY run_tag").fetchall()
    return {row["run_tag"]: row["n"] for row in rows}


def save_cluster_run(ran_at: str, window_count: int, baseline: dict, hybrid: dict, db_path: Path | None = None) -> None:
    with closing(connect(db_path)) as conn:
        conn.execute(
            "INSERT INTO cluster_runs (ran_at, window_count, baseline_json, hybrid_json) VALUES (?, ?, ?, ?)",
            (
                ran_at,
                window_count,
                json.dumps(baseline, ensure_ascii=False),
                json.dumps(hybrid, ensure_ascii=False),
            ),
        )
        conn.commit()


def latest_cluster_run(db_path: Path | None = None) -> dict | None:
    with closing(connect(db_path)) as conn:
        row = conn.execute("SELECT * FROM cluster_runs ORDER BY id DESC LIMIT 1").fetchone()
        if not row:
            return None
        return {
            "ranAt": row["ran_at"],
            "windowCount": row["window_count"],
            "baseline": json.loads(row["baseline_json"]),
            "hybrid": json.loads(row["hybrid_json"]),
        }


def db_summary(db_path: Path | None = None) -> dict:
    path = db_path or DB
    with closing(connect(path)) as conn:
        total_articles = conn.execute("SELECT COUNT(*) FROM articles").fetchone()[0]
        window_articles = conn.execute("SELECT COUNT(*) FROM articles WHERE in_window = 1").fetchone()[0]
        total_comparisons = conn.execute("SELECT COUNT(*) FROM comparisons").fetchone()[0]
        total_runs = conn.execute("SELECT COUNT(*) FROM cluster_runs").fetchone()[0]
    size_kb = round(path.stat().st_size / 1024, 1) if path.exists() else 0.0
    return {
        "totalArticles": total_articles,
        "windowArticles": window_articles,
        "totalComparisons": total_comparisons,
        "clusterRuns": total_runs,
        "sizeKb": size_kb,
    }


def save_split_label(
    split_key: str, annotator: str, issue_id: str, split_type: str, label: str, note: str, at: str,
    db_path: Path | None = None,
) -> None:
    with closing(connect(db_path)) as conn:
        conn.execute(
            "INSERT OR REPLACE INTO split_labels VALUES (?, ?, ?, ?, ?, ?, ?)",
            (split_key, annotator, issue_id, split_type, label, note, at),
        )
        conn.commit()


def load_split_labels(db_path: Path | None = None) -> list[dict]:
    with closing(connect(db_path)) as conn:
        rows = conn.execute("SELECT * FROM split_labels").fetchall()
    return [
        {
            "splitKey": row["split_key"], "annotator": row["annotator"], "issueId": row["issue_id"],
            "type": row["split_type"], "label": row["label"], "note": row["note"], "at": row["labeled_at"],
        }
        for row in rows
    ]


def save_pair_samples(rows: list[dict], at: str, db_path: Path | None = None) -> int:
    """이미 뽑힌 쌍은 그대로 두어 앞서 단 라벨이 계속 쓰이게 한다."""
    with closing(connect(db_path)) as conn:
        before = conn.total_changes
        conn.executemany(
            "INSERT OR IGNORE INTO pair_samples VALUES (?, ?, ?, ?, ?, ?, ?)",
            [
                (row["pairKey"], row["leftId"], row["rightId"], row["stratum"], row["stratumSize"], row["cosine"], at)
                for row in rows
            ],
        )
        conn.commit()
        return conn.total_changes - before


def load_pair_samples(db_path: Path | None = None) -> list[dict]:
    with closing(connect(db_path)) as conn:
        rows = conn.execute("SELECT * FROM pair_samples ORDER BY sampled_at, pair_key").fetchall()
    return [
        {
            "pairKey": row["pair_key"], "leftId": row["left_id"], "rightId": row["right_id"],
            "stratum": row["stratum"], "stratumSize": row["stratum_size"], "cosine": row["cosine"],
        }
        for row in rows
    ]


def save_pair_label(pair_key: str, annotator: str, label: str, at: str, db_path: Path | None = None) -> None:
    with closing(connect(db_path)) as conn:
        conn.execute("INSERT OR REPLACE INTO pair_labels VALUES (?, ?, ?, ?)", (pair_key, annotator, label, at))
        conn.commit()


def load_pair_labels(db_path: Path | None = None) -> list[dict]:
    with closing(connect(db_path)) as conn:
        rows = conn.execute("SELECT * FROM pair_labels").fetchall()
    return [
        {"pairKey": row["pair_key"], "annotator": row["annotator"], "label": row["label"], "at": row["labeled_at"]}
        for row in rows
    ]


def load_articles_by_ids(ids: list[str], db_path: Path | None = None) -> dict[str, dict]:
    if not ids:
        return {}
    with closing(connect(db_path)) as conn:
        marks = ",".join("?" for _ in ids)
        rows = conn.execute(f"SELECT * FROM articles WHERE id IN ({marks})", ids).fetchall()
    return {row["id"]: _row_to_article(row) for row in rows}


def save_control_run(at: str, issue_id: str, result: dict, db_path: Path | None = None, prompt_id: str = "") -> None:
    ver = result.get("verification") or {}
    with closing(connect(db_path)) as conn:
        conn.execute(
            "INSERT INTO control_runs (ran_at, issue_id, checked_count, passed_count, error, splits_json, model, prompt_id) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (
                at, issue_id, int(ver.get("checked") or 0), int(ver.get("passed") or 0),
                result.get("error") or "", json.dumps(result.get("splits") or [], ensure_ascii=False),
                result.get("model") or "", prompt_id,
            ),
        )
        conn.commit()


def save_plant_run(
    at: str, issue_id: str, model: str, info: dict, status: str, result: dict,
    db_path: Path | None = None, prompt_id: str = "",
) -> None:
    ver = result.get("verification") or {}
    with closing(connect(db_path)) as conn:
        conn.execute(
            "INSERT INTO plant_runs (ran_at, issue_id, model, original, altered, status, checked_count, passed_count, error, prompt_id) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                at, issue_id, model, info["original"], info["altered"], status,
                int(ver.get("checked") or 0), int(ver.get("passed") or 0), (result.get("error") or "")[:240], prompt_id,
            ),
        )
        conn.commit()


def label_old_plant_runs(prompt_id: str, db_path: Path | None = None) -> int:
    """프롬프트 식별자가 없던 예전 기록에 그 시점의 프롬프트 식별자를 붙인다."""
    with closing(connect(db_path)) as conn:
        done = conn.execute("UPDATE plant_runs SET prompt_id = ? WHERE prompt_id = ''", (prompt_id,)).rowcount
        conn.commit()
    return done


def load_plant_runs(db_path: Path | None = None) -> list[dict]:
    with closing(connect(db_path)) as conn:
        rows = conn.execute("SELECT * FROM plant_runs ORDER BY id").fetchall()
    return [
        {
            "at": row["ran_at"], "issueId": row["issue_id"], "model": row["model"], "original": row["original"],
            "altered": row["altered"], "status": row["status"], "checked": row["checked_count"], "passed": row["passed_count"],
            "promptId": row["prompt_id"],
        }
        for row in rows
    ]


def load_control_runs(db_path: Path | None = None) -> list[dict]:
    with closing(connect(db_path)) as conn:
        rows = conn.execute("SELECT * FROM control_runs ORDER BY id").fetchall()
    return [
        {
            "at": row["ran_at"], "issueId": row["issue_id"], "checked": row["checked_count"],
            "passed": row["passed_count"], "error": row["error"],
            "model": row["model"], "promptId": row["prompt_id"],
        }
        for row in rows
    ]
