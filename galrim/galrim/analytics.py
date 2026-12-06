"""실시간 수집·군집·AI 검증 결과에서 정량 분석 지표를 집계한다."""

from collections import Counter
from itertools import combinations

from .archive import moment
from .compose import issue_stamp, load_comparisons
from .evaluate import evaluation
from .rank import FIELD_ORDER
from .store import db_summary, latest_cluster_run

TYPE_LABELS = {
    "number": "수치 불일치",
    "conclusion": "결론 대립",
    "framing": "프레이밍 차이",
}
DROP_LABELS = {
    "quote": "인용 문장이 원문에 없음",
    "raw": "갈린 표현이 비었거나 문장에 없음",
    "sameRaw": "양쪽 표현이 같음",
    "sources": "언론사 두 곳 미만",
    "digits": "설명에 인용에 없는 숫자",
}


def _quoted_times(issue: dict, split: dict) -> list:
    """갈림에 인용된 문장이 실제로 실린 기사의 게시 시각."""
    stamps = []
    for side in split.get("sides") or []:
        sentence = " ".join((side.get("sentence") or "").split())
        for article in issue.get("articles") or []:
            if article.get("source") != side.get("source"):
                continue
            blob = " ".join(" ".join((article.get(part) or "").split()) for part in ("title", "summary", "body"))
            when = moment(article)
            if sentence and sentence in blob and when:
                stamps.append(when)
                break
    return stamps


def summarize(result: dict | None) -> dict:
    """화면의 분석 리포트와 /api/summary에 쓰이는 통합 지표를 계산한다."""
    result = result or {}
    issues = result.get("issues") or []
    by_id = {issue["id"]: issue for issue in issues}
    comparisons = load_comparisons()
    db = db_summary()

    # Valid comparisons matching current issues
    active_comps: list[tuple[dict, dict]] = []
    for issue in issues:
        saved = comparisons.get(issue["id"])
        if isinstance(saved, dict) and saved.get("stamp") == issue_stamp(issue):
            active_comps.append((issue, saved))

    # Field stats
    category_counts = result.get("categoryCounts") or {}
    issues_by_field = Counter(issue.get("category") or "종합" for issue in issues)
    analyzed_by_field = Counter()
    splits_by_field = Counter()

    # AI metrics
    total_calls = len(active_comps)
    success_calls = 0
    error_calls = 0
    latencies = []
    checked_total = 0
    passed_total = 0
    dropped_total = 0
    drop_reasons: Counter[str] = Counter()
    type_counts = Counter()
    tone_counts = Counter()
    pair_counts: Counter[tuple[str, str]] = Counter()
    outlet_split_counts: Counter[str] = Counter()
    lag_minutes: list[float] = []
    issues_with_splits = 0

    for issue, comp in active_comps:
        field = issue.get("category") or "종합"
        analyzed_by_field[field] += 1
        if comp.get("error"):
            error_calls += 1
        else:
            success_calls += 1
        if comp.get("latencyMs"):
            latencies.append(int(comp["latencyMs"]))
        ver = comp.get("verification") or {}
        checked_total += int(ver.get("checked") or 0)
        passed_total += int(ver.get("passed") or 0)
        dropped_total += int(ver.get("dropped") or 0)
        drop_reasons.update(ver.get("reasons") or {})

        for claim in comp.get("claims") or []:
            tone = claim.get("tone")
            if tone:
                tone_counts[tone] += 1

        splits = comp.get("splits") or []
        if splits:
            issues_with_splits += 1
            splits_by_field[field] += len(splits)

        for split in splits:
            stype = split.get("type") or "conclusion"
            type_counts[stype] += 1
            sources = sorted({side.get("source") for side in split.get("sides") or [] if side.get("source")})
            for src in sources:
                outlet_split_counts[src] += 1
            for left, right in combinations(sources, 2):
                pair_counts[(left, right)] += 1
            stamps = _quoted_times(issue, split)
            if len(stamps) >= 2:
                delta_min = (max(stamps) - min(stamps)).total_seconds() / 60.0
                if 0 <= delta_min <= 7 * 24 * 60:
                    lag_minutes.append(delta_min)

    fields = []
    for name in FIELD_ORDER:
        art_n = int(category_counts.get(name) or 0)
        iss_n = int(issues_by_field.get(name) or 0)
        if art_n or iss_n:
            fields.append({
                "name": name,
                "articles": art_n,
                "issues": iss_n,
                "analyzed": int(analyzed_by_field.get(name) or 0),
                "splits": int(splits_by_field.get(name) or 0),
            })

    # Outlet matrix (top 8 outlets involved in splits)
    top_outlets = [name for name, _ in outlet_split_counts.most_common(8)]
    matrix = []
    max_cell = 0
    for row_src in top_outlets:
        row_vals = []
        for col_src in top_outlets:
            if row_src == col_src:
                val = 0
            else:
                key = tuple(sorted((row_src, col_src)))
                val = pair_counts.get(key, 0)
                if val > max_cell:
                    max_cell = val
            row_vals.append(val)
        matrix.append(row_vals)

    top_pairs = [
        {"left": left, "right": right, "count": count}
        for (left, right), count in pair_counts.most_common(10)
    ]

    lag_sorted = sorted(lag_minutes)
    lag_median = round(lag_sorted[len(lag_sorted) // 2], 1) if lag_sorted else None
    lag_mean = round(sum(lag_sorted) / len(lag_sorted), 1) if lag_sorted else None

    window_count = int(result.get("windowCount") or 0)
    body_count = int(result.get("bodyCount") or 0)
    body_rate = round(body_count / window_count * 100, 1) if window_count else 0.0
    pass_rate = round(passed_total / checked_total * 100, 1) if checked_total else None
    success_rate = round(success_calls / total_calls * 100, 1) if total_calls else None
    avg_latency = round(sum(latencies) / len(latencies)) if latencies else None

    benchmark = result.get("benchmark")
    if not benchmark:
        latest = latest_cluster_run()
        if latest:
            benchmark = {"baseline": latest["baseline"], "hybrid": latest["hybrid"]}

    return {
        "fetchedAt": result.get("fetchedAt") or "",
        "overview": {
            "windowArticles": window_count,
            "bodyArticles": body_count,
            "bodyRatePct": body_rate,
            "issueCount": len(issues),
            "analyzedIssues": total_calls,
            "issuesWithSplits": issues_with_splits,
            "totalSplits": sum(type_counts.values()),
            "dbTotalArticles": db["totalArticles"],
            "dbSizeKb": db["sizeKb"],
        },
        "fields": fields,
        "benchmark": benchmark or {},
        "ai": {
            "totalCalls": total_calls,
            "successCalls": success_calls,
            "errorCalls": error_calls,
            "successRatePct": success_rate,
            "avgLatencyMs": avg_latency,
            "checkedSplits": checked_total,
            "passedSplits": passed_total,
            "droppedSplits": dropped_total,
            "quoteMatchPct": pass_rate,
            "dropReasons": [
                {"key": key, "label": DROP_LABELS[key], "count": int(drop_reasons.get(key) or 0)}
                for key in DROP_LABELS
                if drop_reasons.get(key)
            ],
            "issuesWithoutSplits": success_calls - issues_with_splits,
            "types": [
                {"key": key, "label": TYPE_LABELS[key], "count": int(type_counts.get(key) or 0)}
                for key in ("number", "conclusion", "framing")
            ],
            "tones": [
                {"label": tone, "count": int(tone_counts.get(tone) or 0)}
                for tone in ("사실전달", "긍정·기대", "우려·비판", "갈등·대립")
                if tone_counts.get(tone)
            ],
        },
        "outlets": {
            "names": top_outlets,
            "matrix": matrix,
            "maxCell": max_cell,
            "topPairs": top_pairs,
        },
        "timeLag": {
            "measuredSplits": len(lag_sorted),
            "medianMinutes": lag_median,
            "meanMinutes": lag_mean,
        },
        "evaluation": evaluation(),
    }
