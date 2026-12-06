"""명사 집합에 MinHash/LSH 후보 생성 후 TF-IDF 코사인과 평균 연결(UPGMA)로 군집화한다."""

import math
import time

import numpy as np

PRIME = 4294967291
MASK = 0xFFFFFFFF
BANDS = 64
ROWS = 2


def hash32(text: str) -> int:
    value = 2166136261
    for char in text:
        value ^= ord(char)
        value = (value * 16777619) & MASK
    return value


PERMS = [(1 + hash32(f"a-{i}") % 65534, hash32(f"b-{i}")) for i in range(BANDS * ROWS)]


def signature(words: set[str]) -> list[int]:
    values = [hash32(word) for word in words]
    if not values:
        return []
    return [min((a * item + b) % PRIME for item in values) for a, b in PERMS]


def jaccard(left: set[str], right: set[str]) -> float:
    if not left and not right:
        return 0.0
    union = len(left | right)
    return len(left & right) / union if union else 0.0


def _idf_table(token_sets: list[set[str]]) -> dict[str, float]:
    total = len(token_sets)
    df: dict[str, int] = {}
    for words in token_sets:
        for word in words:
            df[word] = df.get(word, 0) + 1
    return {word: math.log((total + 1) / (count + 1)) + 1.0 for word, count in df.items()}


def _tfidf_vectors(token_sets: list[set[str]], idf: dict[str, float]) -> list[dict[str, float]]:
    vectors: list[dict[str, float]] = []
    for words in token_sets:
        if not words:
            vectors.append({})
            continue
        weights = {word: idf.get(word, 1.0) for word in words}
        norm = math.sqrt(sum(value * value for value in weights.values()))
        if norm:
            vectors.append({word: value / norm for word, value in weights.items()})
        else:
            vectors.append({})
    return vectors


def cosine_sparse(left: dict[str, float], right: dict[str, float]) -> float:
    if not left or not right:
        return 0.0
    if len(left) > len(right):
        left, right = right, left
    return sum(weight * right[word] for word, weight in left.items() if word in right)


def _lsh_candidates(token_sets: list[set[str]]) -> list[tuple[int, int]]:
    count = len(token_sets)
    buckets: dict[str, list[int]] = {}
    seen: set[int] = set()
    pairs: list[tuple[int, int]] = []
    for index, words in enumerate(token_sets):
        if not words:
            continue
        signs = signature(words)
        for band in range(BANDS):
            key = f"{band}:{signs[band * ROWS]},{signs[band * ROWS + 1]}"
            bucket = buckets.setdefault(key, [])
            for other in bucket:
                pair_id = other * count + index
                if pair_id in seen:
                    continue
                seen.add(pair_id)
                pairs.append((other, index))
            bucket.append(index)
    return pairs


def _split_component_upgma(
    indexes: list[int],
    vectors: list[dict[str, float]],
    merge_threshold: float,
) -> list[list[int]]:
    """연결 성분이 클 때 평균 연결 계층 군집화(UPGMA)로 연쇄 병합을 방지한다."""
    size = len(indexes)
    if size <= 3:
        return [indexes]

    vocab: dict[str, int] = {}
    for idx in indexes:
        for word in vectors[idx]:
            if word not in vocab:
                vocab[word] = len(vocab)
    if not vocab:
        return [[idx] for idx in indexes]

    matrix = np.zeros((size, len(vocab)), dtype=np.float32)
    for row_i, idx in enumerate(indexes):
        for word, weight in vectors[idx].items():
            matrix[row_i, vocab[word]] = weight

    sim = matrix @ matrix.T
    np.fill_diagonal(sim, 0.0)

    clusters: list[list[int]] = [[i] for i in range(size)]
    sizes = [1] * size
    active = list(range(size))
    # Maintain average similarity matrix between active clusters
    avg = sim.astype(np.float64)

    while len(active) > 1:
        sub = avg[np.ix_(active, active)]
        # Mask diagonal with -1
        np.fill_diagonal(sub, -1.0)
        flat_pos = int(np.argmax(sub))
        a_pos, b_pos = divmod(flat_pos, len(active))
        best = float(sub[a_pos, b_pos])
        if best < merge_threshold:
            break
        ci, cj = active[a_pos], active[b_pos]
        if ci > cj:
            ci, cj = cj, ci
        ni, nj = sizes[ci], sizes[cj]
        total = ni + nj
        # Lance-Williams UPGMA update
        updated = (avg[ci] * ni + avg[cj] * nj) / total
        avg[ci, :] = updated
        avg[:, ci] = updated
        avg[ci, ci] = 0.0
        clusters[ci].extend(clusters[cj])
        sizes[ci] = total
        active.remove(cj)

    return [[indexes[pos] for pos in clusters[cid]] for cid in active]


def _group_cohesion(indexes: list[int], vectors: list[dict[str, float]]) -> float:
    size = len(indexes)
    if size < 2:
        return 1.0
    if size <= 40:
        total = 0.0
        pairs = 0
        for i in range(size):
            vi = vectors[indexes[i]]
            for j in range(i + 1, size):
                total += cosine_sparse(vi, vectors[indexes[j]])
                pairs += 1
        return round(total / pairs, 4) if pairs else 0.0
    # Fast NumPy centroid-based mean pairwise cosine: (||sum v||^2 - n) / (n*(n-1))
    vocab: dict[str, int] = {}
    for idx in indexes:
        for word in vectors[idx]:
            if word not in vocab:
                vocab[word] = len(vocab)
    if not vocab:
        return 0.0
    acc = np.zeros(len(vocab), dtype=np.float64)
    for idx in indexes:
        for word, weight in vectors[idx].items():
            acc[vocab[word]] += weight
    norm_sq = float(np.dot(acc, acc))
    return round(max(0.0, (norm_sq - size) / (size * (size - 1))), 4)


def _assemble_groups(
    articles: list[dict],
    token_sets: list[set[str]],
    vectors: list[dict[str, float]],
    components: list[list[int]],
    degree: list[int],
) -> list[dict]:
    built = []
    for indexes in components:
        indexes.sort(key=lambda item: (-degree[item], articles[item]["title"]))
        counts: dict[str, int] = {}
        for index in indexes:
            for word in token_sets[index]:
                counts[word] = counts.get(word, 0) + 1
        keywords = [word for word, _ in sorted(counts.items(), key=lambda item: (-item[1], item[0]))[:6]]
        members = [articles[index] for index in indexes]
        tokens = [token_sets[index] for index in indexes]
        built.append({
            "id": f"g-{hash32('|'.join(sorted(article['id'] for article in members)))}",
            "keywords": keywords,
            "articles": members,
            "tokens": tokens,
            "size": len(members),
            "cohesion": _group_cohesion(indexes, vectors),
        })
    built.sort(key=lambda group: (-group["size"], group["articles"][0]["title"]))
    return built


def cluster_baseline(
    articles: list[dict],
    token_sets: list[set[str]],
    threshold: float = 0.22,
) -> tuple[list[dict], dict]:
    """기존 베이스라인: MinHash/LSH + Jaccard + 단일 연결(Union-Find)."""
    if len(articles) != len(token_sets):
        raise ValueError("기사 수와 명사 집합 수가 다릅니다.")
    t0 = time.perf_counter()
    count = len(articles)
    idf = _idf_table(token_sets)
    vectors = _tfidf_vectors(token_sets, idf)
    pairs = _lsh_candidates(token_sets)

    parent = list(range(count))
    degree = [0] * count

    def root(index: int) -> int:
        while parent[index] != index:
            parent[index] = parent[parent[index]]
            index = parent[index]
        return index

    edges = 0
    for left, right in pairs:
        if jaccard(token_sets[left], token_sets[right]) >= threshold:
            parent[root(left)] = root(right)
            degree[left] += 1
            degree[right] += 1
            edges += 1

    comp_map: dict[int, list[int]] = {}
    for index in range(count):
        comp_map.setdefault(root(index), []).append(index)

    built = _assemble_groups(articles, token_sets, vectors, list(comp_map.values()), degree)
    elapsed_ms = round((time.perf_counter() - t0) * 1000, 1)
    total_pairs = count * (count - 1) // 2
    stats = {
        "method": "LSH + Jaccard(0.22) + Union-Find",
        "elapsedMs": elapsed_ms,
        "totalPairs": total_pairs,
        "candidatePairs": len(pairs),
        "verifiedEdges": edges,
        "reductionPct": round((1 - len(pairs) / total_pairs) * 100, 2) if total_pairs else 0.0,
    }
    return built, stats


def cluster_hybrid(
    articles: list[dict],
    token_sets: list[set[str]],
    jaccard_floor: float = 0.14,
    cosine_threshold: float = 0.26,
    merge_threshold: float = 0.24,
) -> tuple[list[dict], dict]:
    """하이브리드: MinHash/LSH 후보 생성 + TF-IDF 코사인 재검증 + 평균 연결(UPGMA) 분할."""
    if len(articles) != len(token_sets):
        raise ValueError("기사 수와 명사 집합 수가 다릅니다.")
    t0 = time.perf_counter()
    count = len(articles)
    idf = _idf_table(token_sets)
    vectors = _tfidf_vectors(token_sets, idf)
    pairs = _lsh_candidates(token_sets)

    parent = list(range(count))
    degree = [0] * count

    def root(index: int) -> int:
        while parent[index] != index:
            parent[index] = parent[parent[index]]
            index = parent[index]
        return index

    edges = 0
    for left, right in pairs:
        shared = len(token_sets[left] & token_sets[right])
        if shared < 2:
            continue
        if jaccard(token_sets[left], token_sets[right]) < jaccard_floor:
            continue
        if cosine_sparse(vectors[left], vectors[right]) >= cosine_threshold:
            parent[root(left)] = root(right)
            degree[left] += 1
            degree[right] += 1
            edges += 1

    comp_map: dict[int, list[int]] = {}
    for index in range(count):
        comp_map.setdefault(root(index), []).append(index)

    refined: list[list[int]] = []
    split_events = 0
    for indexes in comp_map.values():
        if len(indexes) > 3:
            subgroups = _split_component_upgma(indexes, vectors, merge_threshold)
            if len(subgroups) > 1:
                split_events += 1
            refined.extend(subgroups)
        else:
            refined.append(indexes)

    built = _assemble_groups(articles, token_sets, vectors, refined, degree)
    elapsed_ms = round((time.perf_counter() - t0) * 1000, 1)
    total_pairs = count * (count - 1) // 2
    stats = {
        "method": "LSH + TF-IDF 코사인(0.26) + 평균연결(UPGMA 0.24)",
        "elapsedMs": elapsed_ms,
        "totalPairs": total_pairs,
        "candidatePairs": len(pairs),
        "verifiedEdges": edges,
        "reductionPct": round((1 - len(pairs) / total_pairs) * 100, 2) if total_pairs else 0.0,
        "splitComponents": split_events,
    }
    return built, stats


def cluster(articles: list[dict], token_sets: list[set[str]], threshold: float = 0.22) -> list[dict]:
    """기본 군집화 진입점. 하이브리드 파이프라인을 사용한다."""
    built, _ = cluster_hybrid(articles, token_sets)
    return built
