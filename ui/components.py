"""
ui/components.py - the building blocks every page is made of.

Each function returns an HTML string; pages join them and hand the result
to st.html once. Two rules hold everywhere:

  1. Every piece of text from the library goes through esc(). Page titles
     and quotes come from other websites and must never become HTML.
  2. Every image is drawn ON TOP of a designed tile. Streamlit strips
     onerror handlers, so a broken image cannot replace itself - but if it
     fails to load, the tile underneath simply shows through.
"""

from __future__ import annotations

import html
from datetime import date
from urllib.parse import quote

import sources

EVIDENCE = sources.EVIDENCE_LABELS
COUNTRIES = sources.EUROPE_COUNTRIES

NAV = [
    ("home", "Home", "?"),
    ("cases", "Case studies", "?page=cases"),
    ("news", "News", "?page=news"),
    ("articles", "Articles", "?page=articles"),
    ("newsletter", "Newsletter", "?page=newsletter"),
    ("brief", "Today's brief", "?page=brief"),
    ("method", "How we verify", "?page=method"),
]

RAIL_ICON = ('<svg viewBox="0 0 48 48" fill="none" stroke="currentColor" stroke-width="2" '
             'stroke-linecap="round"><path d="M16 6 10 42M32 6l6 36M13 15h22M12 24h24M11 33h26"/></svg>')


def esc(text) -> str:
    return html.escape(str(text or ""), quote=True)


def fmt_date(iso: str | None) -> str:
    if not iso:
        return "Date not stated"
    try:
        d = date.fromisoformat(iso[:10])
        return d.strftime("%-d %b %Y")
    except ValueError:
        return "Date not stated"


def country_name(iso: str | None) -> str:
    return COUNTRIES.get(iso or "", "")


def link_for(item: dict) -> str:
    """Where a card leads: our own page for things we wrote up, else the source."""
    if item.get("type") == "case_study":
        return f"?case={quote(item.get('slug') or '')}"
    if item.get("type") in ("ai_article", "blog"):
        return f"?article={quote(item.get('slug') or '')}"
    return item.get("url") or "#"


def _target(item: dict) -> str:
    """Our own pages open in the same tab; other websites in a new one."""
    href = link_for(item)
    return 'target="_self"' if href.startswith("?") else 'target="_blank" rel="noopener"'


def media(image: dict | None, label: str = "Railways", extra_class: str = "") -> str:
    """16:9 picture with the tile underneath. Works with no image at all."""
    image = image or {}
    url = image.get("url")
    photo = ""
    if url:
        safe = esc(url).replace("(", "%28").replace(")", "%29")
        photo = (f'<div class="mi-photo" role="img" aria-label="{esc(image.get("alt"))}" '
                 f'style="background-image:url(\'{safe}\')"></div>')
    tile = f'<div class="mi-tile">{RAIL_ICON}<div>{esc(image.get("label") or label)}</div></div>'
    return f'<div class="mi-media {extra_class}">{tile}{photo}</div>'


def credit(image: dict | None) -> str:
    image = image or {}
    if not image.get("credit"):
        return ""
    text = esc(image["credit"])
    if image.get("credit_url"):
        text = f'<a href="{esc(image["credit_url"])}" target="_blank" rel="noopener">{text}</a>'
    return f'<div class="mi-credit">{text}</div>'


def evidence_badge(item: dict) -> str:
    if item.get("type") in ("ai_article", "blog", "newsletter"):
        return '<span class="mi-badge mi-ev-ai" title="Written with AI, approved by an editor">AI-assisted · reviewed</span>'
    key = item.get("evidence") or "other"
    label = EVIDENCE.get(key, ("Other source", 8))[0]
    return f'<span class="mi-badge mi-ev-{esc(key)}" title="Who published the source">{esc(label)}</span>'


def kicker(item: dict) -> str:
    """CASE STUDY · RAILWAYS · CZECHIA"""
    kind = {"case_study": "Case study", "news": "Project update" if item.get("subtype") else "News",
            "ai_article": "Article", "blog": "Blog", "newsletter": "Newsletter"}.get(item.get("type"), "")
    parts = [kind, (item.get("industry") or "").replace("_", " ").title(), country_name(item.get("country"))]
    return " · ".join(p for p in parts if p)


def headline_result(item: dict) -> tuple[str, str] | None:
    res = item.get("results") or []
    if res:
        return res[0].get("value", ""), res[0].get("label", "")
    return None


# ----------------------------------------------------------------------
#  Page frame
# ----------------------------------------------------------------------

def masthead(active: str) -> str:
    today = date.today().strftime("%A %-d %B %Y")
    links = "".join(
        f'<a href="{href}" target="_self" class="{"on" if key == active else ""}">{label}</a>'
        for key, label, href in NAV)
    return (
        f'<div class="mi-topbar"><span>{today}</span>'
        f'<span>Case studies, news and analysis for maintenance and asset professionals</span></div>'
        f'<div class="mi-masthead"><div class="mi-logo">Maintenance <span>Intelligence</span></div>'
        f'<div class="mi-tagline">Evidence-checked case studies from European railways</div></div>'
        f'<nav class="mi-nav"><div class="mi-nav-links">{links}</div>'
        f'<a class="mi-cta" href="?page=generate" target="_self">Generate</a></nav>'
    )


def footer() -> str:
    return (
        '<div class="mi-footer">'
        '<div>Every case study links to its source. Every result is checked against the source text. '
        'AI-written articles are reviewed by an editor before publishing. '
        '<a href="?page=method" target="_self">How we verify</a></div>'
        '<div>Image credits on each page. Stock photos via Openverse (Creative Commons).</div>'
        '</div>'
    )


def section_head(title: str, link_text: str = "", href: str = "") -> str:
    more = f'<a href="{href}" target="_self">{esc(link_text)} &rarr;</a>' if link_text else ""
    return f'<div class="mi-section-head"><h2>{esc(title)}</h2>{more}</div>'


# ----------------------------------------------------------------------
#  Story blocks
# ----------------------------------------------------------------------

def hero(item: dict) -> str:
    href, tgt = link_for(item), _target(item)
    res = headline_result(item)
    result = (f'<div class="mi-result"><b>{esc(res[0])}</b><span>{esc(res[1])}</span></div>'
              if res else "")
    meta = (f'<div class="mi-meta">{esc(item.get("publisher"))} · {fmt_date(item.get("published_at"))} '
            f'&nbsp;{evidence_badge(item)}</div>')
    return (
        f'<div class="mi-hero">'
        f'<div class="mi-card"><a href="{href}" {tgt}>{media(item.get("image"))}</a>'
        f'{credit(item.get("image"))}</div>'
        f'<div><div class="mi-label">{esc(kicker(item))}</div>'
        f'<h1><a href="{href}" {tgt}>{esc(item.get("title"))}</a></h1>'
        f'<div class="mi-standfirst">{esc(item.get("standfirst"))}</div>'
        f'{result}{meta}'
        f'<a class="mi-readmore" href="{href}" {tgt}>Read the case study &rarr;</a></div>'
        f'</div>'
    )


def numbers_strip(items: list[dict]) -> str:
    cells = []
    for it in items:
        res = headline_result(it)
        if not res:
            continue
        cells.append(
            f'<a class="mi-number" href="{link_for(it)}" {_target(it)}><b>{esc(res[0])}</b>'
            f'<span>{esc(res[1])}</span><em>{esc(it.get("organisation"))}'
            f'{" · " + esc(country_name(it.get("country"))) if it.get("country") else ""}</em></a>')
        if len(cells) == 4:
            break
    return f'<div class="mi-numbers">{"".join(cells)}</div>' if cells else ""


def card(item: dict) -> str:
    res = headline_result(item)
    result = (f'<div class="mi-card-result"><b>{esc(res[0])}</b> {esc(res[1])}</div>' if res else "")
    return (
        f'<a class="mi-card" href="{link_for(item)}" {_target(item)}>'
        f'{media(item.get("image"))}'
        f'<div class="mi-label">{esc(kicker(item))}</div>'
        f'<h3>{esc(item.get("title"))}</h3>'
        f'<p>{esc(item.get("standfirst"))}</p>{result}'
        f'<div class="mi-card-foot"><span class="mi-meta">{esc(item.get("publisher"))} · '
        f'{fmt_date(item.get("published_at"))}</span>{evidence_badge(item)}</div>'
        f'</a>'
    )


def grid(items: list[dict]) -> str:
    return f'<div class="mi-grid">{"".join(card(i) for i in items)}</div>'


def row(item: dict) -> str:
    return (
        f'<a class="mi-row" href="{link_for(item)}" {_target(item)}>{media(item.get("image"))}'
        f'<div><div class="mi-label">{esc(kicker(item))}</div><h3>{esc(item.get("title"))}</h3>'
        f'<div class="mi-meta">{esc(item.get("publisher"))} · {fmt_date(item.get("published_at"))}</div></div></a>'
    )


def row_list(items: list[dict]) -> str:
    return f'<div class="mi-list">{"".join(row(i) for i in items)}</div>'


def explore_band(count: int) -> str:
    return (
        '<div class="mi-explore">'
        '<p>Showing <u>case studies</u> from <u>2026</u> in <u>railways</u> across <u>Europe</u></p>'
        f'<a class="mi-btn" href="?page=cases" target="_self">Explore {count} case studies &rarr;</a></div>'
    )


def newsletter_band() -> str:
    return (
        '<div class="mi-band"><div><h2>The weekly case-study digest</h2>'
        '<p>The best new railway maintenance case studies, checked and summarised, every Monday.</p></div>'
        '<a class="mi-btn" href="?page=newsletter" target="_self">Read the latest issue</a></div>'
    )


def empty(title: str, body: str) -> str:
    return f'<div class="mi-empty"><h2>{esc(title)}</h2><p class="mi-meta">{esc(body)}</p></div>'


def page(*parts: str) -> str:
    """Wrap a page's blocks in the site's root element."""
    return f'<div class="mi">{"".join(p for p in parts if p)}</div>'


# ----------------------------------------------------------------------
#  Filters (S16): chips are ordinary links that change the address
# ----------------------------------------------------------------------

def href_with(params: dict, **changes) -> str:
    """The current filters with some changed; None removes a filter."""
    from urllib.parse import urlencode
    merged = {k: v for k, v in params.items() if v not in (None, "")}
    for k, v in changes.items():
        if v is None:
            merged.pop(k, None)
        else:
            merged[k] = v
    return "?" + urlencode(merged)


def chip(label: str, href: str | None, on: bool = False, soon: bool = False) -> str:
    if soon:
        return f'<span class="mi-chip soon" title="Coming soon">{esc(label)}</span>'
    return f'<a class="mi-chip{" on" if on else ""}" href="{esc(href)}" target="_self">{esc(label)}</a>'


def chip_row(name: str, chips: list[str]) -> str:
    return f'<div class="mi-chiprow"><span class="mi-chipname">{esc(name)}</span>{"".join(chips)}</div>'


def sentence(type_label: str, year_label: str, industry_label: str, region_label: str, country: str = "") -> str:
    where = f"in <u>{esc(country)}</u>" if country else f"across <u>{esc(region_label)}</u>"
    return (f'<h1 class="mi-sentence">Showing <u>{esc(type_label)}</u> {esc(year_label)} '
            f'in <u>{esc(industry_label)}</u> {where}</h1>')


# ----------------------------------------------------------------------
#  Case study page (S16)
# ----------------------------------------------------------------------

def sup(n: int) -> str:
    return f'<sup class="mi-sup"><a href="#src-{n}">{n}</a></sup>'


def result_tiles(item: dict) -> str:
    tiles = "".join(
        f'<div class="mi-tilebox"><b>{esc(r.get("value"))}</b>'
        f'<span>{esc(r.get("label"))}{sup(r.get("source_n") or 1)}</span></div>'
        for r in (item.get("results") or []))
    return (f'<div class="mi-tiles-label">Key results</div><div class="mi-tiles">{tiles}</div>'
            if tiles else "")


EVIDENCE_EXPLAIN = {
    "peer_reviewed": "Published in an academic journal after review by independent experts.",
    "operator": "Published by the railway or infrastructure manager that did the work.",
    "eu_research": "Reported by an EU-funded research programme.",
    "association": "Published by an industry body.",
    "press": "Reported by an independent trade journalist.",
    "consultant": "Published by the consultancy that worked on the project.",
    "vendor": "Published by the company that supplied the solution. Treat results as the supplier's claim.",
    "other": "Published by a source we have not yet classified.",
}


def fact(label: str, value) -> str:
    if not value:
        return ""
    if isinstance(value, list):
        value = ", ".join(str(v) for v in value if v)
        if not value:
            return ""
    return f'<div class="mi-fact"><span>{esc(label)}</span><b>{esc(value)}</b></div>'


def sources_box(item: dict) -> str:
    rows = []
    for s in item.get("sources") or []:
        ev = EVIDENCE.get(s.get("evidence") or "other", ("Other source", 8))[0]
        rows.append(
            f'<li id="src-{s.get("n")}"><a href="{esc(s.get("url"))}" target="_blank" rel="noopener">'
            f'{esc(s.get("title") or s.get("url"))}</a>'
            f'<div class="mi-meta">{esc(s.get("publisher"))} · {fmt_date(s.get("published_at"))} · {esc(ev)} · '
            f'accessed {fmt_date(s.get("accessed_at"))}</div></li>')
    return f'<div class="mi-sources"><h3>Sources</h3><ol>{"".join(rows)}</ol></div>'


# ----------------------------------------------------------------------
#  S17: AI articles
# ----------------------------------------------------------------------
import re as _re


def md_to_html(text: str) -> str:
    """The small Markdown the writer produces -> safe HTML.

    Escapes everything first, then adds back only: ## / ### headings,
    paragraphs, - bullets, **bold**, and [n] citations as superscripts.
    """
    out, para, bullets = [], [], []

    def inline(s: str) -> str:
        s = esc(s)
        s = _re.sub(r"\[([^\]]+)\]\((https?://[^\s)]+)\)",
                    r'<a href="\2" target="_blank" rel="noopener">\1</a>', s)
        s = _re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", s)
        s = _re.sub(r"(?<![*\w])\*([^*\n]+?)\*(?!\*)", r"<i>\1</i>", s)
        s = _re.sub(r"\[(\d+)\]", lambda m: sup(int(m.group(1))), s)
        return s

    def flush():
        if para:
            out.append(f"<p>{inline(' '.join(para))}</p>")
            para.clear()
        if bullets:
            out.append("<ul>" + "".join(f"<li>{inline(b)}</li>" for b in bullets) + "</ul>")
            bullets.clear()

    for line in (text or "").splitlines():
        s = line.strip()
        if not s:
            flush()
        elif s.startswith("#"):
            flush()
            level = "h3" if s.startswith("###") else "h2"
            out.append(f"<{level}>{inline(s.lstrip('#').strip())}</{level}>")
        elif _re.match(r"^[-*•]\s+", s):
            if para:
                flush()
            bullets.append(_re.sub(r"^[-*•]\s+", "", s))
        else:
            if bullets:
                flush()
            para.append(s)
    flush()
    return "".join(out)


def reading_time(text: str) -> str:
    words = len((text or "").split())
    return f"{max(1, -(-words // 220))} min read"


def ai_byline(item: dict) -> str:
    who = f" · approved by {esc(item['approved_by'])}" if item.get("approved_by") else ""
    return (f'<div class="mi-byline"><span><b>IMA Editorial</b></span>'
            f'<span>{fmt_date(item.get("published_at"))}</span><span>{reading_time(item.get("body"))}</span>'
            f'<span class="mi-badge mi-ev-eu_research">AI-assisted, editor-reviewed{who}</span></div>')
