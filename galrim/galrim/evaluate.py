"""사람 검수 라벨로 군집과 갈림을 평가한다. 모델·군집이 스스로 만든 지표는 쓰지 않는다."""

import hashlib
import random
from collections import Counter
from itertools import combinations

from .cluster import _idf_table, _lsh_candidates, _tfidf_vectors, cluster_baseline, cluster_hybrid, cosine_sparse
from .compose import load_comparisons, resolve_comparison
from .store import load_control_runs, load_plant_runs, load_pair_labels, load_pair_samples, load_split_labels

SPLIT_LABELS = {
    "real": "실제 갈림",
    "basis": "기준 차이 (기간·출처·보도 시점·세는 법)",
    "same": "같은 내용, 표현만 다름",
    "unsupported": "인용이 설명을 뒷받침하지 못함",
}
PAIR_LABELS = {"same": "같은 사건", "different": "다른 사건"}
STRATA = {
    "both": "두 방법 모두 같은 군집",
    "baselineOnly": "베이스라인만 같은 군집",
    "hybridOnly": "하이브리드만 같은 군집",
    "neither": "LSH 후보지만 둘 다 분리",
}
SWEEP_COSINE = (0.18, 0.22, 0.26, 0.30, 0.34)
SWEEP_MERGE = (0.16, 0.20, 0.24, 0.28)
SEED = 13


def split_key(issue_id: str, split: dict) -> str:
    """같은 문장을 인용해도 주제나 갈린 표현이 다르면 다른 갈림이다(예: S&P500과 다우존스30)."""
    sides = sorted(f"{side.get('source')}:{side.get('sentence')}:{side.get('raw') or ''}" for side in split.get("sides") or [])
    return hashlib.sha256(f"{issue_id}|{split.get('topic') or ''}|{'|'.join(sides)}".encode("utf-8")).hexdigest()[:16]


def pair_key(left_id: str, right_id: str) -> str:
    return "|".join(sorted((left_id, right_id)))


def review_queue(result: dict | None) -> list[dict]:
    """현재 이슈 묶음과 스탬프가 맞는 저장 갈림을 검수 대상으로 펼친다."""
    comparisons = load_comparisons()
    queue, seen = [], set()
    for issue in (result or {}).get("issues") or []:
        saved = resolve_comparison(comparisons.get(issue["id"]), issue)
        if saved is None:
            continue
        for split in saved.get("splits") or []:
            key = split_key(issue["id"], split)
            if key not in seen:  # 완전히 같은 갈림이 두 번 나오면 한 번만 판정한다
                seen.add(key)
                queue.append({"key": key, "issue": issue, "split": split})
    return queue


def majority(labels: list[str]) -> str | None:
    """과반이 아닌 동률은 판정하지 않는다."""
    if not labels:
        return None
    ranked = Counter(labels).most_common()
    if len(ranked) > 1 and ranked[0][1] == ranked[1][1]:
        return None
    return ranked[0][0]


def fleiss_kappa(items: list[list[str]]) -> float | None:
    """평가자 수가 항목마다 달라도 되는 Fleiss' kappa. 두 명 이상이 본 항목만 쓴다."""
    rated = [labels for labels in items if len(labels) >= 2]
    if not rated:
        return None
    totals: Counter[str] = Counter()
    agreement = 0.0
    for labels in rated:
        counts = Counter(labels)
        n = len(labels)
        agreement += (sum(c * c for c in counts.values()) - n) / (n * (n - 1))
        totals.update(counts)
    p_bar = agreement / len(rated)
    total = sum(totals.values())
    p_e = sum((c / total) ** 2 for c in totals.values())
    if p_e >= 1.0:
        return 1.0 if p_bar >= 1.0 else None
    return round((p_bar - p_e) / (1 - p_e), 3)


def _grouped(rows: list[dict], key: str) -> dict[str, list[dict]]:
    grouped: dict[str, list[dict]] = {}
    for row in rows:
        grouped.setdefault(row[key], []).append(row)
    return grouped


def split_report(labels: list[dict] | None = None) -> dict:
    labels = load_split_labels() if labels is None else labels
    grouped = _grouped(labels, "splitKey")
    by_type: dict[str, Counter] = {}
    undecided = 0
    for rows in grouped.values():
        verdict = majority([row["label"] for row in rows])
        if verdict is None:
            undecided += 1
            continue
        by_type.setdefault(rows[0]["type"] or "conclusion", Counter())[verdict] += 1
    types = []
    for name in ("number", "conclusion", "framing"):
        counts = by_type.get(name) or Counter()
        decided = sum(counts.values())
        types.append({
            "type": name,
            "decided": decided,
            "real": counts.get("real", 0),
            "precisionPct": round(counts.get("real", 0) / decided * 100, 1) if decided else None,
            "labels": {key: counts.get(key, 0) for key in SPLIT_LABELS},
        })
    decided = sum(row["decided"] for row in types)
    real = sum(row["real"] for row in types)
    return {
        "labeledSplits": len(grouped),
        "labels": len(labels),
        "annotators": sorted({row["annotator"] for row in labels}),
        "undecided": undecided,
        "decided": decided,
        "precisionPct": round(real / decided * 100, 1) if decided else None,
        "kappa": fleiss_kappa([[row["label"] for row in rows] for rows in grouped.values()]),
        "types": types,
    }


def _same_pairs(groups: list[dict]) -> set[str]:
    found = set()
    for group in groups:
        ids = [article["id"] for article in group["articles"]]
        for left, right in combinations(ids, 2):
            found.add(pair_key(left, right))
    return found


def sample_pairs(articles: list[dict], tokens: list[set[str]], size: int = 200) -> list[dict]:
    """두 군집 방법의 판단이 갈리는 곳까지 층을 나눠 기사 쌍을 뽑는다."""
    base_groups, _ = cluster_baseline(articles, tokens)
    hyb_groups, _ = cluster_hybrid(articles, tokens)
    base_same = _same_pairs(base_groups)
    hyb_same = _same_pairs(hyb_groups)
    ids = [article["id"] for article in articles]
    near = {
        pair_key(ids[left], ids[right])
        for left, right in _lsh_candidates(tokens)
        if len(tokens[left] & tokens[right]) >= 2
    }
    population = {
        "both": sorted(base_same & hyb_same),
        "baselineOnly": sorted(base_same - hyb_same),
        "hybridOnly": sorted(hyb_same - base_same),
        "neither": sorted(near - base_same - hyb_same),
    }
    filled = [name for name, keys in population.items() if keys]
    if not filled:
        return []
    vectors = _tfidf_vectors(tokens, _idf_table(tokens))
    index = {aid: pos for pos, aid in enumerate(ids)}
    rng = random.Random(SEED)
    per = max(1, size // len(filled))
    rows = []
    for name in filled:
        keys = population[name]
        for key in rng.sample(keys, min(per, len(keys))):
            left, right = key.split("|")
            rows.append({
                "pairKey": key,
                "leftId": left,
                "rightId": right,
                "stratum": name,
                "stratumSize": len(keys),
                "cosine": round(cosine_sparse(vectors[index[left]], vectors[index[right]]), 4),
            })
    return rows


def _labeled_pairs(samples: list[dict], labels: list[dict]) -> list[dict]:
    """과반 라벨이 있는 표본 쌍에 층별 역확률 가중치를 붙인다."""
    grouped = _grouped(labels, "pairKey")
    decided = []
    for sample in samples:
        verdict = majority([row["label"] for row in grouped.get(sample["pairKey"], [])])
        if verdict is not None:
            decided.append(sample | {"truth": verdict == "same"})
    per_stratum = Counter(row["stratum"] for row in decided)
    for row in decided:
        row["weight"] = row["stratumSize"] / per_stratum[row["stratum"]]
    return decided


def weighted_scores(rows: list[dict], predicted: set[str]) -> dict:
    tp = sum(row["weight"] for row in rows if row["truth"] and row["pairKey"] in predicted)
    pred = sum(row["weight"] for row in rows if row["pairKey"] in predicted)
    true = sum(row["weight"] for row in rows if row["truth"])
    precision = tp / pred if pred else None
    recall = tp / true if true else None
    f1 = 2 * precision * recall / (precision + recall) if precision and recall else None
    return {
        "precision": round(precision, 3) if precision is not None else None,
        "recall": round(recall, 3) if recall is not None else None,
        "f1": round(f1, 3) if f1 is not None else None,
    }


def pair_report(samples: list[dict] | None = None, labels: list[dict] | None = None) -> dict:
    samples = load_pair_samples() if samples is None else samples
    labels = load_pair_labels() if labels is None else labels
    rows = _labeled_pairs(samples, labels)
    baseline = {row["pairKey"] for row in rows if row["stratum"] in ("both", "baselineOnly")}
    hybrid = {row["pairKey"] for row in rows if row["stratum"] in ("both", "hybridOnly")}
    strata = []
    for name, label in STRATA.items():
        members = [row for row in rows if row["stratum"] == name]
        size = next((row["stratumSize"] for row in samples if row["stratum"] == name), 0)
        strata.append({
            "stratum": name,
            "label": label,
            "population": size,
            "sampled": sum(1 for row in samples if row["stratum"] == name),
            "decided": len(members),
            "samePct": round(sum(row["truth"] for row in members) / len(members) * 100, 1) if members else None,
        })
    grouped = _grouped(labels, "pairKey")
    return {
        "sampled": len(samples),
        "decided": len(rows),
        "annotators": sorted({row["annotator"] for row in labels}),
        "kappa": fleiss_kappa([[row["label"] for row in group] for group in grouped.values()]),
        "baseline": weighted_scores(rows, baseline),
        "hybrid": weighted_scores(rows, hybrid),
        "strata": strata,
    }


def sweep(articles: list[dict], tokens: list[set[str]]) -> list[dict]:
    """하이브리드 임계값 격자를 사람 라벨로 채점한다. 라벨이 없으면 빈 목록이다."""
    rows = _labeled_pairs(load_pair_samples(), load_pair_labels())
    if not rows:
        return []
    results = []
    for cosine in SWEEP_COSINE:
        for merge in SWEEP_MERGE:
            groups, _ = cluster_hybrid(articles, tokens, cosine_threshold=cosine, merge_threshold=merge)
            results.append({"cosine": cosine, "merge": merge} | weighted_scores(rows, _same_pairs(groups)))
    results.sort(key=lambda row: -(row["f1"] or 0))
    return results


def _control_counts(runs: list[dict]) -> dict:
    done = [run for run in runs if not run["error"] or run["checked"]]
    proposed = sum(1 for run in done if run["checked"])
    passed = sum(1 for run in done if run["passed"])
    return {
        "runs": len(done),
        "proposedRuns": proposed,
        "falsePositiveRuns": passed,
        "falsePositivePct": round(passed / len(done) * 100, 1) if done else None,
    }


def control_report(runs: list[dict] | None = None) -> dict:
    """전체 합계와 모델·프롬프트 버전별 오탐률. 같은 기사를 복제한 입력이라 갈림이 나오면 모두 오탐이다."""
    runs = load_control_runs() if runs is None else runs
    groups: dict[str, list[dict]] = {}
    for run in runs:
        key = f"{run.get('model') or '?'} · 프롬프트 {run.get('promptId') or '?'}"
        groups.setdefault(key, []).append(run)
    return _control_counts(runs) | {"byModel": {key: _control_counts(rows) for key, rows in groups.items()}}


def plant_report() -> dict:
    from . import plant

    return plant.report(load_plant_runs())


def evaluation() -> dict:
    return {"splits": split_report(), "pairs": pair_report(), "control": control_report(), "plant": plant_report()}
