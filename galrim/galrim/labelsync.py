"""검수 라벨 내보내기·합치기. 팀원이 각자 PC에서 판정한 뒤 라벨만 한 곳으로 모은다.

판정은 같은 데이터(data/galrim.db, data/live.json)를 본 라벨끼리만 합친다. 키를 모르는 라벨은 걸러 건수를 알려 준다.
"""

import json
from pathlib import Path

from .store import load_pair_labels, load_pair_samples, load_split_labels, save_pair_label, save_split_label

VERSION = 1


def annotators(db_path: Path | None = None) -> list[str]:
    names = {row["annotator"] for row in load_split_labels(db_path)} | {row["annotator"] for row in load_pair_labels(db_path)}
    return sorted(names)


def export_labels(annotator: str, exported_at: str, db_path: Path | None = None) -> dict:
    return {
        "version": VERSION,
        "annotator": annotator,
        "exportedAt": exported_at,
        "splitLabels": [
            {key: row[key] for key in ("splitKey", "issueId", "type", "label", "note", "at")}
            for row in load_split_labels(db_path) if row["annotator"] == annotator
        ],
        "pairLabels": [
            {key: row[key] for key in ("pairKey", "label", "at")}
            for row in load_pair_labels(db_path) if row["annotator"] == annotator
        ],
    }


def import_labels(
    payload: dict, valid_split_keys: set[str], valid_pair_keys: set[str], split_vocab: set[str], pair_vocab: set[str],
    db_path: Path | None = None,
) -> dict:
    """합친 건수와 걸러낸 건수를 돌려준다. 같은 사람이 같은 항목에 이미 있으면 더 늦게 저장한 쪽을 쓴다."""
    if payload.get("version") != VERSION or not str(payload.get("annotator") or "").strip():
        raise ValueError("라벨 파일 형식이 맞지 않습니다.")
    name = str(payload["annotator"]).strip()[:20]
    existing_splits = {(row["splitKey"], row["annotator"]): row["at"] for row in load_split_labels(db_path)}
    existing_pairs = {(row["pairKey"], row["annotator"]): row["at"] for row in load_pair_labels(db_path)}
    stats = {"annotator": name, "splitAdded": 0, "splitKept": 0, "splitUnknown": 0,
             "pairAdded": 0, "pairKept": 0, "pairUnknown": 0, "invalid": 0}
    for row in payload.get("splitLabels") or []:
        key, label, at = row.get("splitKey"), row.get("label"), row.get("at") or ""
        if label not in split_vocab or not key:
            stats["invalid"] += 1
        elif key not in valid_split_keys:
            stats["splitUnknown"] += 1
        elif existing_splits.get((key, name), "") >= at and (key, name) in existing_splits:
            stats["splitKept"] += 1
        else:
            save_split_label(key, name, row.get("issueId") or "", row.get("type") or "", label, (row.get("note") or "")[:200], at, db_path)
            stats["splitAdded"] += 1
    for row in payload.get("pairLabels") or []:
        key, label, at = row.get("pairKey"), row.get("label"), row.get("at") or ""
        if label not in pair_vocab or not key:
            stats["invalid"] += 1
        elif key not in valid_pair_keys:
            stats["pairUnknown"] += 1
        elif existing_pairs.get((key, name), "") >= at and (key, name) in existing_pairs:
            stats["pairKept"] += 1
        else:
            save_pair_label(key, name, label, at, db_path)
            stats["pairAdded"] += 1
    return stats


def current_keys(db_path: Path | None = None) -> tuple[set[str], set[str]]:
    """지금 이 PC의 데이터에서 검수 대상이 되는 갈림 키와 기사 쌍 키."""
    from .evaluate import review_queue
    from .pipeline import load

    splits = {item["key"] for item in review_queue(load())}
    pairs = {row["pairKey"] for row in load_pair_samples(db_path)}
    return splits, pairs


def write_file(path: Path, payload: dict) -> None:
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


def read_file(path: Path) -> dict:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        raise ValueError(f"{path} 파일을 읽을 수 없습니다.") from None
    if not isinstance(data, dict):
        raise ValueError(f"{path} 파일 형식이 맞지 않습니다.")
    return data
