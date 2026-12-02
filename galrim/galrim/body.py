"""기사 원문 페이지에서 본문 문단만 뽑는다. 실패하면 빈 문자열이다."""

import html
import json
import re
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from html.parser import HTMLParser

AGENT = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130 Safari/537.36"
LIMIT = 2500
SKIP = {"script", "style", "noscript", "nav", "header", "footer", "aside", "figure", "figcaption", "button", "form", "select", "iframe", "svg"}
BLOCK = {"p", "div", "br", "li", "h1", "h2", "h3", "h4", "section", "article", "td", "tr", "dd", "dt", "blockquote"}
INLINE = {"p", "span", "b", "strong", "em", "i", "u", "a", "font", "mark", "sup", "sub", "small", "blockquote"}
VOID = {"br", "img", "meta", "input", "hr", "link", "source", "wbr", "col", "area", "base", "embed", "param", "track"}
SENTENCE = re.compile(r"[가-힣][다요죠]\.")
NOISE = re.compile(
    r"무단\s*전재|재배포|저작권|copyright|ⓒ|©|구독|좋아요|기사제보|제보하기|"
    r"관련\s*기사|많이\s*본|추천\s*기사|광고|AD\b|댓글|로그인|공유하기|앱\s*다운",
    re.I,
)
BYLINE = re.compile(r"^\s*(?:\[[^\]]{1,20}\]\s*)?\([^)]{1,24}\)\s*(?:[가-힣]{2,4}(?:[ ·,][가-힣]{2,4})*\s*(?:기자|특파원|통신원))?\s*=\s*")
EMAIL = re.compile(r"[\w.+-]+@[\w-]+\.[\w.]+|\[?email\s*protected\]?", re.I)
CAPTION = re.compile(r"\d{4}\.\s?\d{1,2}\.\s?\d{1,2}\.?\s*(?:\[|$|[\w.+-]+@)|/\s*[가-힣A-Za-z]*(?:뉴스|연합|뉴시스|DB)\s*$|\(사진=[^)]*\)\s*$")


class _Blocks(HTMLParser):
    """문단마다 그 문단을 품은 요소들의 번호를 함께 남긴다."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.blocks: list[tuple[str, tuple[int, ...]]] = []
        self.buffer: list[str] = []
        self.stack: list[tuple[str, int]] = []
        self.count = 0
        self.skipping = 0

    def _flush(self):
        text = " ".join("".join(self.buffer).split())
        if text:
            owners = tuple(index for tag, index in self.stack if tag not in INLINE)
            self.blocks.append((text, owners))
        self.buffer = []

    def handle_starttag(self, tag, attrs):
        if tag in BLOCK:
            self._flush()
        if tag in VOID:
            return
        if tag in SKIP:
            self.skipping += 1
        self.count += 1
        self.stack.append((tag, self.count))

    def handle_startendtag(self, tag, attrs):
        if tag in BLOCK:
            self._flush()

    def handle_endtag(self, tag):
        if tag in BLOCK:
            self._flush()
        if not any(open_tag == tag for open_tag, _ in self.stack):
            return
        while self.stack:
            open_tag, _ = self.stack.pop()
            if open_tag in SKIP and self.skipping:
                self.skipping -= 1
            if open_tag == tag:
                break

    def handle_data(self, data):
        if not self.skipping:
            self.buffer.append(data)

    def close(self):
        super().close()
        self._flush()


def _korean_share(text: str) -> float:
    letters = [char for char in text if not char.isspace()]
    if not letters:
        return 0.0
    return sum("가" <= char <= "힣" for char in letters) / len(letters)


def _prose(block: str) -> bool:
    if len(block) < 30 or _korean_share(block) < 0.45:
        return False
    if CAPTION.search(block) and len(block) < 220:
        return False
    if NOISE.search(block) and len(block) < 160:
        return False
    return bool(SENTENCE.search(block))


def _json_ld_body(page: str) -> str:
    for raw in re.findall(r"<script[^>]+application/ld\+json[^>]*>(.*?)</script>", page, re.S | re.I):
        try:
            data = json.loads(raw.strip())
        except ValueError:
            continue
        stack = [data]
        while stack:
            node = stack.pop()
            if isinstance(node, list):
                stack.extend(node)
            elif isinstance(node, dict):
                text = node.get("articleBody")
                if isinstance(text, str) and len(text) > 120:
                    return " ".join(html.unescape(text).split())
                stack.extend(value for value in node.values() if isinstance(value, (dict, list)))
    return ""


def _arc_body(page: str) -> str:
    found = re.search(r"Fusion\.globalContent\s*=\s*(\{.*?\});\s*Fusion\.", page, re.S)
    if not found:
        return ""
    try:
        data = json.loads(found.group(1))
    except ValueError:
        return ""
    parts = [element.get("content", "") for element in data.get("content_elements", []) if element.get("type") == "text"]
    return " ".join(" ".join(html.unescape(re.sub(r"<[^>]+>", " ", part)).split()) for part in parts if part)


def _meta_lead(page: str) -> str:
    for name in ("og:description", "description", "twitter:description"):
        found = re.search(
            rf"<meta[^>]+(?:property|name)=[\"']{re.escape(name)}[\"'][^>]*content=[\"']([^\"']+)", page, re.I
        ) or re.search(rf"<meta[^>]+content=[\"']([^\"']+)[\"'][^>]*(?:property|name)=[\"']{re.escape(name)}[\"']", page, re.I)
        if found:
            text = " ".join(html.unescape(found.group(1)).split())
            if len(text) >= 30 and _korean_share(text) >= 0.45:
                return text
    return ""


def _main_region(page: str) -> str:
    """본문 문단을 가장 많이 직접 품은 요소 하나를 고르고, 그 안의 문단만 쓴다."""
    parser = _Blocks()
    try:
        parser.feed(page)
        parser.close()
    except Exception:
        return ""
    prose = [(text, owners) for text, owners in parser.blocks if owners and _prose(text)]
    if not prose:
        return ""
    weight: dict[int, int] = {}
    for text, owners in prose:
        weight[owners[-1]] = weight.get(owners[-1], 0) + len(text)
        if len(owners) > 1:
            weight[owners[-2]] = weight.get(owners[-2], 0) + len(text) // 2
    best = max(weight, key=weight.get)
    kept, seen = [], set()
    for text, owners in prose:
        if best not in owners or text in seen:
            continue
        seen.add(text)
        kept.append(BYLINE.sub("", text, count=1))
        if sum(map(len, kept)) >= LIMIT:
            break
    return " ".join(kept)


def extract(page: str) -> str:
    """구조화된 본문, 본문 영역, 요약 메타 순으로 시도한다."""
    text = _json_ld_body(page) or _arc_body(page) or _main_region(page) or _meta_lead(page)
    text = BYLINE.sub("", text, count=1)
    text = EMAIL.sub("", text)
    return text[:LIMIT].strip()


def _decode(raw: bytes, header: str) -> str:
    found = re.search(r"charset=([\w-]+)", header or "", re.I)
    if not found:
        found = re.search(rb"<meta[^>]+charset=[\"']?([\w-]+)", raw[:4000], re.I)
    charset = (found.group(1).decode() if isinstance(found.group(1), bytes) else found.group(1)) if found else "utf-8"
    if charset.lower() in {"euc-kr", "ks_c_5601-1987", "x-windows-949"}:
        charset = "cp949"
    try:
        return raw.decode(charset, errors="replace")
    except LookupError:
        return raw.decode("utf-8", errors="replace")


def _get(url: str, timeout: int = 12) -> tuple[str, str]:
    request = urllib.request.Request(url, headers={"User-Agent": AGENT, "Accept-Language": "ko-KR,ko;q=0.9"})
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return _decode(response.read(1_500_000), response.headers.get("Content-Type", "")), response.geturl()


class Throttled(Exception):
    """구글이 요청을 막았다. 이 기사는 다음 수집 때 다시 시도한다."""


GOOGLE = threading.Semaphore(1)
GOOGLE_GAP = 1.2
GOOGLE_PAUSE = 600
_blocked_until = 0.0


def google_target(url: str) -> str:
    """구글 뉴스 RSS 링크를 원문 주소로 푼다. 한 번 막히면 이번 수집의 나머지 구글 기사는 다음으로 미룬다."""
    global _blocked_until
    found = re.search(r"/articles/([^?/]+)", url)
    if not found:
        return ""
    if time.time() < _blocked_until:
        raise Throttled()
    with GOOGLE:
        try:
            target = _google_target(found.group(1))
        except urllib.error.HTTPError as error:
            if error.code == 429:
                _blocked_until = time.time() + GOOGLE_PAUSE
                raise Throttled() from error
            raise
        time.sleep(GOOGLE_GAP)
        return target


def _google_target(token: str) -> str:
    page, _ = _get(f"https://news.google.com/articles/{token}?hl=ko&gl=KR&ceid=KR:ko")
    signature = re.search(r'data-n-a-sg="([^"]+)"', page)
    stamp = re.search(r'data-n-a-ts="([^"]+)"', page)
    if not signature or not stamp:
        return ""
    inner = json.dumps([
        "garturlreq",
        [["X", "X", ["X", "X"], None, None, 1, 1, "KR:ko", None, 1, None, None, None, None, None, 0, 1],
         "X", "X", 1, [1, 1, 1], 1, 1, None, 0, 0, None, 0],
        token, int(stamp.group(1)), signature.group(1),
    ])
    payload = urllib.parse.urlencode({"f.req": json.dumps([[["Fbv4je", inner, None, "generic"]]])}).encode()
    request = urllib.request.Request(
        "https://news.google.com/_/DotsSplashUi/data/batchexecute",
        data=payload,
        headers={"User-Agent": AGENT, "Content-Type": "application/x-www-form-urlencoded;charset=UTF-8"},
        method="POST",
    )
    with urllib.request.urlopen(request, timeout=12) as response:
        text = response.read().decode("utf-8", errors="replace")
    target = re.search(r'\\"(https?://[^"\\]+)\\"', text)
    return target.group(1) if target and "google.com" not in target.group(1) else ""


def fetch_body(url: str) -> tuple[str, str]:
    """본문과 실제 원문 주소를 돌려준다."""
    if not url:
        return "", ""
    target = google_target(url) if "news.google.com" in url else url
    if not target:
        return "", ""
    page, final = _get(target)
    return extract(page), final
