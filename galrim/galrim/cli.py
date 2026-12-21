import json
import sys

from .pipeline import analyze_runs, analyze_top, rebuild, refresh, run_controls, run_plants, sample_pairs, tune

USAGE = (
    "사용법: python -m galrim restore-data [--force] | pack-data | "
    "refresh | rebuild | analyze [이슈 수] [--force] [--run [이름]] | "
    "runs [이름...] | snapshot 이름 모델앞부분 | use-run 이름 | "
    "export-labels 파일.json 검수자 | import-labels 파일.json... | "
    "push-review [쌍 수] [--prune] | pull-labels [--save 폴더] | review-status | "
    "control [이슈 수] | plant [이슈 수] | sample-pairs [쌍 수] | tune | evaluate | health | "
    "serve [포트] [수집 간격 분, 기본 0이면 끔]"
)
COMMANDS = {
    "restore-data", "pack-data", "refresh", "rebuild", "analyze", "runs", "snapshot", "use-run", "control", "plant", "export-labels", "import-labels",
    "push-review", "pull-labels", "review-status", "sample-pairs", "tune", "evaluate", "health", "serve",
}


def _print_result(result: dict) -> None:
    counts = result.get("categoryCounts") or {}
    fields = ", ".join(f"{name} {count}" for name, count in counts.items() if count)
    print(
        f"이번 수집 {result['fetchedCount']}건, 최근 7일 {result['windowCount']}건 "
        f"(본문 {result['bodyCount']}건), 이슈 {len(result['issues'])}건"
    )
    if fields:
        print(fields)
    bench = result.get("benchmark") or {}
    base, hyb = bench.get("baseline"), bench.get("hybrid")
    if base and hyb:
        print(
            f"군집 비교: 베이스라인 최대 {base['maxClusterSize']}건 -> "
            f"하이브리드 최대 {hyb['maxClusterSize']}건 ({hyb['splitComponents']}개 분할)"
        )


def _cloud(command: str, args: list[str]) -> None:
    from datetime import datetime, timezone
    from pathlib import Path
    from . import labelsync, reviewcloud
    from .evaluate import PAIR_LABELS, SPLIT_LABELS, review_queue
    from .pipeline import load
    from .store import load_articles_by_ids, load_pair_samples

    try:
        if command == "push-review":
            limit = int(args[0]) if args else 100
            samples = load_pair_samples()
            ids = sorted({row["leftId"] for row in samples} | {row["rightId"] for row in samples})
            splits = reviewcloud.split_items(review_queue(load()))
            pairs = reviewcloud.pair_items(samples, load_articles_by_ids(ids), limit)
            print(f"갈림 {reviewcloud.push('split', splits, prune='--prune' in args)}건, "
                  f"기사 쌍 {reviewcloud.push('pair', pairs, prune='--prune' in args)}건을 올렸습니다.")
        elif command == "review-status":
            state = reviewcloud.status()
            print("올린 항목:", state.get("items"))
            for row in state.get("labels") or []:
                print(f"  {row['annotator']} · {'갈림' if row['kind'] == 'split' else '기사 쌍'} {row['count']}건 (마지막 {row['last'][:16]})")
        else:
            payloads = reviewcloud.pull(datetime.now(timezone.utc).isoformat())
            if "--save" in args:
                for path in reviewcloud.save_files(payloads, Path(args[args.index("--save") + 1])):
                    print("저장:", path)
            split_keys, pair_keys = labelsync.current_keys()
            for payload in payloads.values():
                stats = labelsync.import_labels(payload, split_keys, pair_keys, set(SPLIT_LABELS), set(PAIR_LABELS))
                print(
                    f"{stats['annotator']}: 갈림 {stats['splitAdded']}건 추가·{stats['splitKept']}건 유지·{stats['splitUnknown']}건 다른 데이터, "
                    f"기사 쌍 {stats['pairAdded']}건 추가·{stats['pairKept']}건 유지·{stats['pairUnknown']}건 다른 데이터"
                )
            if not payloads:
                print("아직 판정이 없습니다.")
    except (reviewcloud.CloudError, ValueError, IndexError) as error:
        raise SystemExit(str(error) or "인자를 확인해 주세요.") from None


def main(argv: list[str] | None = None) -> None:
    argv = list(sys.argv[1:] if argv is None else argv)
    if not argv or argv[0] not in COMMANDS:
        raise SystemExit(USAGE)
    command = argv[0]
    if command in ("restore-data", "pack-data"):
        from . import snapshot
        try:
            if command == "pack-data":
                manifest = snapshot.pack()
                size = snapshot.ARCHIVE_PATH.stat().st_size / 2**20
                print(f"{snapshot.ARCHIVE_PATH} ({size:.1f}MB)에 {len(manifest['files'])}개 파일을 묶었습니다.")
            else:
                manifest = snapshot.restore(force="--force" in argv)
                print(f"스냅샷({manifest['createdAt']})의 {len(manifest['files'])}개 파일을 data 폴더에 풀고 해시를 확인했습니다.")
        except (FileNotFoundError, FileExistsError, ValueError) as error:
            raise SystemExit(str(error)) from None
        return
    if command == "refresh":
        result = refresh()
        _print_result(result)
        for feed in result["feeds"]:
            if feed["error"]:
                print(f"실패 {feed['url']} {feed['error']}")
        return
    if command == "rebuild":
        _print_result(rebuild())
        return
    if command == "runs":
        from . import runs
        print(runs.format_report(runs.report(argv[1:] or None)))
        return
    if command == "snapshot":
        from . import runs
        if len(argv) < 3:
            raise SystemExit("사용법: python -m galrim snapshot 이름 모델이름앞부분  (예: snapshot gemini-lite OpenAI)")
        print(f"'{argv[1]}'에 {runs.snapshot_active(argv[1], argv[2])}건을 복사했습니다.")
        return
    if command == "use-run":
        from . import runs
        if len(argv) < 2:
            raise SystemExit("사용법: python -m galrim use-run 이름")
        print(f"'{argv[1]}'의 {runs.use_run(argv[1])}건을 화면용 저장분으로 올렸습니다.")
        return
    if command == "analyze":
        rest = argv[1:]
        limit = int(rest[0]) if rest and rest[0].isdigit() else 20
        force = "--force" in rest
        if "--run" in rest:
            from . import runs
            position = rest.index("--run") + 1
            given = rest[position] if position < len(rest) and not rest[position].startswith("--") else ""
            rows = analyze_runs(limit, given or runs.default_tag(), force)
            ok = sum(1 for row in rows if not row.get("error"))
            splits = sum(row.get("splits", 0) for row in rows)
            print(f"실행 기록 '{given or runs.default_tag()}': 대상 {len(rows)}건, 성공 {ok}건, 갈림 {splits}건")
            return
        rows = analyze_top(limit=limit, force=force)
        ok = sum(1 for row in rows if not row.get("error"))
        splits = sum(row.get("splits", 0) for row in rows)
        empty = sum(1 for row in rows if not row.get("error") and not row.get("splits"))
        print(f"배치 분석 완료: 대상 {len(rows)}건, 성공 {ok}건, 갈림 {splits}건, 갈림 없음 {empty}건")
        return
    if command == "control":
        runs = run_controls(int(argv[1]) if len(argv) > 1 else 10)
        hits = sum(1 for run in runs if run.get("splits"))
        print(f"대조군 {len(runs)}건 중 갈림이 나온 건 {hits}건 (모두 오탐)")
        return
    if command == "export-labels":
        from datetime import datetime, timezone
        from pathlib import Path
        from . import labelsync
        names = labelsync.annotators()
        if len(argv) < 3:
            raise SystemExit(
                "사용법: python -m galrim export-labels 파일.json 검수자이름\n"
                f"이 PC에 라벨이 있는 검수자: {', '.join(names) or '없음'}"
            )
        if argv[2] not in names:
            raise SystemExit(f"'{argv[2]}'의 라벨이 없습니다. 이 PC의 검수자: {', '.join(names) or '없음'}")
        payload = labelsync.export_labels(argv[2], datetime.now(timezone.utc).isoformat())
        labelsync.write_file(Path(argv[1]), payload)
        print(f"{argv[2]}: 갈림 {len(payload['splitLabels'])}건, 기사 쌍 {len(payload['pairLabels'])}건을 {argv[1]}에 저장했습니다.")
        return
    if command == "import-labels":
        from pathlib import Path
        from . import labelsync
        from .evaluate import PAIR_LABELS, SPLIT_LABELS
        if len(argv) < 2:
            raise SystemExit("사용법: python -m galrim import-labels 파일.json [파일.json ...]")
        from glob import glob
        names = [match for name in argv[1:] for match in (sorted(glob(name)) if any(c in name for c in "*?[") else [name])]
        if not names:
            raise SystemExit(f"맞는 파일이 없습니다: {' '.join(argv[1:])}")
        split_keys, pair_keys = labelsync.current_keys()
        for name in names:
            try:
                stats = labelsync.import_labels(
                    labelsync.read_file(Path(name)), split_keys, pair_keys, set(SPLIT_LABELS), set(PAIR_LABELS),
                )
            except ValueError as error:
                print(f"건너뜀 {name}: {error}")
                continue
            print(
                f"{name} ({stats['annotator']}): 갈림 {stats['splitAdded']}건 추가·{stats['splitKept']}건 유지·"
                f"{stats['splitUnknown']}건 다른 데이터, 기사 쌍 {stats['pairAdded']}건 추가·{stats['pairKept']}건 유지·"
                f"{stats['pairUnknown']}건 다른 데이터, 형식 오류 {stats['invalid']}건"
            )
        return
    if command in ("push-review", "pull-labels", "review-status"):
        _cloud(command, argv[1:])
        return
    if command == "plant":
        rows = run_plants(int(argv[1]) if len(argv) > 1 else 10)
        from .evaluate import plant_report
        for model, entry in plant_report().items():
            print(
                f"[{model}] 숫자 변조 {entry['runs']}건 중 정확히 짚음 {entry['strict']}건({entry['strictPct']}%), "
                f"다른 갈림만 제시 {entry['loose']}건, 못 찾음 {entry['miss']}건, 검증 탈락 {entry['dropped']}건, 호출 실패 {entry['error']}건"
            )
        return
    if command == "sample-pairs":
        added = sample_pairs(int(argv[1]) if len(argv) > 1 else 200)
        print(f"검수용 기사 쌍 {added}건을 추가했습니다. /review/pairs 에서 판정하세요.")
        return
    if command == "tune":
        rows = tune()
        if not rows:
            print("판정된 기사 쌍이 없습니다. sample-pairs 후 /review/pairs 에서 먼저 판정하세요.")
            return
        for row in rows:
            print(f"코사인 {row['cosine']:.2f} 병합 {row['merge']:.2f} -> 정밀도 {row['precision']} 재현율 {row['recall']} F1 {row['f1']}")
        return
    if command == "health":
        from .compose import model_health
        state = model_health()
        print(("정상: " if state["ok"] else "불가: ") + state["message"])
        return
    if command == "evaluate":
        from .evaluate import evaluation
        print(json.dumps(evaluation(), ensure_ascii=False, indent=2))
        return
    from .web import serve
    port = int(argv[1]) if len(argv) > 1 else 8775
    every = int(argv[2]) if len(argv) > 2 else 0
    serve(port, every)


if __name__ == "__main__":
    main()
