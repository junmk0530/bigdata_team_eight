"""여러 매체의 최신 기사 RSS를 모은다. 실패한 피드는 건너뛴다."""

import hashlib
import html
import re
import urllib.request
import xml.etree.ElementTree as ET
from email.utils import parsedate_to_datetime

FEEDS = [
    "https://news.google.com/rss?hl=ko&gl=KR&ceid=KR:ko",
    "https://news.google.com/rss/headlines/section/topic/NATION?hl=ko&gl=KR&ceid=KR:ko",
    "https://news.google.com/rss/headlines/section/topic/WORLD?hl=ko&gl=KR&ceid=KR:ko",
    "https://news.google.com/rss/headlines/section/topic/BUSINESS?hl=ko&gl=KR&ceid=KR:ko",
    "https://news.google.com/rss/headlines/section/topic/POLITICS?hl=ko&gl=KR&ceid=KR:ko",
    "https://www.yna.co.kr/rss/news.xml",
    "https://www.khan.co.kr/rss/rssdata/total_news.xml",
    "https://www.hani.co.kr/rss/",
    "https://rss.donga.com/total.xml",
    "https://www.chosun.com/arc/outboundfeeds/rss/?outputType=xml",
    "https://news.sbs.co.kr/news/SectionRssFeed.do?sectionId=01&plink=RSSREADER",
    "https://news.sbs.co.kr/news/SectionRssFeed.do?sectionId=03&plink=RSSREADER",
    "https://news-ex.jtbc.co.kr/v1/get/rss/newsflesh",
    "https://newsis.com/RSS/sokbo.xml",
    "https://www.mk.co.kr/rss/30000001/",
    "https://www.hankyung.com/feed/all-news",
    "https://www.segye.com/Articles/RSSList/segye_recent.xml",
    "https://rss.ohmynews.com/rss/ohmynews.xml",
    "https://rss.mt.co.kr/mt_news.xml",
    "https://www.sedaily.com/rss/newsall",
    "https://www.asiae.co.kr/rss/all.htm",
]
FEED_SOURCE = {
    "yna.co.kr": "연합뉴스",
    "khan.co.kr": "경향신문",
    "hani.co.kr": "한겨레",
    "donga.com": "동아일보",
    "chosun.com": "조선일보",
    "sbs.co.kr": "SBS",
    "jtbc.co.kr": "JTBC",
    "newsis.com": "뉴시스",
    "mk.co.kr": "매일경제",
    "hankyung.com": "한국경제",
    "segye.com": "세계일보",
    "ohmynews.com": "오마이뉴스",
    "mt.co.kr": "머니투데이",
    "sedaily.com": "서울경제",
    "asiae.co.kr": "아시아경제",
}
ALIASES = {"한겨레신문": "한겨레"}
TAG = re.compile(r"<[^>]+>")
DATELINE = re.compile(r"\([^)]{1,16}=([^)]{2,16})\)")
BYLINE = re.compile(r"^\s*(?:\[[^\]]{1,20}\]\s*)?\([^)]{1,20}\)\s*(?:[가-힣]{2,4}(?:[ ·,][가-힣]{2,4})*\s*(?:기자|특파원|통신원))?\s*=?\s*")
BRIEF = re.compile(r"^\s*\[[^\]]*(?:소식|게시판|인사|부고|동정|날씨|운세|포토|사진|화보|모닝|브리핑|오늘의|헤드라인)[^\]]*\]")
NOT_SOURCE = re.compile(r"^[\d\s:.\-/]+$")


def _text(value: str | None) -> str:
    return " ".join(TAG.sub(" ", html.unescape(value or "")).split())


def outlet_name(name: str) -> str:
    """구글 뉴스의 'SBS 뉴스'와 SBS 피드의 'SBS'를 같은 언론사로 센다."""
    name = " ".join(name.split())
    name = ALIASES.get(name, name)
    if name.endswith(" 뉴스") and name[:-3].isascii():
        name = name[:-3]
    return name


def resolve_source(title: str, summary: str, author: str, feed_url: str) -> tuple[str, str]:
    """언론사 자체 피드는 피드 주인이 출처다. author 칸에는 기자 이름이 들어 있기도 하다."""
    source = next((name for host, name in FEED_SOURCE.items() if host in feed_url), "")
    if source:
        if title.endswith(" - " + source):
            title = title[: -(len(source) + 3)].strip()
        return title, source
    source = author.strip()
    if source and title.endswith(" - " + source):
        title = title[: -(len(source) + 3)].strip()
    if not source and " - " in title:
        title, source = title.rsplit(" - ", 1)
        title, source = title.strip(), source.strip()
    if not source:
        found = DATELINE.search(summary)
        source = found.group(1).strip() if found else ""
    if NOT_SOURCE.match(source):
        source = ""
    return title, outlet_name(source) if source else "출처 미상"


def clean_summary(summary: str, feed_url: str) -> str:
    if "news.google.com" in feed_url:
        return ""
    return BYLINE.sub("", summary, count=1).strip()


def is_brief(title: str) -> bool:
    return bool(BRIEF.match(title))


def _items(root: ET.Element):
    items = root.findall("./channel/item")
    if items:
        return items
    ns = {"a": "http://www.w3.org/2005/Atom"}
    return root.findall("a:entry", ns)


def fetch_feeds(limit_per_feed: int = 60) -> tuple[list[dict], list[dict]]:
    articles = []
    seen = set()
    reports = []
    for url in FEEDS:
        try:
            request = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 galrim/0.1"})
            with urllib.request.urlopen(request, timeout=15) as response:
                root = ET.fromstring(response.read())
        except Exception as error:
            reports.append({"url": url, "count": 0, "error": str(error)})
            continue
        count = 0
        for item in _items(root):
            title = _text(item.findtext("title"))
            summary = _text(item.findtext("description") or item.findtext("{http://www.w3.org/2005/Atom}summary"))
            source_node = item.find("source")
            author = _text(source_node.text if source_node is not None else item.findtext("author"))
            title, source = resolve_source(title, summary, author, url)
            summary = clean_summary(summary, url)
            key = f"{source}|{title.casefold()}"
            if not title or is_brief(title) or key in seen:
                continue
            seen.add(key)
            published = item.findtext("pubDate") or item.findtext("{http://www.w3.org/2005/Atom}updated") or ""
            try:
                published_at = parsedate_to_datetime(published).isoformat()
            except (TypeError, ValueError, IndexError):
                published_at = ""
            articles.append({
                "id": hashlib.sha256(key.encode("utf-8")).hexdigest()[:12],
                "title": title,
                "summary": summary,
                "source": source or "출처 미상",
                "publishedAt": published_at,
                "url": _text(item.findtext("link")),
            })
            count += 1
            if count >= limit_per_feed:
                break
        reports.append({"url": url, "count": count, "error": ""})
    return articles, reports
