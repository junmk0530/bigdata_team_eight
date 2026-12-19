"""모델별 실행 결과 비교.

같은 입력(이슈의 stamp가 같은 경우)에서 모델마다 갈림을 얼마나 찾고, 서로 얼마나 일치하는지 본다.
화면에 쓰는 comparisons와는 따로 저장하므로 어떤 모델을 돌려도 서로의 결과를 덮어쓰지 않는다.
"""

import re
import statistics
from collections import Counter
from datetime import datetime, timezone

from . import llm
from .compose import load_comparisons, save_comparison
from .store import list_runs, load_run, save_run_record


def slug(text: str) -> str:
    return re.sub(r"[^0-9a-z.]+", "-", text.lower()).strip("-")


def default_tag() -> str:
    return slug(llm.label())


def issue_meta(issue: dict) -> dict:
    return {
        "headline": issue.get("headline", ""),
        "category": issue.get("category", ""),
        "sources": len({a.get("source") for a in issue.get("articles") or []}),
    }


def snapshot_active(tag: str, model_prefix: str) -> int:
    """화면용 저장분 중 해당 모델이 만든 것을 실행 기록으로 복사한다."""
    now = datetime.now(timezone.utc).isoformat()
    count = 0
    for issue_id, comparison in load_comparisons().items():
        if not isinstance(comparison, dict) or not (comparison.get("model") or "").lower().startswith(model_prefix.lower()):
            continue
        save_run_record(tag, issue_id, comparison, now)
        count += 1
    return count


def use_run(tag: str) -> int:
    """실행 기록을 화면용 저장분으로 올린다. 오류로 끝난 이슈는 올리지 않는다."""
    count = 0
    for issue_id, comparison in load_run(tag).items():
        if comparison.get("error"):
            continue
        save_comparison(issue_id, {key: value for key, value in comparison.items() if key != "issue"})
        count += 1
    return count


def _ok(record: dict) -> bool:
    return not record.get("error")


def summarize(run: dict[str, dict]) -> dict:
    ok = [record for record in run.values() if _ok(record)]
    with_split = [record for record in ok if record.get("splits")]
    reasons: Counter = Counter()
    proposed = passed = 0
    for record in ok:
        ver = record.get("verification") or {}
        proposed += int(ver.get("checked") or 0)
        passed += int(ver.get("passed") or 0)
        reasons.update(ver.get("reasons") or {})
    latencies = [int(record.get("latencyMs") or 0) for record in ok]
    return {
        "issues": len(run),
        "ok": len(ok),
        "errors": len(run) - len(ok),
        "withSplit": len(with_split),
        "splits": sum(len(record.get("splits") or []) for record in ok),
        "detectRate": round(len(with_split) / len(ok), 3) if ok else 0.0,
        "claimsPerIssue": round(sum(len(record.get("claims") or []) for record in ok) / len(ok), 1) if ok else 0.0,
        "proposed": proposed,
        "passed": passed,
        "dropReasons": dict(reasons),
        "medianLatencyMs": int(statistics.median(latencies)) if latencies else 0,
        "model": next((record.get("model") for record in ok if record.get("model")), ""),
    }


def kappa(both: int, only_a: int, only_b: int, neither: int) -> float | None:
    """두 모델이 '갈림 있음/없음'을 얼마나 같게 판단했는지(Cohen kappa)."""
    n = both + only_a + only_b + neither
    if not n:
        return None
    observed = (both + neither) / n
    a_yes, b_yes = (both + only_a) / n, (both + only_b) / n
    expected = a_yes * b_yes + (1 - a_yes) * (1 - b_yes)
    if expected == 1:
        return None
    return round((observed - expected) / (1 - expected), 3)


def pairwise(a: dict[str, dict], b: dict[str, dict]) -> dict:
    both = only_a = only_b = neither = shared_type = 0
    common = 0
    for issue_id, left in a.items():
        right = b.get(issue_id)
        if not right or not _ok(left) or not _ok(right) or left.get("stamp") != right.get("stamp"):
            continue
        common += 1
        la, lb = bool(left.get("splits")), bool(right.get("splits"))
        if la and lb:
            both += 1
            types_a = {split.get("type") for split in left["splits"]}
            types_b = {split.get("type") for split in right["splits"]}
            shared_type += 1 if types_a & types_b else 0
        elif la:
            only_a += 1
        elif lb:
            only_b += 1
        else:
            neither += 1
    return {
        "sameInputIssues": common,
        "both": both, "onlyA": only_a, "onlyB": only_b, "neither": neither,
        "agreement": round((both + neither) / common, 3) if common else None,
        "kappa": kappa(both, only_a, only_b, neither),
        "sharedTypeIssues": shared_type,
    }


def report(tags: list[str] | None = None) -> dict:
    available = list_runs()
    chosen = [tag for tag in (tags or list(available)) if tag in available]
    loaded = {tag: load_run(tag) for tag in chosen}
    pairs = []
    for i, left in enumerate(chosen):
        for right in chosen[i + 1:]:
            pairs.append({"a": left, "b": right} | pairwise(loaded[left], loaded[right]))
    return {"runs": {tag: summarize(loaded[tag]) for tag in chosen}, "pairs": pairs}


def format_report(data: dict) -> str:
    lines = []
    for tag, row in data["runs"].items():
        lines.append(
            f"[{tag}] 이슈 {row['issues']}건(성공 {row['ok']}, 오류 {row['errors']}) · "
            f"갈림 있는 이슈 {row['withSplit']}건({row['detectRate']:.0%}) · 갈림 {row['splits']}건 · "
            f"모델 제안 {row['proposed']}건 중 통과 {row['passed']}건 · 주장 추출 이슈당 {row['claimsPerIssue']}건 · "
            f"중앙 {row['medianLatencyMs'] / 1000:.0f}초"
        )
        if row["dropReasons"]:
            lines.append(f"    제외 사유 {row['dropReasons']}")
    for pair in data["pairs"]:
        if not pair["sameInputIssues"]:
            lines.append(f"[{pair['a']} vs {pair['b']}] 같은 입력으로 비교된 이슈가 없습니다.")
            continue
        kappa_text = "계산 불가" if pair["kappa"] is None else f"{pair['kappa']}"
        lines.append(
            f"[{pair['a']} vs {pair['b']}] 같은 입력 {pair['sameInputIssues']}건 · 일치율 {pair['agreement']:.0%} · "
            f"kappa {kappa_text} · 둘 다 {pair['both']} / {pair['a']}만 {pair['onlyA']} / {pair['b']}만 {pair['onlyB']} / "
            f"둘 다 없음 {pair['neither']} · 유형 겹침 {pair['sharedTypeIssues']}건"
        )
    return "\n".join(lines) or "저장된 실행 기록이 없습니다."
