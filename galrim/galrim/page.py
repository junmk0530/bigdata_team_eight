"""갈림길 에디토리얼 웹 화면. 이슈 데스크, 이슈 비교, 분석 리포트, 사람 검수를 그린다."""

import html
import re
import urllib.parse
from datetime import datetime, timedelta, timezone

from . import health, llm, mode
from .analytics import TYPE_LABELS, summarize
from .compose import compared_issue_ids, comparison_for
from .evaluate import PAIR_LABELS, SPLIT_LABELS
from .rank import FIELD_ORDER

KST = timezone(timedelta(hours=9))

STYLE = """
:root {
  --paper: #f6f4ef;
  --surface: #fcfbf8;
  --ink: #161614;
  --muted: #5b574f;
  --faint: #847e73;
  --rule: #d6d0c4;
  --rule-strong: #161614;
  --accent: #b3261e;
  --accent-soft: #f7e9e7;
  --blue: #1d4d6b;
  --blue-soft: #e8f0f4;
  --ochre: #855600;
  --ochre-soft: #f5efe0;
  --mark: #f6e1ad;
  --serif: "Noto Serif KR", "Batang", Georgia, serif;
  --sans: "Pretendard", "Apple SD Gothic Neo", "Malgun Gothic", sans-serif;
}
* { box-sizing: border-box; }
html { background: var(--paper); color: var(--ink); }
body {
  margin: 0;
  background: var(--paper);
  color: var(--ink);
  font-family: var(--sans);
  font-size: 15px;
  line-height: 1.6;
  font-variant-numeric: tabular-nums;
}
a { color: var(--ink); text-decoration: none; }
a:hover { color: var(--accent); }
a:focus-visible, button:focus-visible { outline: 2px solid var(--accent); outline-offset: 2px; }
.skip { position: absolute; left: 12px; top: -48px; background: var(--ink); color: var(--paper); padding: 8px 12px; }
.skip:focus { top: 12px; }
.wrap { width: min(1240px, calc(100% - 40px)); margin: 0 auto; }

/* Masthead */
header.masthead {
  border-top: 3px solid var(--rule-strong);
  border-bottom: 1px solid var(--rule-strong);
  background: var(--paper);
}
.masthead-inner {
  display: grid;
  grid-template-columns: 1fr auto 1fr;
  align-items: center;
  gap: 16px;
  padding: 18px 0 14px;
}
.brand { display: inline-flex; flex-direction: column; gap: 2px; }
.brand b {
  font-family: var(--serif);
  font-size: 26px;
  font-weight: 700;
  letter-spacing: -0.03em;
  line-height: 1.1;
}
.brand span { font-size: 12px; color: var(--muted); letter-spacing: 0.01em; }
.nav-main { display: flex; gap: 24px; justify-content: center; }
.nav-main a {
  font-size: 14px;
  font-weight: 600;
  padding: 6px 2px;
  border-bottom: 2px solid transparent;
  color: var(--muted);
}
.nav-main a:hover { color: var(--ink); }
.nav-main a[aria-current="page"] { color: var(--ink); border-bottom-color: var(--accent); }
.masthead-meta {
  display: flex;
  justify-content: flex-end;
  align-items: center;
  gap: 12px;
  font-size: 12px;
  color: var(--muted);
}
.refresh { display: inline-flex; align-items: center; gap: 10px; margin: 0; }
button, .btn {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  border: 1px solid var(--ink);
  background: var(--ink);
  color: var(--paper);
  padding: 8px 14px;
  font: inherit;
  font-size: 13px;
  font-weight: 600;
  cursor: pointer;
  border-radius: 2px;
  transition: background-color 0.12s ease, color 0.12s ease;
}
button:hover, .btn:hover { background: var(--accent); border-color: var(--accent); color: #fff; }
button.ghost, .btn.ghost {
  background: transparent;
  color: var(--ink);
  border-color: var(--rule-strong);
  padding: 6px 12px;
  font-size: 12px;
}
button.ghost:hover, .btn.ghost:hover { background: var(--ink); color: var(--paper); border-color: var(--ink); }

/* Section sub-nav */
nav.fields {
  border-bottom: 1px solid var(--rule);
  background: var(--surface);
}
.fields-inner {
  display: flex;
  flex-wrap: wrap;
  gap: 4px 18px;
  padding: 9px 0;
  font-size: 13px;
}
.fields-inner a {
  color: var(--muted);
  padding: 2px 0;
  border-bottom: 2px solid transparent;
}
.fields-inner a:hover { color: var(--ink); }
.fields-inner a[aria-current="page"] { color: var(--accent); font-weight: 700; border-bottom-color: var(--accent); }
.fields-inner .cnt { color: var(--faint); font-size: 11px; margin-left: 3px; }

/* Main layout */
.page-body { padding: 28px 0 64px; }
.desk-grid {
  display: grid;
  grid-template-columns: minmax(0, 1fr) 340px;
  gap: 36px;
  align-items: start;
}
.desk-main { min-width: 0; }

/* Headings & text */
.kicker {
  font-size: 12px;
  font-weight: 700;
  letter-spacing: 0.04em;
  color: var(--accent);
  text-transform: uppercase;
  margin: 0 0 6px;
}
h1 {
  font-family: var(--serif);
  font-size: 30px;
  line-height: 1.28;
  letter-spacing: -0.025em;
  margin: 0 0 10px;
  font-weight: 700;
}
h2 {
  font-family: var(--serif);
  font-size: 19px;
  line-height: 1.35;
  margin: 34px 0 12px;
  padding-top: 14px;
  border-top: 2px solid var(--rule-strong);
  font-weight: 700;
}
h2.subhead { margin-top: 0; }
h3 { font-size: 16px; line-height: 1.4; margin: 0 0 6px; }
.deck { color: var(--muted); font-size: 15px; margin: 0 0 18px; max-width: 72ch; }
.meta { color: var(--muted); font-size: 13px; }
.small-note { color: var(--faint); font-size: 12px; margin: 8px 0 0; }
mark { background: var(--mark); color: var(--ink); padding: 0 2px; }

/* Type labels (editorial square tag, not pill cloud) */
.tag {
  display: inline-block;
  font-size: 11px;
  font-weight: 700;
  padding: 2px 7px;
  border: 1px solid var(--rule);
  color: var(--muted);
  background: var(--surface);
  vertical-align: middle;
}
.tag.number { color: var(--accent); border-color: var(--accent); background: var(--accent-soft); }
.tag.conclusion { color: var(--blue); border-color: var(--blue); background: var(--blue-soft); }
.tag.framing { color: var(--ochre); border-color: var(--ochre); background: var(--ochre-soft); }
.kw-list { display: flex; flex-wrap: wrap; gap: 6px; list-style: none; padding: 0; margin: 10px 0 0; }
.kw-list li { font-size: 12px; color: var(--muted); padding: 1px 6px; border: 1px solid var(--rule); background: var(--surface); }

/* Lead story on home */
.lead-story {
  padding: 22px 24px;
  background: var(--surface);
  border-top: 2px solid var(--rule-strong);
  border-bottom: 1px solid var(--rule);
  margin-bottom: 28px;
}
.lead-story h1 { font-size: 26px; margin: 6px 0 8px; }
.lead-story .lead-link { display: inline-block; }
.lead-story .lead-link:hover h1 { color: var(--accent); }
.lead-summary { font-size: 15px; color: var(--ink); margin: 10px 0 16px; max-width: 76ch; }

/* Side-by-side quote comparison */
.quote-grid {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(240px, 1fr));
  gap: 0;
  border-top: 1px solid var(--rule);
  border-left: 1px solid var(--rule);
}
.quote-cell {
  padding: 12px 14px;
  background: var(--paper);
  border-right: 1px solid var(--rule);
  border-bottom: 1px solid var(--rule);
}
.quote-cell header {
  display: flex;
  justify-content: space-between;
  align-items: baseline;
  gap: 8px;
  margin-bottom: 6px;
}
.quote-cell b { font-size: 13px; }
.quote-cell .raw { font-size: 12px; font-weight: 700; color: var(--accent); }
.quote-cell p { margin: 0; font-size: 13.5px; line-height: 1.55; color: var(--ink); }

/* Editorial feed list */
.story-list { list-style: none; padding: 0; margin: 0; }
.story-item {
  padding: 18px 0;
  border-bottom: 1px solid var(--rule);
}
.story-item:first-child { padding-top: 6px; }
.story-head { display: flex; flex-wrap: wrap; align-items: baseline; gap: 8px; margin-bottom: 6px; }
.story-title {
  display: block;
  font-family: var(--serif);
  font-size: 19px;
  font-weight: 700;
  line-height: 1.35;
  margin: 2px 0 6px;
}
.story-summary { margin: 0 0 10px; font-size: 14px; color: var(--muted); }
.empty-box {
  padding: 20px;
  border: 1px dashed var(--rule);
  background: var(--surface);
  color: var(--muted);
  font-size: 14px;
}

/* Sidebar ranking */
aside.rank {
  border-top: 2px solid var(--rule-strong);
  padding-top: 12px;
}
aside.rank h2 {
  border-top: 0;
  padding-top: 0;
  margin: 0 0 8px;
  font-size: 17px;
}
aside.rank h3 {
  font-family: var(--sans);
  font-size: 12px;
  font-weight: 700;
  color: var(--accent);
  letter-spacing: 0.04em;
  margin: 18px 0 4px;
  padding-bottom: 4px;
  border-bottom: 1px solid var(--rule);
}
aside.rank ol { list-style: none; margin: 0; padding: 0; }
aside.rank li { border-bottom: 1px solid var(--rule); }
aside.rank a {
  display: grid;
  grid-template-columns: 24px minmax(0, 1fr);
  gap: 8px;
  padding: 9px 2px;
}
aside.rank a:hover .title { color: var(--accent); }
aside.rank a[aria-current="page"] { background: var(--accent-soft); padding-left: 6px; padding-right: 6px; }
.no { font-family: var(--serif); font-weight: 700; font-size: 15px; color: var(--muted); }
.title {
  display: -webkit-box;
  -webkit-line-clamp: 2;
  -webkit-box-orient: vertical;
  overflow: hidden;
  font-size: 13.5px;
  line-height: 1.42;
  font-weight: 500;
}
.sub { display: block; color: var(--faint); font-size: 11.5px; margin-top: 2px; }
.flag { color: var(--accent); font-weight: 700; }

/* Issue detail */
.back { display: inline-block; font-size: 13px; color: var(--muted); margin-bottom: 10px; }
.action-bar {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  padding: 14px 16px;
  background: var(--surface);
  border: 1px solid var(--rule);
  margin: 16px 0 18px;
}
.action-bar form { margin: 0; }
.split-block {
  padding: 18px 20px;
  background: var(--surface);
  border: 1px solid var(--rule);
  border-top: 2px solid var(--accent);
  margin-bottom: 16px;
}
.split-block.conclusion { border-top-color: var(--blue); }
.split-block.framing { border-top-color: var(--ochre); }
.split-block h3 { font-family: var(--serif); font-size: 17px; margin: 6px 0 8px; }
.split-block .explain { margin: 0 0 14px; font-size: 14.5px; }

/* Data tables */
table.ledger {
  width: 100%;
  border-collapse: collapse;
  background: var(--surface);
  border-top: 1px solid var(--rule-strong);
  border-bottom: 1px solid var(--rule-strong);
  font-size: 13.5px;
}
table.ledger th, table.ledger td {
  padding: 9px 10px;
  border-bottom: 1px solid var(--rule);
  text-align: left;
  vertical-align: top;
}
table.ledger th {
  font-size: 12px;
  font-weight: 700;
  color: var(--muted);
  background: var(--paper);
}
table.ledger td.num, table.ledger th.num { text-align: right; }
table.ledger tr.highlight td { background: var(--accent-soft); font-weight: 600; }

/* Outlet columns on issue detail */
.outlets {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(280px, 1fr));
  gap: 18px;
}
.outlet {
  padding: 14px 16px;
  background: var(--surface);
  border: 1px solid var(--rule);
  border-top: 2px solid var(--rule);
}
.outlet.diff { border-top-color: var(--accent); }
.outlet header {
  display: flex;
  justify-content: space-between;
  align-items: baseline;
  border-bottom: 1px solid var(--rule);
  padding-bottom: 6px;
  margin-bottom: 8px;
}
.outlet h3 { font-size: 15px; margin: 0; }
.outlet ul { list-style: none; margin: 0; padding: 0; }
.outlet li { padding: 8px 0; border-bottom: 1px solid var(--rule); }
.outlet li:last-child { border-bottom: 0; padding-bottom: 0; }
.outlet .lead { margin: 5px 0 0; color: var(--muted); font-size: 13px; line-height: 1.5; }
.outlet .quote-excerpt {
  margin: 6px 0 0;
  padding-left: 8px;
  border-left: 2px solid var(--accent);
  font-size: 13px;
  color: var(--ink);
}

/* Timeline ledger */
.timeline { list-style: none; margin: 0; padding: 0; border-top: 1px solid var(--rule); }
.timeline li {
  display: grid;
  grid-template-columns: 150px 96px minmax(0, 1fr);
  gap: 12px;
  padding: 9px 6px;
  border-bottom: 1px solid var(--rule);
  font-size: 13.5px;
  align-items: baseline;
}
.timeline li.diff { background: var(--accent-soft); }
.timeline time { color: var(--muted); font-size: 12.5px; }
.timeline .src { font-weight: 600; font-size: 13px; }
.badge {
  display: inline-block;
  margin-left: 6px;
  padding: 1px 5px;
  font-size: 11px;
  font-weight: 700;
  color: var(--accent);
  border: 1px solid var(--accent);
  background: var(--surface);
}

/* Analytics report */
.kpi-strip {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 20px;
  margin: 20px 0 28px;
}
.kpi {
  padding: 14px 0 12px;
  border-top: 2px solid var(--rule-strong);
  border-bottom: 1px solid var(--rule);
}
.kpi .val {
  font-family: var(--serif);
  font-size: 28px;
  font-weight: 700;
  line-height: 1.15;
  margin-bottom: 4px;
}
.kpi .val.accent { color: var(--accent); }
.kpi .lbl { font-size: 12.5px; color: var(--muted); font-weight: 600; }
.kpi .sub { font-size: 12px; color: var(--faint); margin-top: 4px; }
.two-col {
  display: grid;
  grid-template-columns: minmax(0, 1.15fr) minmax(0, 0.85fr);
  gap: 28px;
  align-items: start;
}
.chart-box {
  background: var(--surface);
  border: 1px solid var(--rule);
  padding: 16px 18px;
}
.chart-box h3 { font-size: 14px; font-weight: 700; margin: 0 0 10px; color: var(--ink); }
.chart-box svg { display: block; width: 100%; height: auto; }

/* Review */
.who-form { display: flex; gap: 8px; align-items: center; margin: 12px 0 20px; font-size: 13.5px; }
.who-form input, .verdict-form input[type=text] {
  font: inherit;
  padding: 6px 8px;
  border: 1px solid var(--rule-strong);
  background: var(--surface);
}
.verdict-form { margin-top: 12px; padding-top: 12px; border-top: 1px solid var(--rule); }
.verdicts { display: flex; flex-wrap: wrap; gap: 6px 18px; margin-bottom: 10px; font-size: 13.5px; }
.verdicts label { display: inline-flex; gap: 5px; align-items: center; cursor: pointer; }
.verdict-form .row { display: flex; gap: 8px; align-items: center; }
.verdict-form .row input[type=text] { flex: 1; }
.done-mark { font-size: 12px; font-weight: 700; color: var(--blue); }
.pair-grid { display: grid; grid-template-columns: 1fr 1fr; gap: 14px; }
.pair-grid article { border: 1px solid var(--rule); background: var(--paper); padding: 10px 12px; }
.pair-grid h4 { margin: 4px 0 6px; font-size: 14.5px; }

@media (max-width: 960px) {
  .pair-grid { grid-template-columns: 1fr; }
  .masthead-inner { grid-template-columns: 1fr; gap: 10px; }
  .nav-main { justify-content: flex-start; }
  .masthead-meta { justify-content: flex-start; }
  .desk-grid, .two-col { grid-template-columns: 1fr; }
  .kpi-strip { grid-template-columns: repeat(2, minmax(0, 1fr)); }
  .timeline li { grid-template-columns: 1fr; gap: 2px; }
}
"""


def _esc(text: str | None) -> str:
    return html.escape(text or "")


def _when(value: str | None) -> str:
    if not value:
        return "시각 미상"
    try:
        stamp = datetime.fromisoformat(value)
    except ValueError:
        return "시각 미상"
    if stamp.tzinfo is None:
        stamp = stamp.replace(tzinfo=timezone.utc)
    stamp = stamp.astimezone(KST)
    return f"{stamp.month}월 {stamp.day}일 {stamp:%H:%M}"


def marked(text: str, needles: list[str]) -> str:
    needles = sorted({needle for needle in needles if needle}, key=len, reverse=True)
    if not needles or not text:
        return _esc(text)
    pattern = re.compile("|".join(re.escape(needle) for needle in needles))
    parts = []
    last = 0
    for found in pattern.finditer(text):
        parts.append(_esc(text[last:found.start()]))
        parts.append(f"<mark>{_esc(found.group(0))}</mark>")
        last = found.end()
    parts.append(_esc(text[last:]))
    return "".join(parts)


def _split_type_tag(div: dict) -> str:
    stype = div.get("type") or "conclusion"
    label = TYPE_LABELS.get(stype, "보도 차이")
    cls = stype if stype in TYPE_LABELS else "conclusion"
    return f"<span class='tag {cls}'>{_esc(label)}</span>"


def _health_banner() -> str:
    state = health.status()
    if state["ok"] is not False:
        return ""
    retry = "" if mode.public() else (
        "<form method='post' action='/health' style='display:inline'>"
        "<button type='submit' class='ghost'>다시 확인</button></form>"
    )
    return f"<div class='empty-box'><b>AI 모델 연결 불가</b> · {_esc(state['message'])} {retry}</div>"


def _basis_line(div: dict) -> str:
    basis = div.get("basis") or ""
    return f"<p class='meta'>비교 기준(모델 설명): {_esc(basis)}</p>" if basis else ""


def _sides_grid(div: dict) -> str:
    cells = []
    for side in div.get("sides") or []:
        raw = side.get("raw") or ""
        raw_html = f"<span class='raw'>{_esc(raw)}</span>" if raw else ""
        sentence = marked(side.get("sentence") or "", [raw])
        cells.append(
            f"<div class='quote-cell'>"
            f"<header><b>{_esc(side.get('source'))}</b>{raw_html}</header>"
            f"<p>“{sentence}”</p></div>"
        )
    return f"<div class='quote-grid'>{''.join(cells)}</div>" if cells else ""


def _needles(issue: dict, splits: list[dict]) -> dict[str, list[str]]:
    first_by_source = {}
    for article in issue["articles"]:
        first_by_source.setdefault(article.get("source") or "", article["id"])
    found: dict[str, list[str]] = {}
    for div in splits:
        for side in div.get("sides") or []:
            article_id = side.get("articleId") or first_by_source.get(side.get("source") or "")
            if article_id:
                found.setdefault(article_id, []).append(side.get("raw") or "")
    return found


def _quoted(issue: dict, splits: list[dict]) -> dict[str, list[tuple[str, str]]]:
    first_by_source = {}
    for article in issue["articles"]:
        first_by_source.setdefault(article.get("source") or "", article["id"])
    found: dict[str, list[tuple[str, str]]] = {}
    for div in splits:
        for side in div.get("sides") or []:
            article_id = side.get("articleId") or first_by_source.get(side.get("source") or "")
            if article_id and side.get("sentence"):
                found.setdefault(article_id, []).append((side["sentence"], side.get("raw") or ""))
    return found


def _url(article: dict) -> str:
    return article.get("finalUrl") or article.get("url") or ""


def _stamp(article: dict) -> str:
    return _when(article.get("publishedAt") or article.get("firstSeen"))


def _lead_excerpt(article: dict) -> str:
    text = (article.get("summary") or article.get("body") or "").strip()
    if len(text) > 150:
        text = text[:150].rstrip() + "…"
    return text


def _field_nav(result: dict | None, active_field: str = "") -> str:
    counts = (result or {}).get("categoryCounts") or {}
    total = (result or {}).get("windowCount") or 0
    all_here = " aria-current='page'" if not active_field else ""
    links = [
        f"<a href='/'{all_here}>전체"
        f"<span class='cnt'>{total:,}</span></a>"
    ]
    for name in FIELD_ORDER:
        cnt = counts.get(name) or 0
        if cnt:
            href = "/?field=" + urllib.parse.quote(name)
            here = " aria-current='page'" if active_field == name else ""
            links.append(f"<a href='{href}'{here}>{_esc(name)}<span class='cnt'>{cnt:,}</span></a>")
    return f"<nav class='fields' aria-label='분야 탐색'><div class='wrap fields-inner'>{''.join(links)}</div></nav>"


def _shell(
    title: str,
    body: str,
    result: dict | None,
    nav: str = "home",
    active_field: str = "",
    show_fields: bool = True,
) -> str:
    status = ""
    if result:
        status = f"<span>{_esc(_when(result.get('fetchedAt')))} · 7일 {result.get('windowCount', 0):,}건</span>"
    fields_html = _field_nav(result, active_field) if show_fields else ""
    home_here = " aria-current='page'" if nav == "home" else ""
    ana_here = " aria-current='page'" if nav == "analytics" else ""
    rev_here = " aria-current='page'" if nav == "review" else ""
    public = mode.public()
    review_link = "" if public else f"<a href='/review'{rev_here}>사람 검수</a>"
    return (
        "<!doctype html><html lang='ko'><head><meta charset='utf-8'>"
        "<meta name='viewport' content='width=device-width, initial-scale=1'>"
        f"<title>{_esc(title)}</title>"
        "<link rel='preconnect' href='https://fonts.googleapis.com'>"
        "<link rel='stylesheet' href='https://fonts.googleapis.com/css2?family=Noto+Serif+KR:wght@600;700&display=swap'>"
        f"<style>{STYLE}</style></head><body>"
        "<a class='skip' href='#main'>본문으로 건너뛰기</a>"
        "<header class='masthead'><div class='wrap masthead-inner'>"
        "<a class='brand' href='/'><b>갈림길</b><span>같은 사건, 언론사마다 다른 보도 기록</span></a>"
        "<nav class='nav-main' aria-label='주요 메뉴'>"
        f"<a href='/'{home_here}>이슈 데스크</a>"
        f"<a href='/analytics'{ana_here}>분석 리포트</a>"
        f"{review_link}"
        "</nav>"
        "<div class='masthead-meta'>"
        + (
            f"<div class='refresh'>{status}</div>" if public
            else f"<form class='refresh' method='post' action='/refresh'>{status}<button type='submit' class='ghost'>기사 갱신</button></form>"
        )
        + "</div></div></header>"
        f"{fields_html}"
        f"<div class='wrap page-body'><main id='main'>{body}</main></div>"
        "</body></html>"
    )


def _rank_rows(issues: dict, ids: list, compared: set, current: str) -> str:
    rows = []
    for number, issue_id in enumerate(ids, 1):
        issue = issues.get(issue_id)
        if not issue:
            continue
        flag = " · <span class='flag'>갈림 확인</span>" if issue_id in compared else ""
        here = " aria-current='page'" if issue_id == current else ""
        rows.append(
            f"<li><a href='/issue/{_esc(issue_id)}'{here}><span class='no'>{number}</span>"
            f"<span><span class='title'>{_esc(issue['headline'])}</span>"
            f"<span class='sub'>언론사 {len(issue['outlets'])}곳 · 기사 {issue['articleCount']}건 · {issue['score']}점{flag}</span></span></a></li>"
        )
    return f"<ol>{''.join(rows)}</ol>" if rows else ""


def _rank_panel(result: dict | None, current: str = "", active_field: str = "") -> str:
    if not result:
        body = "<p class='meta'>기사를 수집하면 최근 7일 보도량으로 분야별 순위를 계산합니다.</p>"
    else:
        issues = {issue["id"]: issue for issue in result["issues"]}
        compared = compared_issue_ids(result["issues"])
        grouped = result.get("rankings") or {}
        if active_field and active_field in grouped:
            field_issues = [i for i in result["issues"] if (i.get("category") or "종합") == active_field]
            field_issues.sort(key=lambda i: (i["score"], len(i["outlets"]), i["lastAt"]), reverse=True)
            rows = _rank_rows(issues, [i["id"] for i in field_issues[:12]], compared, current)
            body = f"<h3>{_esc(active_field)}</h3>{rows}" if rows else "<p class='meta'>이 분야 이슈가 없습니다.</p>"
        elif grouped:
            blocks = []
            for name in FIELD_ORDER:
                rows = _rank_rows(issues, grouped.get(name) or [], compared, current)
                if rows:
                    blocks.append(f"<h3>{_esc(name)}</h3>{rows}")
            body = "".join(blocks) if blocks else "<p class='meta'>두 곳 이상이 다룬 이슈가 아직 없습니다.</p>"
        else:
            body = _rank_rows(issues, result.get("ranking") or [], compared, current) or "<p class='meta'>이슈가 없습니다.</p>"
        weights = result.get("weights") or {"outlet": 3, "article": 1}
        body += (
            f"<p class='small-note'>점수 = 언론사 수 × {weights['outlet']} + 기사 수 × {weights['article']}. "
            "최근 7일, 두 곳 이상 보도한 하이브리드 군집 기준.</p>"
        )
    return (
        "<aside class='rank' aria-labelledby='rank-title'>"
        "<h2 id='rank-title'>이번 주 보도량 순위</h2>"
        f"{body}</aside>"
    )


def render_home(result: dict | None, field: str = "") -> str:
    active_field = field if field in FIELD_ORDER else ""
    if result is None:
        body = (
            "<p class='kicker'>GALRIM DESK</p>"
            "<h1>아직 수집된 기사가 없습니다</h1>"
            "<p class='deck'>상단의 기사 갱신을 누르면 15개 언론사와 구글 뉴스 분야별 RSS를 받아 7일 창으로 군집화합니다.</p>"
        )
        return _shell("갈림길", body, None, nav="home", active_field=active_field)

    issues = result["issues"]
    filtered = [i for i in issues if (i.get("category") or "종합") == active_field] if active_field else issues
    compared = compared_issue_ids(filtered)
    found = [i for i in filtered if i["id"] in compared]
    found.sort(key=lambda i: (i["score"], i["lastAt"]), reverse=True)

    # Lead story + remaining split list
    lead_html = ""
    rest_found = found
    if found:
        lead = found[0]
        saved = comparison_for(lead) or {}
        first_split = (saved.get("splits") or [None])[0]
        tags = " ".join(_split_type_tag(div) for div in (saved.get("splits") or [])[:3])
        lead_summary = f"<p class='lead-summary'>{_esc(first_split['text'])}</p>" if first_split and first_split.get("text") else ""
        lead_html = (
            "<section class='lead-story'>"
            f"<div class='story-head'><span class='kicker'>{_esc(lead.get('category') or '종합')} · 대표 갈림 이슈</span>{tags}</div>"
            f"<a class='lead-link' href='/issue/{_esc(lead['id'])}'><h1>{_esc(lead['headline'])}</h1></a>"
            f"<p class='meta'>언론사 {len(lead['outlets'])}곳 · 기사 {lead['articleCount']}건 · {_esc(_when(lead['lastAt']))} 최신</p>"
            f"{lead_summary}"
            f"{_sides_grid(first_split) if first_split else ''}"
            "</section>"
        )
        rest_found = found[1:]

    items_html = []
    for issue in rest_found:
        saved = comparison_for(issue) or {}
        splits = saved.get("splits") or []
        first = splits[0] if splits else None
        tags = " ".join(_split_type_tag(div) for div in splits[:3])
        story_summary = f"<p class='story-summary'>{_esc(first['text'])}</p>" if first and first.get("text") else ""
        items_html.append(
            "<li class='story-item'>"
            f"<div class='story-head'><span class='meta'>{_esc(issue.get('category') or '종합')}</span>{tags}"
            f"<span class='meta'>언론사 {len(issue['outlets'])}곳 · 기사 {issue['articleCount']}건 · {_esc(_when(issue['lastAt']))}</span></div>"
            f"<a class='story-title' href='/issue/{_esc(issue['id'])}'>{_esc(issue['headline'])}</a>"
            f"{story_summary}"
            f"{_sides_grid(first) if first else ''}"
            "</li>"
        )

    # If few or no splits in this filter, show top unanalyzed issues so users can immediately click and compare
    fallback_html = ""
    if not found:
        top_un = sorted(filtered, key=lambda i: (i["score"], i["lastAt"]), reverse=True)[:8]
        if top_un:
            rows = []
            for issue in top_un:
                kws = " · ".join((issue.get("keywords") or [])[:4])
                rows.append(
                    "<li class='story-item'>"
                    f"<div class='story-head'><span class='meta'>{_esc(issue.get('category') or '종합')}</span>"
                    f"<span class='meta'>언론사 {len(issue['outlets'])}곳 · 기사 {issue['articleCount']}건 · {_esc(_when(issue['lastAt']))}</span></div>"
                    f"<a class='story-title' href='/issue/{_esc(issue['id'])}'>{_esc(issue['headline'])}</a>"
                    f"<p class='meta'>핵심어: {_esc(kws)} — 이슈를 열어 갈린 말 찾기를 실행할 수 있습니다.</p>"
                    "</li>"
                )
            fallback_html = (
                "<p class='deck'>아직 이 분야에서 갈림이 확인된 이슈가 없습니다. 아래 주요 이슈를 열어 AI 비교를 실행하거나 분석 리포트를 확인하세요.</p>"
                f"<ul class='story-list'>{''.join(rows)}</ul>"
            )
        else:
            fallback_html = "<div class='empty-box'>표시할 이슈가 없습니다.</div>"

    section_heading = f"{active_field} 분야 갈림 이슈" if active_field else "언론사마다 다르게 보도한 사건"
    list_section = ""
    if items_html:
        list_section = f"<h2 class='subhead'>분석된 갈림 이슈 ({len(found)}건)</h2><ul class='story-list'>{''.join(items_html)}</ul>"
    elif not lead_html:
        list_section = f"<h2 class='subhead'>{_esc(section_heading)}</h2>{fallback_html}"

    left = (
        f"<p class='kicker'>{_esc(active_field or '전체 분야')} · 어느 쪽이 사실인지는 판정하지 않습니다</p>"
        + (lead_html if lead_html else f"<h1>{_esc(section_heading)}</h1>")
        + list_section
    )
    body = f"<div class='desk-grid'><div class='desk-main'>{left}</div>{_rank_panel(result, active_field=active_field)}</div>"
    return _shell(f"{active_field + ' · ' if active_field else ''}갈림길", body, result, nav="home", active_field=active_field)


def _claims_table(claims: list[dict]) -> str:
    if not claims:
        return ""
    rows = []
    for c in claims:
        figs = ", ".join(c.get("keyFigures") or []) or "—"
        rows.append(
            "<tr>"
            f"<td><b>{_esc(c.get('source'))}</b></td>"
            f"<td>{_esc(c.get('headlineAngle') or '—')}</td>"
            f"<td><span class='tag'>{_esc(c.get('tone') or '사실전달')}</span></td>"
            f"<td>{_esc(figs)}</td>"
            f"<td>{_esc(c.get('quotedActor') or '—')}</td>"
            "</tr>"
        )
    return (
        "<h2>언론사별 구조화 프레임 추출 (1단계)</h2>"
        "<table class='ledger'><thead><tr>"
        "<th>언론사</th><th>강조 각도</th><th>논조</th><th>핵심 수치</th><th>주요 인용 주체</th>"
        f"</tr></thead><tbody>{''.join(rows)}</tbody></table>"
    )


def render_issue(result: dict, issue: dict) -> str:
    saved = comparison_for(issue)
    splits = (saved or {}).get("splits") or []
    claims = (saved or {}).get("claims") or []
    needles = _needles(issue, splits)
    keywords = "".join(f"<li>{_esc(word)}</li>" for word in issue.get("keywords") or [])
    cat = issue.get("category") or "종합"
    coh = issue.get("cohesion")
    coh_txt = f" · 군집 응집도 {coh:.2f}" if isinstance(coh, (int, float)) and coh else ""

    head = (
        f"<a class='back' href='/?field={urllib.parse.quote(cat)}'>← {_esc(cat)} 데스크로 돌아가기</a>"
        f"<p class='kicker'>{_esc(cat)} · 이슈 비교 데스크</p>"
        f"<h1>{_esc(issue['headline'])}</h1>"
        f"<p class='meta'>언론사 {len(issue['outlets'])}곳 · 기사 {issue['articleCount']}건 · "
        f"{_esc(_when(issue['firstAt']))} ~ {_esc(_when(issue['lastAt']))} · 보도량 {issue['score']}점{coh_txt}</p>"
        f"<ul class='kw-list'>{keywords}</ul>"
    )

    label = "다시 찾기" if saved else "갈린 말 찾기"
    ver = (saved or {}).get("verification") or {}
    if saved and not saved.get("error"):
        ms = saved.get("latencyMs") or 0
        sec_txt = f" · {ms / 1000:.1f}초" if ms else ""
        ver_txt = f"인용 원문 일치 {ver.get('passed', len(splits))}/{ver.get('checked', len(splits))}건"
        stale_txt = " · 이전 기사 묶음으로 분석했고, 인용 문장은 지금 기사에서도 확인됩니다" if saved.get("stale") else ""
        model_txt = {"zai": "Z.ai"}.get(saved.get("model") or "", saved.get("model") or "AI")
        meta_bar = (
            f"<span class='meta'>2단계 비교 완료 ({_esc(model_txt)} · {_esc(_when(saved.get('at')))} · "
            f"{ver_txt}{sec_txt}{stale_txt})</span>"
        )
    else:
        meta_bar = (
            f"<span class='meta'>언론사별 최장 본문 최대 8곳을 {_esc(llm.label())}로 구조화 추출·교차 비교하고, "
            "인용 문장이 원문에 있는지 대조합니다.</span>"
        )

    if mode.public():
        # 공개 서비스: 저장된 분석은 덮어쓰지 못하게 버튼을 없애고, 새 분석은 호출 한도 안에서만 연다.
        if saved and splits:
            form = ""
        else:
            note = f"<span class='meta'>호출 한도: 방문자당 {mode.build_limiter().per_visitor}초에 1회, 하루 전체 {mode.build_limiter().daily}회</span>"
            form = (
                f"{note}<form method='post' action='/issue/{_esc(issue['id'])}/compare'>"
                f"<button type='submit'>{_esc(label)}</button></form>"
            )
    else:
        form = (
            f"<form method='post' action='/issue/{_esc(issue['id'])}/compare'>"
            f"<button type='submit'>{_esc(label)}</button></form>"
        )
    action_bar = f"<div class='action-bar'>{meta_bar}{form}</div>"

    blocks = []
    for div in splits:
        stype = div.get("type") or "conclusion"
        cls = stype if stype in TYPE_LABELS else "conclusion"
        blocks.append(
            f"<section class='split-block {cls}'>"
            f"{_split_type_tag(div)}"
            f"<h3>{_esc(div.get('topic') or '보도 차이')}</h3>"
            f"<p class='explain'>{_esc(div.get('text') or '')}</p>"
            f"{_basis_line(div)}"
            f"{_sides_grid(div)}"
            "<p class='small-note'>인용 문장이 해당 언론사 원문에 있는지만 자동 대조했습니다. "
            "같은 기준의 비교인지는 모델 판단이며, 사실 여부는 판정하지 않습니다.</p>"
            "</section>"
        )
    if saved and saved.get("error"):
        blocks.append(f"<div class='empty-box'>{_esc(saved['error'])}</div>")
    elif saved and not splits:
        blocks.append("<div class='empty-box'>모델이 이 이슈에서 같은 기준으로 비교되는 수치·결론·프레이밍 차이를 찾지 못했습니다.</div>")
    elif not saved:
        blocks.append("<div class='empty-box'>아직 비교를 실행하지 않았습니다. 위 버튼으로 AI 2단계 비교를 실행하거나 아래 언론사별 원문을 직접 확인하세요.</div>")

    split_section = "<h2>갈린 부분</h2>" + _health_banner() + action_bar + "".join(blocks) + _claims_table(claims)
    quoted = _quoted(issue, splits)

    by_outlet: dict[str, list[dict]] = {}
    for article in issue["articles"]:
        by_outlet.setdefault(article.get("source") or "출처 미상", []).append(article)
    cards = []
    for name, articles in by_outlet.items():
        differs = any(article["id"] in needles for article in articles)
        rows = []
        for article in articles:
            title = marked(article["title"], needles.get(article["id"], []))
            link = f"<a href='{_esc(_url(article))}' rel='noopener' target='_blank'>{title}</a>" if _url(article) else title
            lead = _lead_excerpt(article)
            lead_html = f"<p class='lead'>{marked(lead, needles.get(article['id'], []))}</p>" if lead else ""
            lead_html += "".join(
                f"<p class='quote-excerpt'>“{marked(sentence, [needle])}”</p>" for sentence, needle in quoted.get(article["id"], [])
            )
            rows.append(f"<li><time class='meta'>{_esc(_stamp(article))}</time><div>{link}</div>{lead_html}</li>")
        cards.append(
            f"<section class='outlet{' diff' if differs else ''}'><header><h3>{_esc(name)}</h3>"
            f"<span class='meta'>{len(articles)}건</span></header><ul>{''.join(rows)}</ul></section>"
        )
    outlets = f"<h2>언론사별 보도</h2><div class='outlets'>{''.join(cards)}</div>"

    steps = []
    for article in issue["articles"]:
        differs = article["id"] in needles
        badge = "<span class='badge'>갈림</span>" if differs else ""
        title = marked(article["title"], needles.get(article["id"], []))
        link = f"<a href='{_esc(_url(article))}' rel='noopener' target='_blank'>{title}</a>" if _url(article) else title
        steps.append(
            f"<li class='{'diff' if differs else ''}'>"
            f"<time>{_esc(_stamp(article))}</time>"
            f"<span class='src'>{_esc(article.get('source'))}</span>"
            f"<div>{link}{badge}</div></li>"
        )
    timeline = f"<h2>시간순 타임라인</h2><ol class='timeline'>{''.join(steps)}</ol>"

    body = f"<div class='desk-grid'><div class='desk-main'>{head + split_section + outlets + timeline}</div>{_rank_panel(result, current=issue['id'], active_field=cat)}</div>"
    return _shell(f"{issue['headline']} · 갈림길", body, result, nav="home", active_field=cat)


def _svg_hbar(rows: list[tuple[str, int, str]], unit: str = "건") -> str:
    if not rows:
        return "<p class='meta'>데이터가 없습니다.</p>"
    max_val = max(val for _, val, _ in rows) or 1
    row_h = 30
    label_w = 88
    bar_max = 320
    width = 480
    height = len(rows) * row_h + 10
    elems = []
    for idx, (label, val, color) in enumerate(rows):
        y = idx * row_h + 6
        bar_w = max(2, int(round((val / max_val) * bar_max))) if val else 0
        elems.append(
            f"<text x='{label_w - 10}' y='{y + 15}' text-anchor='end' font-size='12' fill='#5b574f'>{_esc(label)}</text>"
            f"<rect x='{label_w}' y='{y + 3}' width='{bar_max}' height='16' fill='#efece5' />"
            f"<rect x='{label_w}' y='{y + 3}' width='{bar_w}' height='16' fill='{color}' />"
            f"<text x='{label_w + bar_w + 8}' y='{y + 15}' font-size='12' font-weight='600' fill='#161614'>{val:,}{_esc(unit)}</text>"
        )
    return f"<svg viewBox='0 0 {width} {height}' role='img' aria-label='가로 막대 차트'>{''.join(elems)}</svg>"


def _svg_heatmap(names: list[str], matrix: list[list[int]], max_cell: int) -> str:
    if len(names) < 2 or max_cell == 0:
        return "<p class='meta'>언론사 쌍 갈림 데이터가 쌓이면 공출현 행렬이 표시됩니다.</p>"
    n = len(names)
    cell = 44
    pad_left = 92
    pad_top = 74
    width = pad_left + n * cell + 16
    height = pad_top + n * cell + 16
    elems = []
    for i, name in enumerate(names):
        short = name[:6]
        cx = pad_left + i * cell + cell / 2
        cy = pad_top + i * cell + cell / 2 + 4
        elems.append(
            f"<text x='{cx}' y='{pad_top - 10}' text-anchor='start' font-size='11' fill='#5b574f' "
            f"transform='rotate(-38 {cx} {pad_top - 10})'>{_esc(short)}</text>"
        )
        elems.append(
            f"<text x='{pad_left - 8}' y='{cy}' text-anchor='end' font-size='11.5' fill='#161614'>{_esc(short)}</text>"
        )
    for r in range(n):
        for c in range(n):
            val = matrix[r][c]
            x = pad_left + c * cell
            y = pad_top + r * cell
            if r == c:
                fill = "#efece5"
                txt = ""
            elif val == 0:
                fill = "#fcfbf8"
                txt = ""
            else:
                alpha = 0.18 + 0.72 * (val / max_cell)
                fill = f"rgba(179, 38, 30, {alpha:.2f})"
                txt_color = "#ffffff" if (val / max_cell) >= 0.55 else "#161614"
                txt = f"<text x='{x + cell/2}' y='{y + cell/2 + 4}' text-anchor='middle' font-size='12' font-weight='700' fill='{txt_color}'>{val}</text>"
            elems.append(
                f"<rect x='{x}' y='{y}' width='{cell - 2}' height='{cell - 2}' fill='{fill}' stroke='#d6d0c4' stroke-width='1' />{txt}"
            )
    return f"<svg viewBox='0 0 {width} {height}' role='img' aria-label='언론사 쌍 갈림 행렬'>{''.join(elems)}</svg>"


def render_analytics(result: dict | None) -> str:
    data = summarize(result)
    ov = data["overview"]
    ai = data["ai"]
    bench = data["benchmark"]
    lag = data["timeLag"]

    ev = data["evaluation"]
    pass_str = f"{ai['quoteMatchPct']:.1f}%" if ai["quoteMatchPct"] is not None else "—"
    prec = ev["splits"]["precisionPct"]
    prec_str = f"{prec:.1f}%" if prec is not None else "검수 전"
    lag_str = f"{lag['medianMinutes']:.0f}분" if lag["medianMinutes"] is not None else "—"
    if lag["medianMinutes"] is not None and lag["medianMinutes"] >= 120:
        lag_str = f"{lag['medianMinutes'] / 60:.1f}시간"

    kpis = (
        "<div class='kpi-strip'>"
        f"<div class='kpi'><div class='val'>{ov['windowArticles']:,}</div><div class='lbl'>최근 7일 기사</div>"
        f"<div class='sub'>본문 확보 {ov['bodyArticles']:,}건 ({ov['bodyRatePct']}%) · SQLite 누적 {ov['dbTotalArticles']:,}건</div></div>"
        f"<div class='kpi'><div class='val'>{ov['issueCount']:,}</div><div class='lbl'>하이브리드 사건 군집</div>"
        f"<div class='sub'>언론사 2곳 이상 · DB 크기 {ov['dbSizeKb']:.0f} KB</div></div>"
        f"<div class='kpi'><div class='val'>{ov['totalSplits']:,}</div><div class='lbl'>인용 대조 통과 갈림</div>"
        f"<div class='sub'>분석 이슈 {ov['analyzedIssues']}건 중 {ov['issuesWithSplits']}건 · 인용 일치율 {pass_str}</div></div>"
        f"<div class='kpi'><div class='val accent'>{prec_str}</div><div class='lbl'>사람 검수 갈림 정밀도</div>"
        f"<div class='sub'>판정 {ev['splits']['decided']}건 · 검수자 {len(ev['splits']['annotators'])}명</div></div>"
        "</div>"
    )

    # Section 1: Algorithm Benchmark
    base = bench.get("baseline") or {}
    hyb = bench.get("hybrid") or {}
    if base and hyb:
        bench_table = (
            "<table class='ledger'><thead><tr>"
            "<th>지표</th><th class='num'>베이스라인 (LSH + Jaccard 0.22 + Union-Find)</th>"
            "<th class='num'>하이브리드 (LSH + TF-IDF 코사인 + 평균연결)</th>"
            "</tr></thead><tbody>"
            f"<tr><td>전체 쌍 대비 LSH 후보 감소율</td><td class='num'>{base.get('reductionPct', 0)}%</td><td class='num'>{hyb.get('reductionPct', 0)}%</td></tr>"
            f"<tr><td>이슈 군집 수 (언론사 2곳 이상)</td><td class='num'>{base.get('issueCount', 0):,}개</td><td class='num'>{hyb.get('issueCount', 0):,}개</td></tr>"
            f"<tr class='highlight'><td>최대 군집 크기 (연쇄 뭉침 억제)</td><td class='num'>{base.get('maxClusterSize', 0):,}건</td><td class='num'>{hyb.get('maxClusterSize', 0):,}건</td></tr>"
            f"<tr><td>50건 이상 거대 덩어리 수</td><td class='num'>{base.get('giantClusters50', 0)}개</td><td class='num'>{hyb.get('giantClusters50', 0)}개</td></tr>"
            f"<tr><td>TF-IDF 코사인 응집도 (하이브리드 결합 기준과 같은 지표, 참고용)</td><td class='num'>{base.get('weightedCohesion', 0):.4f}</td><td class='num'>{hyb.get('weightedCohesion', 0):.4f}</td></tr>"
            f"<tr><td>UPGMA 분할된 연쇄 성분</td><td class='num'>—</td><td class='num'>{hyb.get('splitComponents', 0)}개</td></tr>"
            f"<tr><td>군집화 실행 시간</td><td class='num'>{base.get('elapsedMs', 0):,.0f} ms</td><td class='num'>{hyb.get('elapsedMs', 0):,.0f} ms</td></tr>"
            "</tbody></table>"
        )
        bench_chart = _svg_hbar([
            ("베이스라인 최대", int(base.get("maxClusterSize") or 0), "#847e73"),
            ("하이브리드 최대", int(hyb.get("maxClusterSize") or 0), "#b3261e"),
        ], unit="건")
        bench_sec = (
            "<h2>1. 군집화 알고리즘 비교 (같은 7일 한국어 기사 코퍼스)</h2>"
            "<p class='deck'>단일 연결(Union-Find)은 공통 단어 하나로 다른 사건이 연쇄 병합되어 수백 건짜리 주제 주머니를 만듭니다. "
            "하이브리드는 MinHash/LSH 후보 위에 TF-IDF 코사인 재검증과 평균 연결(UPGMA) 분할을 더해 거대 덩어리를 줄입니다. "
            "어느 쪽이 사건을 더 정확히 묶는지는 아래 5절의 사람 판정 쌍으로 잽니다.</p>"
            f"<div class='two-col'><div>{bench_table}</div>"
            f"<div class='chart-box'><h3>최대 단일 군집 크기 비교 (낮을수록 세부 사건 분리)</h3>{bench_chart}"
            "<p class='small-note'>출처: galrim.db cluster_runs 최신 실행 기록.</p></div></div>"
        )
    else:
        bench_sec = (
            "<h2>1. 군집화 알고리즘 비교</h2>"
            "<div class='empty-box'><code>python -m galrim rebuild</code>를 실행하면 베이스라인과 하이브리드 군집 비교 지표가 기록됩니다.</div>"
        )

    # Section 2: Field distribution
    field_rows = "".join(
        f"<tr><td><b>{_esc(f['name'])}</b></td><td class='num'>{f['articles']:,}</td>"
        f"<td class='num'>{f['issues']:,}</td><td class='num'>{f['analyzed']:,}</td><td class='num'>{f['splits']:,}</td></tr>"
        for f in data["fields"]
    )
    field_chart = _svg_hbar([(f["name"], f["articles"], "#1d4d6b") for f in data["fields"]], unit="건")
    field_sec = (
        "<h2>2. 분야별 수집 · 군집 · 갈림 현황</h2>"
        "<div class='two-col'>"
        f"<div class='chart-box'><h3>분야별 최근 7일 수집 기사 수</h3>{field_chart}"
        "<p class='small-note'>15개 언론사 분야 RSS + 구글 뉴스 9개 토픽 피드(피드당 최대 120건).</p></div>"
        "<table class='ledger'><thead><tr>"
        "<th>분야</th><th class='num'>기사</th><th class='num'>이슈</th><th class='num'>AI 분석</th><th class='num'>갈림</th>"
        f"</tr></thead><tbody>{field_rows}</tbody></table></div>"
    )

    # Section 3: AI Pipeline & Verification
    type_colors = {"number": "#b3261e", "conclusion": "#1d4d6b", "framing": "#855600"}
    type_chart = _svg_hbar([(t["label"], t["count"], type_colors[t["key"]]) for t in ai["types"]], unit="건")
    tone_chart = _svg_hbar([(t["label"], t["count"], "#5b574f") for t in ai["tones"]], unit="건") if ai["tones"] else "<p class='meta'>1단계 추출 데이터가 아직 없습니다.</p>"
    avg_lat = f"{ai['avgLatencyMs'] / 1000:.1f}초" if ai["avgLatencyMs"] else "—"
    succ_str = f"{ai['successRatePct']:.1f}%" if ai["successRatePct"] is not None else "—"
    ai_table = (
        "<table class='ledger'><thead><tr><th>AI 파이프라인 지표</th><th class='num'>측정값</th></tr></thead><tbody>"
        f"<tr><td>총 분석 이슈 (현 시점 스탬프 일치)</td><td class='num'>{ai['totalCalls']}건</td></tr>"
        f"<tr><td>호출 성공률 (JSON 복구 · thinking 제어 적용)</td><td class='num'>{succ_str} ({ai['successCalls']}/{ai['totalCalls']})</td></tr>"
        f"<tr><td>평균 응답 시간 (2단계 합산)</td><td class='num'>{avg_lat}</td></tr>"
        f"<tr><td>모델 생성 갈림 후보</td><td class='num'>{ai['checkedSplits']}건</td></tr>"
        f"<tr class='highlight'><td>인용 원문 대조 통과</td><td class='num'>{ai['passedSplits']}건 ({pass_str})</td></tr>"
        f"<tr><td>대조 실패로 제외</td><td class='num'>{ai['droppedSplits']}건</td></tr>"
        + "".join(
            f"<tr><td>　└ {_esc(reason['label'])}</td><td class='num'>{reason['count']}건</td></tr>"
            for reason in ai["dropReasons"]
        )
        + f"<tr><td>갈림 없음으로 끝난 이슈</td><td class='num'>{ai['issuesWithoutSplits']}건</td></tr>"
        "</tbody></table>"
    )
    ai_sec = (
        f"<h2>3. AI 다단계 비교와 인용 대조 ({_esc(llm.label())})</h2>"
        "<p class='deck'>1단계에서 언론사별 핵심 주장·수치·논조를 구조화 추출하고, 2단계에서 3가지 유형(수치 불일치, 결론 대립, 프레이밍 차이)으로 교차 비교합니다. "
        "마지막으로 인용 문장과 갈린 표현이 원문에 그대로 있는지 대조합니다. 이 대조는 인용이 실재하는지만 확인할 뿐, 갈림이 맞는지는 확인하지 못합니다.</p>"
        f"<div class='two-col'><div>{ai_table}</div>"
        f"<div class='chart-box'><h3>갈림 유형별 분포</h3>{type_chart}"
        f"<h3 style='margin-top:18px'>1단계 기사 논조 분포</h3>{tone_chart}</div></div>"
    )

    # Section 4: Outlet pair matrix
    out = data["outlets"]
    heatmap = _svg_heatmap(out["names"], out["matrix"], out["maxCell"])
    pair_rows = "".join(
        f"<tr><td>{_esc(p['left'])} ↔ {_esc(p['right'])}</td><td class='num'>{p['count']}건</td></tr>"
        for p in out["topPairs"]
    )
    pair_table = (
        "<table class='ledger'><thead><tr><th>언론사 쌍</th><th class='num'>갈림 공출현</th></tr></thead>"
        f"<tbody>{pair_rows}</tbody></table>"
        if pair_rows else "<div class='empty-box'>상위 이슈 배치 분석을 실행하면 언론사 쌍 빈도가 집계됩니다.</div>"
    )
    outlet_sec = (
        "<h2>4. 언론사 쌍 갈림 행렬과 인용 기사 간 시차</h2>"
        f"<p class='deck'>인용 대조를 통과한 갈림에서 서로 다른 수치·결론·프레임으로 등장한 언론사 쌍을 집계합니다. "
        f"갈림에 인용된 기사끼리의 게시 시각 차는 {lag['measuredSplits']}건에서 중앙값 {lag_str}입니다. "
        "시차가 크면 보도 시점 차이로 생긴 갈림일 가능성을 함께 봐야 합니다.</p>"
        f"<div class='two-col'><div class='chart-box'><h3>언론사 × 언론사 갈림 공출현 히트맵</h3>{heatmap}</div>"
        f"<div>{pair_table}</div></div>"
    )

    body = (
        "<p class='kicker'>수집 · 군집 · 비교 · 검수</p>"
        "<h1>갈림길 분석 리포트</h1>"
        "<p class='deck'>최근 7일 한국어 뉴스에 대한 군집화 비교, AI 비교 결과, 그리고 팀원 검수로 잰 정밀도입니다. "
        "<a href='/api/summary' style='text-decoration:underline'>JSON 요약 보기</a></p>"
        + _health_banner() + kpis + bench_sec + field_sec + ai_sec + outlet_sec + _evaluation_section(ev)
    )
    return _shell("분석 리포트 · 갈림길", body, result, nav="analytics", show_fields=False)


def _num(value, suffix: str = "") -> str:
    return "—" if value is None else f"{value}{suffix}"


def _evaluation_section(ev: dict) -> str:
    sp, pr, ct = ev["splits"], ev["pairs"], ev["control"]
    kappa_txt = f"Fleiss κ {sp['kappa']}" if sp["kappa"] is not None else "검수자 두 명 이상이 본 갈림이 없어 일치도 미산출"
    if sp["decided"]:
        rows = "".join(
            f"<tr><td>{_esc(TYPE_LABELS[row['type']])}</td><td class='num'>{row['decided']}</td>"
            + "".join(f"<td class='num'>{row['labels'][key]}</td>" for key in SPLIT_LABELS)
            + f"<td class='num'><b>{_num(row['precisionPct'], '%')}</b></td></tr>"
            for row in sp["types"]
        )
        heads = "".join(f"<th class='num'>{_esc(label.split(' (')[0])}</th>" for label in SPLIT_LABELS.values())
        split_html = (
            f"<table class='ledger'><thead><tr><th>유형</th><th class='num'>판정</th>{heads}<th class='num'>정밀도</th></tr></thead>"
            f"<tbody>{rows}</tbody></table>"
            f"<p class='small-note'>과반 라벨 기준. 동률 {sp['undecided']}건 제외 · {kappa_txt} · 검수자 {', '.join(map(_esc, sp['annotators']))}</p>"
        )
    else:
        split_html = (
            "<div class='empty-box'>아직 사람이 판정한 갈림이 없습니다.</div>" if mode.public()
            else "<div class='empty-box'>아직 판정된 갈림이 없습니다. 상단 <a href='/review'>사람 검수</a>에서 판정하세요.</div>"
        )

    if pr["decided"]:
        method_rows = "".join(
            f"<tr><td>{name}</td><td class='num'>{_num(pr[key]['precision'])}</td>"
            f"<td class='num'>{_num(pr[key]['recall'])}</td><td class='num'><b>{_num(pr[key]['f1'])}</b></td></tr>"
            for key, name in (("baseline", "베이스라인"), ("hybrid", "하이브리드"))
        )
        strata_rows = "".join(
            f"<tr><td>{_esc(row['label'])}</td><td class='num'>{row['population']:,}</td>"
            f"<td class='num'>{row['decided']}/{row['sampled']}</td><td class='num'>{_num(row['samePct'], '%')}</td></tr>"
            for row in pr["strata"]
        )
        pair_kappa = f"Fleiss κ {pr['kappa']}" if pr["kappa"] is not None else "일치도 미산출"
        pair_html = (
            "<div class='two-col'><div>"
            "<table class='ledger'><thead><tr><th>방법</th><th class='num'>정밀도</th><th class='num'>재현율</th><th class='num'>F1</th></tr></thead>"
            f"<tbody>{method_rows}</tbody></table>"
            f"<p class='small-note'>층별 역확률 가중 추정 · {pair_kappa}. 재현율은 LSH 후보 안에서의 값입니다.</p></div>"
            "<table class='ledger'><thead><tr><th>표본 층</th><th class='num'>모집단 쌍</th><th class='num'>판정/표본</th><th class='num'>같은 사건 비율</th></tr></thead>"
            f"<tbody>{strata_rows}</tbody></table></div>"
        )
    elif pr["sampled"]:
        pair_link = "기사 쌍 검수" if mode.public() else "<a href='/review/pairs'>기사 쌍 검수</a>"
        pair_html = f"<div class='empty-box'>기사 쌍 {pr['sampled']}건이 뽑혀 있습니다. {pair_link}에서 판정이 끝나면 정밀도가 계산됩니다.</div>"
    else:
        pair_html = "<div class='empty-box'><code>python -m galrim sample-pairs 200</code>으로 판정할 기사 쌍을 먼저 뽑으세요.</div>"

    if ct["runs"]:
        control_html = (
            f"<p class='deck'>같은 기사 한 건을 두 매체 이름으로 복제해 넣은 대조군 {ct['runs']}건 중 "
            f"모델이 갈림을 제안한 건 {ct['proposedRuns']}건, 인용 대조까지 통과한 건 {ct['falsePositiveRuns']}건"
            f"({_num(ct['falsePositivePct'], '%')})입니다. 대조군에서 나온 갈림은 모두 오탐입니다.</p>"
        )
    else:
        control_html = "<div class='empty-box'><code>python -m galrim control 10</code>으로 음성 대조군을 실행하세요.</div>"

    return (
        "<h2>5. 사람 검수 평가</h2>"
        "<p class='deck'>모델과 군집이 스스로 만든 지표 대신, 팀원이 독립적으로 판정한 라벨로 잽니다.</p>"
        f"<h3>갈림 정밀도 (유형별)</h3>{split_html}"
        f"<h3 style='margin-top:22px'>군집 정확도 (기사 쌍 판정)</h3>{pair_html}"
        f"<h3 style='margin-top:22px'>음성 대조군</h3>{control_html}"
    )


def _review_tabs(active: str, who: str) -> str:
    query = "?who=" + urllib.parse.quote(who) if who else ""
    tabs = (("splits", "/review", "갈림 검수"), ("pairs", "/review/pairs", "기사 쌍 검수"))
    links = "".join(
        f"<a class='btn{'' if key == active else ' ghost'}' href='{href}{query}'>{label}</a>"
        for key, href, label in tabs
    )
    return f"<p style='display:flex;gap:8px'>{links}</p>"


def _who_form(action: str, who: str) -> str:
    return (
        f"<form class='who-form' method='get' action='{action}'>"
        "<label for='who'>검수자 이름</label>"
        f"<input id='who' name='who' value='{_esc(who)}' maxlength='20' required>"
        "<button type='submit' class='ghost'>시작</button></form>"
    )


def render_review(result: dict | None, who: str, queue: list[dict], labels: list[dict]) -> str:
    mine = {row["splitKey"]: row for row in labels if row["annotator"] == who}
    head = (
        "<p class='kicker'>사람 검수</p><h1>갈림 검수</h1>"
        "<p class='deck'>모델이 고른 갈림이 실제로 같은 기준의 차이인지 판정합니다. "
        "다른 검수자의 판정은 보이지 않습니다. 일치도를 재려면 각자 독립적으로 판정해야 합니다.</p>"
        + _review_tabs("splits", who) + _who_form("/review", who)
    )
    if not who:
        return _shell("갈림 검수 · 갈림길", head, result, nav="review", show_fields=False)
    ordered = sorted(queue, key=lambda item: item["key"] in mine)
    blocks = []
    for item in ordered:
        split, issue, key = item["split"], item["issue"], item["key"]
        current = mine.get(key, {})
        radios = "".join(
            f"<label><input type='radio' name='label' value='{value}' required"
            f"{' checked' if current.get('label') == value else ''}>{_esc(text)}</label>"
            for value, text in SPLIT_LABELS.items()
        )
        done = "<span class='done-mark'>판정함</span>" if current else ""
        stype = split.get("type") or "conclusion"
        blocks.append(
            f"<section class='split-block {stype if stype in TYPE_LABELS else 'conclusion'}' id='s-{key}'>"
            f"{_split_type_tag(split)} {done}"
            f"<h3>{_esc(split.get('topic') or '보도 차이')}</h3>"
            f"<p class='meta'><a href='/issue/{_esc(issue['id'])}' target='_blank'>{_esc(issue['headline'])}</a></p>"
            f"<p class='explain'>{_esc(split.get('text') or '')}</p>{_basis_line(split)}{_sides_grid(split)}"
            "<form class='verdict-form' method='post' action='/review/split'>"
            f"<input type='hidden' name='key' value='{key}'><input type='hidden' name='issue' value='{_esc(issue['id'])}'>"
            f"<input type='hidden' name='type' value='{_esc(stype)}'><input type='hidden' name='who' value='{_esc(who)}'>"
            f"<div class='verdicts'>{radios}</div>"
            f"<div class='row'><input type='text' name='note' maxlength='200' placeholder='메모 (선택)' value='{_esc(current.get('note'))}'>"
            "<button type='submit'>저장</button></div></form></section>"
        )
    progress = f"<p class='meta'>{_esc(who)} · {sum(1 for item in queue if item['key'] in mine)}/{len(queue)}건 판정</p>"
    empty = "" if blocks else "<div class='empty-box'>검수할 갈림이 없습니다. <code>python -m galrim analyze 20</code>을 먼저 실행하세요.</div>"
    return _shell("갈림 검수 · 갈림길", head + progress + "".join(blocks) + empty, result, nav="review", show_fields=False)


def _pair_card(article: dict | None) -> str:
    if not article:
        return "<article><p class='meta'>기사를 찾을 수 없습니다.</p></article>"
    text = (article.get("body") or article.get("summary") or "").strip()
    excerpt = text[:320] + ("…" if len(text) > 320 else "")
    link = _url(article)
    title = f"<a href='{_esc(link)}' target='_blank' rel='noopener'>{_esc(article['title'])}</a>" if link else _esc(article["title"])
    return (
        f"<article><p class='meta'>{_esc(article.get('source'))} · {_esc(_stamp(article))}</p>"
        f"<h4>{title}</h4><p class='meta'>{_esc(excerpt)}</p></article>"
    )


def render_review_pairs(
    result: dict | None, who: str, samples: list[dict], articles: dict[str, dict], labels: list[dict],
) -> str:
    mine = {row["pairKey"]: row["label"] for row in labels if row["annotator"] == who}
    head = (
        "<p class='kicker'>사람 검수</p><h1>기사 쌍 검수</h1>"
        "<p class='deck'>두 기사가 같은 사건을 다루는지만 판정합니다. 같은 주제라도 다른 날 다른 일이면 다른 사건입니다. "
        "어느 군집 방법에서 뽑힌 쌍인지는 보이지 않습니다.</p>"
        + _review_tabs("pairs", who) + _who_form("/review/pairs", who)
    )
    if not who:
        return _shell("기사 쌍 검수 · 갈림길", head, result, nav="review", show_fields=False)
    ordered = sorted(samples, key=lambda row: (row["pairKey"] in mine, row["pairKey"]))
    blocks = []
    for sample in ordered:
        key = sample["pairKey"]
        radios = "".join(
            f"<label><input type='radio' name='label' value='{value}' required"
            f"{' checked' if mine.get(key) == value else ''}>{text}</label>"
            for value, text in PAIR_LABELS.items()
        )
        done = "<span class='done-mark'>판정함</span>" if key in mine else ""
        blocks.append(
            f"<section class='split-block conclusion'>{done}"
            f"<div class='pair-grid'>{_pair_card(articles.get(sample['leftId']))}{_pair_card(articles.get(sample['rightId']))}</div>"
            "<form class='verdict-form' method='post' action='/review/pair'>"
            f"<input type='hidden' name='key' value='{_esc(key)}'><input type='hidden' name='who' value='{_esc(who)}'>"
            f"<div class='row'><div class='verdicts'>{radios}</div><button type='submit'>저장</button></div></form></section>"
        )
    progress = f"<p class='meta'>{_esc(who)} · {len([s for s in samples if s['pairKey'] in mine])}/{len(samples)}쌍 판정</p>"
    empty = "" if blocks else "<div class='empty-box'><code>python -m galrim sample-pairs 200</code>으로 기사 쌍을 먼저 뽑으세요.</div>"
    return _shell("기사 쌍 검수 · 갈림길", head + progress + "".join(blocks) + empty, result, nav="review", show_fields=False)


def render_message(title: str, message: str, result: dict | None = None, back: str = "") -> str:
    target = f"<a class='btn' href='{_esc(back)}'>이전 화면으로</a> " if back else ""
    body = (
        f"<p class='kicker'>안내</p><h1>{_esc(title)}</h1><p class='deck'>{_esc(message)}</p>"
        f"<p>{target}<a class='btn ghost' href='/'>이슈 데스크로 이동</a></p>"
    )
    return _shell(title, body, result, show_fields=False)
