import sys

from .pipeline import refresh

USAGE = "사용법: python -m galrim refresh | python -m galrim serve [포트] [수집 간격 분, 0이면 끔]"


def main(argv: list[str] | None = None) -> None:
    argv = list(sys.argv[1:] if argv is None else argv)
    if not argv or argv[0] not in {"refresh", "serve"}:
        raise SystemExit(USAGE)
    if argv[0] == "refresh":
        result = refresh()
        print(f"이번 수집 {result['fetchedCount']}건, 최근 7일 {result['windowCount']}건 (본문 {result['bodyCount']}건), "
              f"이슈 {len(result['issues'])}건")
        for feed in result["feeds"]:
            if feed["error"]:
                print(f"실패 {feed['url']} {feed['error']}")
        return
    from .web import serve
    port = int(argv[1]) if len(argv) > 1 else 8775
    every = int(argv[2]) if len(argv) > 2 else 30
    serve(port, every)


if __name__ == "__main__":
    main()
