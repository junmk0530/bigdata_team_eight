import threading
import time
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from .page import render_home, render_issue, render_message
from .pipeline import ask, find, load, refresh


class Handler(BaseHTTPRequestHandler):
    def _send(self, body: str, status: int = 200) -> None:
        data = body.encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def _redirect(self, location: str, status: int = 303) -> None:
        self.send_response(status)
        self.send_header("Location", location)
        self.send_header("Content-Length", "0")
        self.end_headers()

    def do_GET(self) -> None:
        path = self.path.split("?", 1)[0]
        result = load()
        if path == "/":
            self._send(render_home(result))
            return
        if path.startswith("/item/"):
            self._redirect("/issue/" + path.removeprefix("/item/"), 301)
            return
        if path.startswith("/issue/"):
            issue = find(result, path.removeprefix("/issue/"))
            if issue is None:
                self._send(render_message("이슈가 없습니다", "7일이 지나 빠졌거나 묶음이 바뀌었습니다. 순위에서 다시 골라 주세요.", result), 404)
                return
            self._send(render_issue(result, issue))
            return
        self._send(render_message("페이지가 없습니다", "목록으로 돌아가 주세요.", result), 404)

    def do_POST(self) -> None:
        path = self.path.split("?", 1)[0]
        if path == "/refresh":
            try:
                refresh()
            except Exception as error:
                self._send(render_message("기사를 모으지 못했습니다", str(error), load()), 502)
                return
            self._redirect("/")
            return
        if path.startswith("/issue/") and path.endswith("/compare"):
            issue_id = path.removeprefix("/issue/").removesuffix("/compare").strip("/")
            try:
                comparison = ask(issue_id)
            except Exception as error:
                self._send(render_message("갈린 말을 찾지 못했습니다", str(error), load()), 502)
                return
            if comparison is None:
                self._send(render_message("이슈가 없습니다", "7일이 지나 빠졌거나 묶음이 바뀌었습니다. 순위에서 다시 골라 주세요.", load()), 404)
                return
            self._redirect("/issue/" + issue_id)
            return
        self._send(render_message("페이지가 없습니다", "목록으로 돌아가 주세요.", load()), 404)

    def log_message(self, fmt: str, *args) -> None:
        print(f"{self.address_string()} {fmt % args}")


def _age_minutes() -> float | None:
    result = load()
    if not result or not result.get("fetchedAt"):
        return None
    fetched = datetime.fromisoformat(result["fetchedAt"])
    return (datetime.now(timezone.utc) - fetched).total_seconds() / 60


def _collect_every(minutes: int) -> None:
    while True:
        age = _age_minutes()
        if age is None or age >= minutes:
            try:
                result = refresh()
                print(f"수집 {result['fetchedCount']}건, 7일 {result['windowCount']}건, 이슈 {len(result['issues'])}건")
            except Exception as error:
                print(f"수집 실패 {error}")
            age = 0
        time.sleep(max(60, (minutes - age) * 60))


def serve(port: int = 8775, every: int = 30) -> None:
    if every > 0:
        threading.Thread(target=_collect_every, args=(every,), daemon=True).start()
    server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    print(f"http://127.0.0.1:{port}  ({every}분마다 수집)" if every > 0 else f"http://127.0.0.1:{port}")
    server.serve_forever()
