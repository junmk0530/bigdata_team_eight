"""최근 7일 기사를 하이브리드 군집화로 묶고 보도량 순위와 AI 다단계 비교를 관리한다."""

import hashlib
import json
import threading
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone

from .archive import load_archive, merge, moment, save_archive
from .benchmark import compare_methods
from .body import Throttled, fetch_body
from .cluster import cluster, hash32
from .collect import fetch_feeds
from . import evaluate
from .store import load_run, save_run_record
from .compose import (
    ask_issue, comparison_for, control_pack, issue_stamp, keep_previous, prompt_id, run_packed, save_comparison,
)
from .nouns import nouns
from .paths import LIVE
from .rank import ARTICLE_WEIGHT, FIELD_ORDER, OUTLET_WEIGHT, issue_category, ranking, rankings, score
from .rank import outlets as outlet_names
from .store import save_cluster_run, save_control_run, save_pair_samples, save_plant_run

LOCK = threading.Lock()
LEAD = 300
WORKERS = 10
HIDDEN = {"nouns", "nounsKey", "bodyNouns", "bodyTried"}


def _stamp(article: dict) -> str:
    when = moment(article)
    return when.isoformat() if when else ""


def build(articles: list[dict], tokens: list[set[str]], groups: list[dict] | None = None) -> list[dict]:
    issues = []
    for group in (groups if groups is not None else cluster(articles, tokens)):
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
            "cohesion": group.get("cohesion", 0.0),
            "category": issue_category(ordered),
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


def _write_live(
    stored: dict[str, dict],
    rows: list[dict],
    tokens: list[set[str]],
    now: datetime,
    fetched_count: int,
    new_bodies: int,
    feeds: list[dict],
) -> dict:
    articles = [{key: value for key, value in row.items() if key not in HIDDEN} for row in rows]
    groups, bench = compare_methods(articles, tokens)
    issues = build(articles, tokens, groups=groups)
    save_cluster_run(now.isoformat(), len(articles), bench["baseline"], bench["hybrid"])
    result = {
        "fetchedAt": now.isoformat(),
        "fetchedCount": fetched_count,
        "windowCount": len(articles),
        "bodyCount": sum(1 for row in rows if row.get("body")),
        "newBodies": new_bodies,
        "weights": {"outlet": OUTLET_WEIGHT, "article": ARTICLE_WEIGHT},
        "feeds": feeds,
        "benchmark": bench,
        "ranking": [issue["id"] for issue in ranking(issues)],
        "rankings": {name: [issue["id"] for issue in group] for name, group in rankings(issues).items()},
        "categoryCounts": {
            name: sum(1 for row in rows if (row.get("category") or "종합") == name) for name in FIELD_ORDER
        },
        "issues": issues,
    }
    LIVE.parent.mkdir(parents=True, exist_ok=True)
    LIVE.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    return result


def refresh() -> dict:
    with LOCK:
        now = datetime.now(timezone.utc)
        fresh, feeds = fetch_feeds()
        stored = merge(load_archive(), fresh, now)
        rows = [dict(row) for row in stored.values()]
        bodies = _bodies(stored, rows)
        tokens = _tokens(stored, rows)
        save_archive(stored)
        return _write_live(stored, rows, tokens, now, len(fresh), bodies, feeds)


def rebuild() -> dict:
    """저장된 7일 기사를 다시 내려받지 않고 하이브리드 군집화와 벤치마크만 다시 계산한다."""
    with LOCK:
        prev = load() or {}
        now = datetime.now(timezone.utc)
        stored = load_archive()
        rows = [dict(row) for row in stored.values()]
        tokens = _tokens(stored, rows)
        save_archive(stored)
        return _write_live(
            stored,
            rows,
            tokens,
            now,
            prev.get("fetchedCount", len(rows)),
            0,
            prev.get("feeds") or [],
        )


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
    previous = keep_previous(issue_id, comparison)
    if previous is not None:
        return previous | {"error": comparison["error"], "kept": True}
    with LOCK:
        save_comparison(issue_id, comparison)
    return comparison


def _pick_batch_targets(result: dict, limit: int) -> list[dict]:
    """분야별 상위 이슈를 고르게 뽑아 배치 분석 대상을 구성한다."""
    by_id = {issue["id"]: issue for issue in result.get("issues") or []}
    grouped = result.get("rankings") or {}
    picked: list[dict] = []
    seen: set[str] = set()
    max_depth = max((len(ids) for ids in grouped.values()), default=0)
    for depth in range(max_depth):
        for field in FIELD_ORDER:
            ids = grouped.get(field) or []
            if depth < len(ids):
                issue_id = ids[depth]
                if issue_id not in seen and issue_id in by_id:
                    seen.add(issue_id)
                    picked.append(by_id[issue_id])
                    if len(picked) >= limit:
                        return picked
    for issue_id in result.get("ranking") or []:
        if issue_id not in seen and issue_id in by_id:
            seen.add(issue_id)
            picked.append(by_id[issue_id])
            if len(picked) >= limit:
                return picked
    return picked


def _window() -> tuple[list[dict], list[set[str]]]:
    stored = load_archive()
    rows = [dict(row) for row in stored.values()]
    tokens = _tokens(stored, rows)
    return [{key: value for key, value in row.items() if key not in HIDDEN} for row in rows], tokens


def sample_pairs(size: int = 200) -> int:
    """사람이 판정할 기사 쌍 표본을 추가한다. 이미 뽑힌 쌍은 유지된다."""
    articles, tokens = _window()
    rows = evaluate.sample_pairs(articles, tokens, size)
    return save_pair_samples(rows, datetime.now(timezone.utc).isoformat())


def tune() -> list[dict]:
    articles, tokens = _window()
    return evaluate.sweep(articles, tokens)


def run_controls(limit: int = 10) -> list[dict]:
    """상위 이슈의 기사 한 건을 두 매체로 복제해 넣고 갈림이 나오는지 본다."""
    result = load()
    if not result:
        return []
    done = []
    for index, issue in enumerate(_pick_batch_targets(result, limit), 1):
        packed = control_pack(issue)
        if not packed:
            continue
        comp = run_packed(packed, issue_stamp(issue))
        save_control_run(datetime.now(timezone.utc).isoformat(), issue["id"], comp, prompt_id=prompt_id())
        ver = comp.get("verification") or {}
        print(
            f"[{index}/{limit}] 대조군 {issue['headline'][:30]} -> 모델 제안 {ver.get('checked', 0)}건, "
            f"대조 통과 {len(comp.get('splits') or [])}건{' ERR:' + comp['error'] if comp.get('error') else ''}",
            flush=True,
        )
        done.append(comp)
    return done


def run_plants(limit: int = 10) -> list[dict]:
    """상위 이슈에서 숫자 하나를 바꾼 복사본을 만들어 모델이 그 갈림을 찾는지 본다."""
    from . import plant

    result = load()
    if not result:
        return []
    done = []
    for issue in _pick_batch_targets(result, limit * 4):
        if len(done) >= limit:
            break
        planted = plant.plant_pack(issue)
        if planted is None:
            continue
        packed, info = planted
        comp = run_packed(packed, issue_stamp(issue))
        status = plant.judge(comp, info)
        save_plant_run(
            datetime.now(timezone.utc).isoformat(), issue["id"], comp.get("model") or "", info, status, comp,
            prompt_id=prompt_id(),
        )
        print(
            f"[{len(done) + 1}/{limit}] {issue['headline'][:28]} | {info['original']} -> {info['altered']} : {status}",
            flush=True,
        )
        done.append({"status": status, "model": comp.get("model") or "", "issue": issue["id"]})
    return done


def analyze_runs(limit: int, tag: str, force: bool = False) -> list[dict]:
    """같은 이슈를 모델별로 따로 저장해 비교한다. 화면에 쓰는 저장분은 건드리지 않는다."""
    from . import runs

    result = load()
    if not result:
        return []
    targets = _pick_batch_targets(result, limit)
    saved = load_run(tag)
    done = []
    for index, issue in enumerate(targets, 1):
        existing = saved.get(issue["id"])
        if not force and existing and not existing.get("error") and existing.get("stamp") == issue_stamp(issue):
            done.append({"id": issue["id"], "skipped": True, "splits": len(existing.get("splits") or [])})
            continue
        comp = ask_issue(issue)
        comp["at"] = datetime.now(timezone.utc).isoformat()
        comp["issue"] = runs.issue_meta(issue)
        save_run_record(tag, issue["id"], comp, comp["at"])
        ver = comp.get("verification") or {}
        print(
            f"[{index}/{len(targets)}] {tag} | {issue['headline'][:30]} -> 갈림 {len(comp.get('splits') or [])}건 "
            f"(검증 {ver.get('passed', 0)}/{ver.get('checked', 0)}, {comp.get('latencyMs', 0)}ms)"
            f"{' ERR:' + comp['error'][:80] if comp.get('error') else ''}",
            flush=True,
        )
        done.append({"id": issue["id"], "skipped": False, "splits": len(comp.get("splits") or []), "error": comp.get("error", "")})
    return done


def analyze_top(limit: int = 20, force: bool = False) -> list[dict]:
    """분야별 상위 이슈를 AI 다단계 파이프라인으로 배치 분석한다."""
    result = load()
    if not result:
        return []
    targets = _pick_batch_targets(result, limit)
    done = []
    for index, issue in enumerate(targets, 1):
        existing = comparison_for(issue)
        if not force and existing and not existing.get("error"):
            done.append({"id": issue["id"], "skipped": True, "splits": len(existing.get("splits") or [])})
            continue
        comp = ask_issue(issue)
        comp["at"] = datetime.now(timezone.utc).isoformat()
        previous = keep_previous(issue["id"], comp)
        if previous is not None:
            print(f"[{index}/{len(targets)}] {issue['headline'][:34]} -> 호출 실패, 기존 결과 유지 ({comp['error']})", flush=True)
            done.append({"id": issue["id"], "skipped": True, "splits": len(previous.get("splits") or []), "error": comp["error"]})
            continue
        with LOCK:
            save_comparison(issue["id"], comp)
        ver = comp.get("verification") or {}
        print(
            f"[{index}/{len(targets)}] {issue.get('category')} | {issue['headline'][:34]} -> "
            f"갈림 {len(comp.get('splits') or [])}건 (검증 {ver.get('passed', 0)}/{ver.get('checked', 0)}, "
            f"{comp.get('latencyMs', 0)}ms){' ERR:' + comp['error'] if comp.get('error') else ''}",
            flush=True,
        )
        done.append({"id": issue["id"], "skipped": False, "splits": len(comp.get("splits") or []), "error": comp.get("error", "")})
    return done
