"""갈림길 화면. 순위는 보도량, 본문은 언론사별로 갈린 부분이다."""

import html
import re
from datetime import datetime, timedelta, timezone

from .compose import compared_issue_ids, comparison_for

KST = timezone(timedelta(hours=9))

STYLE = """
:root {
  --bg:#f3f5f4; --paper:#ffffff; --ink:#15211c; --muted:#56635d; --line:#dbe3df;
  --accent:#0f6b4c; --accent-soft:#e5f1eb; --split:#a6420e; --split-soft:#fbeee6; --mark:#fff0b3;
}
* { box-sizing:border-box; }
body { margin:0; background:var(--bg); color:var(--ink); font-family:"Malgun Gothic","Apple SD Gothic Neo",sans-serif; line-height:1.55; }
a { color:var(--accent); }
a:focus-visible, button:focus-visible { outline:3px solid var(--accent); outline-offset:2px; }
.skip { position:absolute; left:12px; top:-48px; background:#fff; padding:8px 12px; border-radius:8px; }
.skip:focus { top:12px; }
.wrap { width:min(1180px, calc(100% - 32px)); margin:0 auto; }
header.top { display:flex; flex-wrap:wrap; align-items:center; justify-content:space-between; gap:12px; padding:24px 0 12px; }
.brand { color:var(--ink); text-decoration:none; }
.brand b { display:block; font-size:22px; letter-spacing:-0.02em; }
.brand span { color:var(--muted); font-size:14px; }
.refresh { display:flex; align-items:center; gap:12px; color:var(--muted); font-size:13px; }
button { border:0; background:var(--accent); color:#fff; border-radius:10px; padding:10px 14px; font:inherit; font-size:14px; cursor:pointer; min-height:40px; }
.layout { display:grid; grid-template-columns:minmax(0, 1fr) 340px; gap:24px; align-items:start; padding-bottom:48px; }
main { min-width:0; }
h1 { font-size:28px; line-height:1.3; margin:8px 0 6px; letter-spacing:-0.02em; }
h2 { font-size:19px; margin:32px 0 12px; }
h3 { font-size:16px; margin:0 0 8px; }
.note { color:var(--muted); margin:0 0 16px; }
.meta { color:var(--muted); font-size:14px; }
.chips { display:flex; flex-wrap:wrap; gap:6px; margin:10px 0 0; padding:0; list-style:none; }
.chip { background:var(--accent-soft); color:var(--accent); border-radius:999px; padding:2px 10px; font-size:13px; }
.chip.split { background:var(--split-soft); color:var(--split); font-weight:700; }
mark { background:var(--mark); color:inherit; padding:0 2px; border-radius:3px; }
.panel { background:var(--paper); border:1px solid var(--line); border-radius:16px; padding:16px; }
.panel.block { margin-bottom:12px; }
.card { display:block; background:var(--paper); border:1px solid var(--line); border-left:4px solid var(--split); border-radius:14px; padding:16px 18px; margin:0 0 14px; color:inherit; text-decoration:none; }
.card:hover { border-color:var(--split); }
.card strong { display:block; font-size:18px; line-height:1.4; }
.pair { display:grid; grid-template-columns:repeat(auto-fit, minmax(220px, 1fr)); gap:10px; margin-top:12px; }
.side { background:var(--bg); border-radius:10px; padding:10px 12px; }
.side b { display:block; font-size:14px; }
.side p { margin:4px 0 0; }
.value { color:var(--split); font-weight:700; }
.empty { background:var(--paper); border:1px dashed var(--line); border-radius:14px; padding:20px; color:var(--muted); }
aside.rank { position:sticky; top:16px; }
aside.rank h2 { margin:0 0 4px; font-size:17px; }
aside.rank ol { list-style:none; margin:12px 0 0; padding:0; }
aside.rank li + li { border-top:1px solid var(--line); }
aside.rank a { display:grid; grid-template-columns:28px minmax(0, 1fr); gap:8px; padding:10px 4px; color:inherit; text-decoration:none; border-radius:8px; }
aside.rank a:hover, aside.rank a[aria-current="page"] { background:var(--accent-soft); }
.no { font-weight:700; color:var(--accent); font-size:17px; text-align:center; }
.title { display:-webkit-box; -webkit-line-clamp:2; -webkit-box-orient:vertical; overflow:hidden; font-size:14px; line-height:1.45; }
.sub { display:block; color:var(--muted); font-size:12px; margin-top:2px; }
.flag { color:var(--split); font-weight:700; }
.formula { color:var(--muted); font-size:12px; margin:12px 0 0; }
.back { display:inline-block; margin:4px 0 8px; font-size:14px; }
.outlets { display:grid; grid-template-columns:repeat(auto-fill, minmax(260px, 1fr)); gap:12px; }
.outlet { background:var(--paper); border:1px solid var(--line); border-radius:14px; padding:14px 16px; }
.outlet.diff { border-left:4px solid var(--split); }
.outlet header { display:flex; justify-content:space-between; gap:8px; align-items:baseline; margin-bottom:6px; }
.outlet ul { list-style:none; margin:0; padding:0; }
.outlet li { padding:8px 0; }
.outlet li + li { border-top:1px solid var(--line); }
.outlet .lead { margin:4px 0 0; color:var(--muted); font-size:14px; }
.timeline { list-style:none; margin:0; padding:0 0 0 18px; border-left:2px solid var(--line); }
.timeline li { position:relative; padding:0 0 16px 14px; }
.timeline li::before { content:""; position:absolute; left:-25px; top:6px; width:12px; height:12px; border-radius:50%; background:var(--paper); border:2px solid var(--accent); }
.timeline li.diff::before { border-color:var(--split); background:var(--split); }
.timeline time { display:block; color:var(--muted); font-size:13px; }
.badge { display:inline-block; margin-left:6px; padding:0 6px; border-radius:6px; background:var(--split-soft); color:var(--split); font-size:12px; font-weight:700; }
.source-note { font-size:12px; color:var(--muted); margin:8px 0 0; }
.also { font-size:12px; color:var(--muted); margin:6px 0 0; }
.part { font-weight:400; color:var(--muted); font-size:12px; }
details.checked { margin:4px 0 0; color:var(--muted); font-size:14px; }
details.checked summary { cursor:pointer; padding:6px 0; }
details.checked ul { margin:6px 0 0; padding-left:20px; }
@media (max-width: 900px) {
  .layout { grid-template-columns:1fr; }
  aside.rank { position:static; }
  h1 { font-size:24px; }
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


def _needles(issue: dict, splits: list[dict]) -> dict[str, list[str]]:
    by_source: dict[str, list[str]] = {}
    for div in splits:
        for side in div["sides"]:
            raw = side.get("raw") or side.get("value") or ""
            if raw:
                by_source.setdefault(side["source"], []).append(raw)
    found: dict[str, list[str]] = {}
    for article in issue["articles"]:
        words = by_source.get(article.get("source") or "")
        if words:
            found[article["id"]] = words
    return found


def _lead(article: dict) -> str:
    summary = " ".join((article.get("summary") or "").split())
    title = article.get("title") or ""
    if not summary or summary.startswith(title) or title.startswith(summary):
        return ""
    return summary[:180] + ("…" if len(summary) > 180 else "")


PART = {"title": "제목", "summary": "앞부분", "body": "본문"}


def _shown(side: dict, unit: str) -> str:
    return side.get("raw") or f"{side['value']}{unit}"


def _split_label(div: dict) -> str:
    shown = []
    for side in div["sides"]:
        label = _shown(side, div["unit"])
        if label not in shown:
            shown.append(label)
    return f"{div['topic']} {' · '.join(shown)}"


def _sides(div: dict) -> str:
    rows = []
    for side in div["sides"]:
        needle = side.get("raw") or side["value"]
        part = PART.get(side.get("part", ""), "")
        also = side.get("also") or []
        also_html = f"<p class='also'>같은 값: {_esc(', '.join(also))}</p>" if also else ""
        rows.append(
            f"<article class='side'><b>{_esc(side['source'])} · <span class='value'>{_esc(_shown(side, div['unit']))}</span>"
            f"{f' <span class=part>{part}</span>' if part else ''}</b>"
            f"<p>“{marked(side['sentence'], [needle])}”</p>{also_html}</article>"
        )
    return f"<div class='pair'>{''.join(rows)}</div>"


def _url(article: dict) -> str:
    return article.get("finalUrl") or article.get("url") or ""


def _stamp(article: dict) -> str:
    return _when(article.get("publishedAt") or article.get("firstSeen"))


def _quoted(issue: dict, splits: list[dict]) -> dict[str, list[tuple[str, str]]]:
    """모델이 인용한 문장을 그 언론사의 첫 카드에 붙인다."""
    pending: dict[str, list[tuple[str, str]]] = {}
    for div in splits:
        for side in div["sides"]:
            pending.setdefault(side["source"], []).append((side["sentence"], side.get("raw") or side.get("value") or ""))
    found: dict[str, list[tuple[str, str]]] = {}
    for article in issue["articles"]:
        quotes = pending.pop(article.get("source") or "", None)
        if quotes:
            found[article["id"]] = quotes
    return found


def _ask_form(issue_id: str, label: str) -> str:
    return (
        f"<form method='post' action='/issue/{_esc(issue_id)}/compare'>"
        f"<button type='submit'>{_esc(label)}</button></form>"
        "<p class='source-note'>이 이슈의 언론사 기사를 Z.ai에 보냅니다. 모델이 숫자나 결론이 갈린 문장을 고르고, "
        "그 문장이 원문에 있을 때만 화면에 올립니다. 어느 쪽이 사실인지는 정하지 않습니다. 본문이 긴 순으로 최대 8곳입니다.</p>"
    )


def _rank_panel(result: dict | None, current: str = "") -> str:
    if not result:
        body = "<p class='note'>기사를 받으면 최근 7일 보도량으로 순위를 만듭니다.</p>"
    else:
        issues = {issue["id"]: issue for issue in result["issues"]}
        compared = compared_issue_ids(result["issues"])
        rows = []
        for number, issue_id in enumerate(result.get("ranking") or [], 1):
            issue = issues.get(issue_id)
            if not issue:
                continue
            flag = " · <span class='flag'>갈림 있음</span>" if issue_id in compared else ""
            here = " aria-current='page'" if issue_id == current else ""
            rows.append(
                f"<li><a href='/issue/{_esc(issue_id)}'{here}><span class='no'>{number}</span>"
                f"<span><span class='title'>{_esc(issue['headline'])}</span>"
                f"<span class='sub'>언론사 {len(issue['outlets'])}곳 · 기사 {issue['articleCount']}건 · {issue['score']}점{flag}</span></span></a></li>"
            )
        body = f"<ol>{''.join(rows)}</ol>" if rows else "<p class='note'>두 곳 이상의 언론사가 다룬 이슈가 아직 없습니다.</p>"
        weights = result.get("weights") or {"outlet": 3, "article": 1}
        body += (
            f"<p class='formula'>점수 = 언론사 수 × {weights['outlet']} + 기사 수 × {weights['article']}. "
            "최근 7일, 두 곳 이상이 보도한 이슈만 셉니다. RSS에는 조회수가 없어 보도량으로 셉니다.</p>"
        )
    return (
        "<aside class='rank panel' aria-labelledby='rank-title'>"
        "<h2 id='rank-title'>이번 주 이슈 순위</h2>"
        f"{body}</aside>"
    )


def _shell(title: str, body: str, result: dict | None, current: str = "") -> str:
    status = ""
    if result:
        status = f"<span>{_esc(_when(result.get('fetchedAt')))} 수집 · 최근 7일 기사 {result.get('windowCount', 0):,}건</span>"
    return (
        "<!doctype html><html lang='ko'><head><meta charset='utf-8'>"
        "<meta name='viewport' content='width=device-width, initial-scale=1'>"
        f"<title>{_esc(title)}</title><style>{STYLE}</style></head><body>"
        "<a class='skip' href='#main'>본문으로 건너뛰기</a>"
        "<header class='top wrap'>"
        "<a class='brand' href='/'><b>갈림길</b><span>같은 사건, 언론사마다 다른 말</span></a>"
        f"<form class='refresh' method='post' action='/refresh'>{status}<button type='submit'>지금 기사 다시 받기</button></form>"
        "</header>"
        f"<div class='layout wrap'><main id='main'>{body}</main>{_rank_panel(result, current)}</div>"
        "</body></html>"
    )


def render_home(result: dict | None) -> str:
    if result is None:
        body = (
            "<h1>아직 받은 기사가 없습니다</h1>"
            "<p class='note'>버튼을 누르면 여러 언론사의 최신 기사를 받아 7일간 쌓습니다. 갈린 문장은 이슈를 연 뒤 찾을 때 Z.ai가 고릅니다.</p>"
        )
        return _shell("갈림길", body, None)
    compared = compared_issue_ids(result["issues"])
    found = [issue for issue in result["issues"] if issue["id"] in compared]
    found.sort(key=lambda issue: issue["lastAt"], reverse=True)
    cards = []
    for issue in found:
        saved = comparison_for(issue) or {}
        chips = "".join(f"<li class='chip split'>{_esc(_split_label(div))}</li>" for div in saved.get("splits") or [])
        first = (saved.get("splits") or [None])[0]
        cards.append(
            f"<a class='card' href='/issue/{_esc(issue['id'])}'>"
            f"<strong>{_esc(issue['headline'])}</strong>"
            f"<span class='meta'>언론사 {len(issue['outlets'])}곳 · 기사 {issue['articleCount']}건 · {_esc(_when(issue['lastAt']))} 최신</span>"
            f"<ul class='chips'>{chips}</ul>{_sides(first) if first else ''}</a>"
        )
    if not cards:
        cards.append(
            "<p class='empty'>아직 갈린 말을 찾은 이슈가 없습니다. "
            "오른쪽 순위에서 이슈를 연 다음 ‘갈린 말 찾기’를 누르면 Z.ai가 그 기사를 읽고 고릅니다.</p>"
        )
    body = (
        "<h1>언론사마다 다르게 쓴 사건</h1>"
        f"<p class='note'>같은 사건으로 묶인 이슈입니다. 갈린 문장은 이슈마다 요청할 때 모델이 찾습니다. 지금까지 {len(found)}건. 어느 쪽이 맞는지는 정하지 않습니다.</p>"
        + "".join(cards)
    )
    return _shell("갈림길", body, result)


def render_issue(result: dict, issue: dict) -> str:
    saved = comparison_for(issue)
    splits = (saved or {}).get("splits") or []
    needles = _needles(issue, splits)
    keywords = "".join(f"<li class='chip'>{_esc(word)}</li>" for word in issue.get("keywords") or [])
    head = (
        "<a class='back' href='/'>← 이슈 목록</a>"
        f"<h1>{_esc(issue['headline'])}</h1>"
        f"<p class='meta'>언론사 {len(issue['outlets'])}곳 · 기사 {issue['articleCount']}건 · "
        f"{_esc(_when(issue['firstAt']))} ~ {_esc(_when(issue['lastAt']))} · 보도량 {issue['score']}점</p>"
        f"<ul class='chips'>{keywords}</ul>"
    )

    blocks = []
    for div in splits:
        blocks.append(
            f"<section class='panel block'><h3><span class='chip split'>{_esc(_split_label(div))}</span></h3>"
            f"<p>{_esc(div['text'])}</p>{_sides(div)}"
            "<p class='source-note'>Z.ai가 고른 문장입니다. 인용과 숫자를 원문과 대조했습니다.</p></section>"
        )
    if saved and saved.get("error"):
        blocks.append(f"<p class='empty'>{_esc(saved['error'])}</p>")
    elif saved and not splits:
        blocks.append("<p class='empty'>Z.ai가 이 이슈에서 갈린 숫자나 결론을 찾지 못했습니다.</p>")
    elif not saved:
        blocks.append("<p class='empty'>아직 찾지 않았습니다. 언론사별 보도는 아래에서 바로 비교할 수 있습니다.</p>")
    label = "다시 찾기" if saved else "갈린 말 찾기"
    split = "<h2>갈린 부분</h2>" + "".join(blocks) + _ask_form(issue["id"], label)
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
            lead = _lead(article)
            lead_html = f"<p class='lead'>{marked(lead, needles.get(article['id'], []))}</p>" if lead else ""
            lead_html += "".join(
                f"<p class='lead'>본문: “{marked(sentence, [needle])}”</p>" for sentence, needle in quoted.get(article["id"], [])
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
            f"<li class='{'diff' if differs else ''}'><time>{_esc(_stamp(article))} · {_esc(article.get('source'))}</time>{link}{badge}</li>"
        )
    timeline = f"<h2>시간순 타임라인</h2><ol class='timeline'>{''.join(steps)}</ol>"

    return _shell(f"{issue['headline']} · 갈림길", head + split + outlets + timeline, result, issue["id"])


def render_message(title: str, message: str, result: dict | None = None) -> str:
    return _shell(title, f"<h1>{_esc(title)}</h1><p class='note'>{_esc(message)}</p>", result)
