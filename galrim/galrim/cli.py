import json
import sys

from .pipeline import analyze_top, rebuild, refresh, run_controls, sample_pairs, tune

USAGE = (
    "사용법: python -m galrim refresh | rebuild | analyze [이슈 수] [--force] | "
    "control [이슈 수] | sample-pairs [쌍 수] | tune | evaluate | "
    "serve [포트] [수집 간격 분, 0이면 끔]"
)
COMMANDS = {"refresh", "rebuild", "analyze", "control", "sample-pairs", "tune", "evaluate", "serve"}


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
    if command == "analyze":
        limit = int(argv[1]) if len(argv) > 1 else 20
        force = "--force" in argv[2:]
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
