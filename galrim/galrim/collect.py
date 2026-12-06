"""여러 매체의 분야 RSS를 모은다. 실패한 피드는 건너뛴다."""

import hashlib
import html
import re
import urllib.request
import xml.etree.ElementTree as ET
from email.utils import parsedate_to_datetime

GENERAL = "종합"
LIMIT = 120
G = "https://news.google.com/rss/headlines/section/topic/{topic}?hl=ko&gl=KR&ceid=KR:ko"
FEEDS = [
    ("https://news.google.com/rss?hl=ko&gl=KR&ceid=KR:ko", GENERAL),
    (G.format(topic="NATION"), GENERAL),
    (G.format(topic="POLITICS"), "정치"),
    (G.format(topic="BUSINESS"), "경제"),
    (G.format(topic="WORLD"), "국제"),
    (G.format(topic="TECHNOLOGY"), "IT과학"),
    (G.format(topic="SCIENCE"), "IT과학"),
    (G.format(topic="SPORTS"), "스포츠"),
    (G.format(topic="ENTERTAINMENT"), "문화"),
    (G.format(topic="HEALTH"), "사회"),
    ("https://www.yna.co.kr/rss/news.xml", GENERAL),
    ("https://www.yna.co.kr/rss/politics.xml", "정치"),
    ("https://www.yna.co.kr/rss/economy.xml", "경제"),
    ("https://www.yna.co.kr/rss/industry.xml", "경제"),
    ("https://www.yna.co.kr/rss/society.xml", "사회"),
    ("https://www.yna.co.kr/rss/health.xml", "사회"),
    ("https://www.yna.co.kr/rss/international.xml", "국제"),
    ("https://www.yna.co.kr/rss/culture.xml", "문화"),
    ("https://www.yna.co.kr/rss/sports.xml", "스포츠"),
    ("https://www.khan.co.kr/rss/rssdata/total_news.xml", GENERAL),
    ("https://www.khan.co.kr/rss/rssdata/politic_news.xml", "정치"),
    ("https://www.khan.co.kr/rss/rssdata/economy_news.xml", "경제"),
    ("https://www.khan.co.kr/rss/rssdata/society_news.xml", "사회"),
    ("https://www.khan.co.kr/rss/rssdata/kh_world.xml", "국제"),
    ("https://www.khan.co.kr/rss/rssdata/science_news.xml", "IT과학"),
    ("https://www.khan.co.kr/rss/rssdata/culture_news.xml", "문화"),
    ("https://www.khan.co.kr/rss/rssdata/kh_sports.xml", "스포츠"),
    ("https://www.hani.co.kr/rss/", GENERAL),
    ("https://www.hani.co.kr/rss/politics/", "정치"),
    ("https://www.hani.co.kr/rss/economy/", "경제"),
    ("https://www.hani.co.kr/rss/society/", "사회"),
    ("https://www.hani.co.kr/rss/international/", "국제"),
    ("https://www.hani.co.kr/rss/science/", "IT과학"),
    ("https://www.hani.co.kr/rss/culture/", "문화"),
    ("https://www.hani.co.kr/rss/sports/", "스포츠"),
    ("https://rss.donga.com/total.xml", GENERAL),
    ("https://rss.donga.com/politics.xml", "정치"),
    ("https://rss.donga.com/economy.xml", "경제"),
    ("https://rss.donga.com/national.xml", "사회"),
    ("https://rss.donga.com/health.xml", "사회"),
    ("https://rss.donga.com/international.xml", "국제"),
    ("https://rss.donga.com/science.xml", "IT과학"),
    ("https://rss.donga.com/culture.xml", "문화"),
    ("https://rss.donga.com/sports.xml", "스포츠"),
    ("https://www.chosun.com/arc/outboundfeeds/rss/?outputType=xml", GENERAL),
    ("https://www.chosun.com/arc/outboundfeeds/rss/category/politics/?outputType=xml", "정치"),
    ("https://www.chosun.com/arc/outboundfeeds/rss/category/economy/?outputType=xml", "경제"),
    ("https://www.chosun.com/arc/outboundfeeds/rss/category/national/?outputType=xml", "사회"),
    ("https://www.chosun.com/arc/outboundfeeds/rss/category/international/?outputType=xml", "국제"),
    ("https://www.chosun.com/arc/outboundfeeds/rss/category/culture-life/?outputType=xml", "문화"),
    ("https://www.chosun.com/arc/outboundfeeds/rss/category/sports/?outputType=xml", "스포츠"),
    ("https://news.sbs.co.kr/news/SectionRssFeed.do?sectionId=01&plink=RSSREADER", "정치"),
    ("https://news.sbs.co.kr/news/SectionRssFeed.do?sectionId=02&plink=RSSREADER", "경제"),
    ("https://news.sbs.co.kr/news/SectionRssFeed.do?sectionId=03&plink=RSSREADER", "사회"),
    ("https://news.sbs.co.kr/news/SectionRssFeed.do?sectionId=07&plink=RSSREADER", "국제"),
    ("https://news.sbs.co.kr/news/SectionRssFeed.do?sectionId=08&plink=RSSREADER", "문화"),
    ("https://news.sbs.co.kr/news/SectionRssFeed.do?sectionId=09&plink=RSSREADER", "스포츠"),
    ("https://news-ex.jtbc.co.kr/v1/get/rss/newsflesh", GENERAL),
    ("https://news-ex.jtbc.co.kr/v1/get/rss/section/10", "정치"),
    ("https://news-ex.jtbc.co.kr/v1/get/rss/section/20", "경제"),
    ("https://news-ex.jtbc.co.kr/v1/get/rss/section/30", "사회"),
    ("https://news-ex.jtbc.co.kr/v1/get/rss/section/40", "국제"),
    ("https://news-ex.jtbc.co.kr/v1/get/rss/section/50", "문화"),
    ("https://news-ex.jtbc.co.kr/v1/get/rss/section/sports", "스포츠"),
    ("https://newsis.com/RSS/sokbo.xml", GENERAL),
    ("https://newsis.com/RSS/politics.xml", "정치"),
    ("https://newsis.com/RSS/economy.xml", "경제"),
    ("https://newsis.com/RSS/society.xml", "사회"),
    ("https://newsis.com/RSS/international.xml", "국제"),
    ("https://newsis.com/RSS/culture.xml", "문화"),
    ("https://newsis.com/RSS/sports.xml", "스포츠"),
    ("https://www.mk.co.kr/rss/30000001/", GENERAL),
    ("https://www.mk.co.kr/rss/30200030/", "정치"),
    ("https://www.mk.co.kr/rss/30100041/", "경제"),
    ("https://www.mk.co.kr/rss/30300018/", "국제"),
    ("https://www.hankyung.com/feed/all-news", GENERAL),
    ("https://www.hankyung.com/feed/politics", "정치"),
    ("https://www.hankyung.com/feed/economy", "경제"),
    ("https://www.hankyung.com/feed/society", "사회"),
    ("https://www.hankyung.com/feed/international", "국제"),
    ("https://www.hankyung.com/feed/it", "IT과학"),
    ("https://www.hankyung.com/feed/life", "문화"),
    ("https://www.hankyung.com/feed/sports", "스포츠"),
    ("https://www.segye.com/Articles/RSSList/segye_recent.xml", GENERAL),
    ("https://www.segye.com/Articles/RSSList/segye_politics.xml", "정치"),
    ("https://www.segye.com/Articles/RSSList/segye_economy.xml", "경제"),
    ("https://www.segye.com/Articles/RSSList/segye_society.xml", "사회"),
    ("https://www.segye.com/Articles/RSSList/segye_international.xml", "국제"),
    ("https://www.segye.com/Articles/RSSList/segye_culture.xml", "문화"),
    ("https://www.segye.com/Articles/RSSList/segye_sports.xml", "스포츠"),
    ("https://rss.ohmynews.com/rss/ohmynews.xml", GENERAL),
    ("https://rss.ohmynews.com/rss/politics.xml", "정치"),
    ("https://rss.ohmynews.com/rss/economy.xml", "경제"),
    ("https://rss.ohmynews.com/rss/society.xml", "사회"),
    ("https://rss.ohmynews.com/rss/international.xml", "국제"),
    ("https://rss.ohmynews.com/rss/culture.xml", "문화"),
    ("https://rss.ohmynews.com/rss/sports.xml", "스포츠"),
    ("https://rss.mt.co.kr/mt_news.xml", GENERAL),
    ("https://www.sedaily.com/rss/newsall", GENERAL),
    ("https://www.sedaily.com/rss/politics", "정치"),
    ("https://www.sedaily.com/rss/economy", "경제"),
    ("https://www.sedaily.com/rss/society", "사회"),
    ("https://www.sedaily.com/rss/international", "국제"),
    ("https://www.sedaily.com/rss/it", "IT과학"),
    ("https://www.sedaily.com/rss/culture", "문화"),
    ("https://www.sedaily.com/rss/sports", "스포츠"),
    ("https://www.asiae.co.kr/rss/all.htm", GENERAL),
    ("https://www.asiae.co.kr/rss/politics.htm", "정치"),
    ("https://www.asiae.co.kr/rss/economy.htm", "경제"),
    ("https://www.asiae.co.kr/rss/society.htm", "사회"),
    ("https://www.asiae.co.kr/rss/world.htm", "국제"),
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


def prefer_category(current: str, incoming: str) -> str:
    """종합으로 먼저 받은 기사가 분야 피드에도 있으면 분야를 남긴다."""
    if current == GENERAL and incoming and incoming != GENERAL:
        return incoming
    return current or incoming or GENERAL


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


def fetch_feeds(limit_per_feed: int = LIMIT) -> tuple[list[dict], list[dict]]:
    articles = []
    seen: dict[str, int] = {}
    reports = []
    for url, category in FEEDS:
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
            if not title or is_brief(title):
                continue
            if key in seen:
                pos = seen[key]
                articles[pos]["category"] = prefer_category(articles[pos]["category"], category)
                continue
            seen[key] = len(articles)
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
                "category": category,
            })
            count += 1
            if count >= limit_per_feed:
                break
        reports.append({"url": url, "count": count, "error": ""})
    return articles, reports
