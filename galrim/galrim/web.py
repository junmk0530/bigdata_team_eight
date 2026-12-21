import json
import os
import threading
import time
import urllib.parse
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from . import health, mode
from .analytics import summarize
from .compose import comparison_for
from .evaluate import PAIR_LABELS, SPLIT_LABELS, review_queue
from .page import render_analytics, render_home, render_issue, render_message, render_review, render_review_pairs
from .pipeline import ask, find, load, refresh
from .store import (
    load_articles_by_ids,
    load_pair_labels,
    load_pair_samples,
    load_split_labels,
    save_pair_label,
    save_split_label,
)


def _who(params: dict) -> str:
    return " ".join((params.get("who") or [""])[0].split())[:20]


LIMITER = mode.build_limiter()
CLOSED_IN_PUBLIC = ("/review", "/refresh", "/health")


class Handler(BaseHTTPRequestHandler):
    def _visitor(self) -> str:
        forwarded = (self.headers.get("X-Forwarded-For") or "").split(",")[0].strip()
        return (forwarded or self.client_address[0])[:64]

    def _closed(self, path: str) -> bool:
        """공개 모드에서는 수집·검수·상태 재확인을 닫는다."""
        return mode.public() and any(path == base or path.startswith(base + "/") for base in CLOSED_IN_PUBLIC)

    def _send(self, body: str, status: int = 200, content_type: str = "text/html; charset=utf-8") -> None:
        data = body.encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def _redirect(self, location: str, status: int = 303) -> None:
        self.send_response(status)
        self.send_header("Location", location)
        self.send_header("Content-Length", "0")
        self.end_headers()

    def do_GET(self) -> None:
        parsed = urllib.parse.urlsplit(self.path)
        path = parsed.path
        params = urllib.parse.parse_qs(parsed.query)
        result = load()
        if self._closed(path):
            self._send(render_message("공개 서비스에서는 제공하지 않는 화면입니다", "이 화면은 팀 내부용입니다.", result), 404)
            return
        if path == "/":
            field = (params.get("field") or [""])[0]
            self._send(render_home(result, field=field))
            return
        if path == "/analytics":
            self._send(render_analytics(result))
            return
        if path == "/api/summary":
            self._send(json.dumps(summarize(result), ensure_ascii=False, indent=2), content_type="application/json; charset=utf-8")
            return
        if path == "/review":
            who = _who(params)
            self._send(render_review(result, who, review_queue(result), load_split_labels()))
            return
        if path == "/review/pairs":
            who = _who(params)
            samples = load_pair_samples()
            ids = sorted({row["leftId"] for row in samples} | {row["rightId"] for row in samples})
            self._send(render_review_pairs(result, who, samples, load_articles_by_ids(ids), load_pair_labels()))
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

    def _form(self) -> dict[str, str]:
        length = min(int(self.headers.get("Content-Length") or 0), 20000)
        data = urllib.parse.parse_qs(self.rfile.read(length).decode("utf-8")) if length else {}
        return {key: values[0].strip() for key, values in data.items() if values}

    def do_POST(self) -> None:
        path = self.path.split("?", 1)[0]
        if self._closed(path):
            self._send(render_message("공개 서비스에서는 사용할 수 없는 기능입니다", "기사 수집은 서버가 주기적으로 알아서 합니다.", load()), 403)
            return
        if path in ("/review/split", "/review/pair"):
            form = self._form()
            who = _who({"who": [form.get("who", "")]})
            key = form.get("key", "")
            label = form.get("label", "")
            now = datetime.now(timezone.utc).isoformat()
            back = "/review" if path == "/review/split" else "/review/pairs"
            valid = SPLIT_LABELS if path == "/review/split" else PAIR_LABELS
            if not who or not key or label not in valid:
                self._send(render_message("판정을 저장하지 못했습니다", "검수자 이름과 판정을 모두 골라 주세요.", load()), 400)
                return
            if path == "/review/split":
                save_split_label(key, who, form.get("issue", ""), form.get("type", ""), label, form.get("note", "")[:200], now)
            else:
                save_pair_label(key, who, label, now)
            self._redirect(f"{back}?who={urllib.parse.quote(who)}")
            return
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
            limited = mode.public()
            if limited:
                issue = find(load(), issue_id)
                saved = comparison_for(issue) if issue else None
                if saved and saved.get("splits"):  # 저장된 분석은 공개 서비스에서 덮어쓰지 않는다
                    self._redirect("/issue/" + issue_id)
                    return
                allowed, reason = LIMITER.begin(self._visitor())
                if not allowed:
                    self._send(render_message("지금은 AI 비교를 실행할 수 없습니다", reason, load(), back="/issue/" + issue_id), 429)
                    return
            try:
                comparison = ask(issue_id)
            except Exception as error:
                self._send(render_message("갈린 말을 찾지 못했습니다", str(error), load()), 502)
                return
            finally:
                if limited:
                    LIMITER.finish()
            if comparison is None:
                self._send(render_message("이슈가 없습니다", "7일이 지나 빠졌거나 묶음이 바뀌었습니다. 순위에서 다시 골라 주세요.", load()), 404)
                return
            health.note(comparison)
            if comparison.get("kept"):
                self._send(render_message(
                    "새로 비교하지 못했습니다",
                    f"{health.status()['message']} 이전에 저장된 분석은 그대로 남겨 두었습니다.",
                    load(),
                    back="/issue/" + issue_id,
                ), 503)
                return
            self._redirect("/issue/" + issue_id)
            return
        if path == "/health":
            health.refresh()
            self._redirect("/analytics")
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
    health.refresh_async()
    if every > 0:
        threading.Thread(target=_collect_every, args=(every,), daemon=True).start()
    host = os.environ.get("GALRIM_HOST", "").strip() or "127.0.0.1"
    server = ThreadingHTTPServer((host, port), Handler)
    notes = [f"{every}분마다 수집" if every > 0 else "수집 끔", "공개 모드" if mode.public() else "로컬 모드"]
    print(f"http://{host}:{port}  ({', '.join(notes)})")
    server.serve_forever()
