import json
import sys

from .pipeline import analyze_runs, analyze_top, rebuild, refresh, run_controls, run_plants, sample_pairs, tune

USAGE = (
    "사용법: python -m galrim refresh | rebuild | analyze [이슈 수] [--force] [--run [이름]] | "
    "runs [이름...] | snapshot 이름 모델앞부분 | use-run 이름 | "
    "control [이슈 수] | plant [이슈 수] | sample-pairs [쌍 수] | tune | evaluate | health | "
    "serve [포트] [수집 간격 분, 0이면 끔]"
)
COMMANDS = {
    "refresh", "rebuild", "analyze", "runs", "snapshot", "use-run", "control", "plant",
    "sample-pairs", "tune", "evaluate", "health", "serve",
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


def main(argv: list[str] | None = None) -> None:
    argv = list(sys.argv[1:] if argv is None else argv)
    if not argv or argv[0] not in COMMANDS:
        raise SystemExit(USAGE)
    command = argv[0]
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
    every = int(argv[2]) if len(argv) > 2 else 30
    serve(port, every)


if __name__ == "__main__":
    main()
