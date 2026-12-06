"""군집화 알고리즘 비교 벤치마크: Baseline(LSH+Union-Find) vs Hybrid(LSH+TF-IDF+UPGMA)."""

from .cluster import cluster_baseline, cluster_hybrid
from .rank import outlets as outlet_names


def _summarize(groups: list[dict], raw_stats: dict) -> dict:
    issues = [group for group in groups if len(outlet_names(group["articles"])) >= 2]
    sizes = sorted(group["size"] for group in issues)
    cohesions = [group.get("cohesion", 0.0) for group in issues]
    weighted_cohesion = (
        sum(group.get("cohesion", 0.0) * group["size"] for group in issues)
        / sum(group["size"] for group in issues)
        if issues
        else 0.0
    )
    giant_20 = sum(1 for size in sizes if size >= 20)
    giant_50 = sum(1 for size in sizes if size >= 50)
    return {
        **raw_stats,
        "issueCount": len(issues),
        "clusteredArticles": sum(sizes),
        "maxClusterSize": sizes[-1] if sizes else 0,
        "medianClusterSize": sizes[len(sizes) // 2] if sizes else 0,
        "giantClusters20": giant_20,
        "giantClusters50": giant_50,
        "meanCohesion": round(sum(cohesions) / len(cohesions), 4) if cohesions else 0.0,
        "weightedCohesion": round(weighted_cohesion, 4),
    }


def compare_methods(articles: list[dict], token_sets: list[set[str]]) -> tuple[list[dict], dict]:
    """두 알고리즘을 같은 데이터셋에서 실행해 하이브리드 군집과 비교 지표를 반환한다."""
    base_groups, base_stats = cluster_baseline(articles, token_sets)
    hyb_groups, hyb_stats = cluster_hybrid(articles, token_sets)
    report = {
        "baseline": _summarize(base_groups, base_stats),
        "hybrid": _summarize(hyb_groups, hyb_stats),
    }
    return hyb_groups, report
