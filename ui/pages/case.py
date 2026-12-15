"""ui/pages/case.py - one case study, laid out like a magazine article (S16)."""

from __future__ import annotations

import streamlit as st

from ui import components as c


def _related(item: dict, items: list[dict]) -> list[dict]:
    others = [i for i in items if i.get("type") == "case_study" and i.get("status") == "published"
              and i.get("slug") != item.get("slug") and i.get("region") == "europe"]
    def closeness(i):
        return ((i.get("country") == item.get("country")) * 2
                + (bool(item.get("asset")) and i.get("asset") == item.get("asset")) * 3
                + len(set(i.get("technologies") or []) & set(item.get("technologies") or [])),
                i.get("score") or 0)
    return sorted(others, key=closeness, reverse=True)[:3]


def render(items: list[dict], slug: str) -> None:
    item = next((i for i in items if i.get("slug") == slug and i.get("status") == "published"), None)
    if not item:
        st.html(c.page(c.masthead("cases"),
                       c.empty("Case study not found", "It may have been removed or renamed."),
                       '<div style="text-align:center"><a class="mi-btn" href="?page=cases" target="_self">All case studies</a></div>',
                       c.footer()))
        return

    sections = []
    for title, key in (("Context", "context"), ("The challenge", "challenge"), ("What was done", "approach")):
        if item.get(key):
            sections.append(f'<h2>{title}</h2><p>{c.esc(item[key])}{c.sup(1)}</p>')
    seen_q, quotes = set(), []
    for r in item.get("results") or []:
        q = (r.get("quote") or "").strip()
        if q and q not in seen_q:
            seen_q.add(q)
            quotes.append(r)
    if quotes or item.get("outcome_quote"):
        block = "".join(f'<blockquote class="mi-quote">{c.esc(r["quote"])}<cite>Source {r.get("source_n") or 1}, '
                        f'{c.esc(item.get("publisher"))}</cite></blockquote>' for r in quotes)
        if not quotes:
            block = (f'<blockquote class="mi-quote">{c.esc(item["outcome_quote"])}'
                     f'<cite>Source 1, {c.esc(item.get("publisher"))}</cite></blockquote>')
        sections.append(f'<h2>Results, in the source\'s own words</h2>{block}')
    if item.get("lessons"):
        sections.append(f'<h2>Lessons</h2><p>{c.esc(item["lessons"])}{c.sup(1)}</p>')

    ev_key = item.get("evidence") or "other"
    corro = '<span class="mi-corro">Corroborated by a second source</span>' if item.get("corroborated") else ""
    byline = (f'<div class="mi-byline"><span>Source: <b>{c.esc(item.get("publisher"))}</b></span>'
              f'<span>{c.fmt_date(item.get("published_at"))}</span>{c.evidence_badge(item)}{corro}</div>')

    glance = ('<div class="mi-glance"><h3>At a glance</h3>'
              + c.fact("Organisation", item.get("organisation"))
              + c.fact("Partners", item.get("partners"))
              + c.fact("Country", c.country_name(item.get("country")))
              + c.fact("Asset", item.get("asset"))
              + c.fact("Technology", item.get("technologies"))
              + c.fact("Project year", item.get("project_year"))
              + c.fact("Published", c.fmt_date(item.get("published_at")))
              + c.fact("Evidence", c.EVIDENCE.get(ev_key, ("Other source",))[0])
              + '</div>')
    note = (f'<div class="mi-note"><b>How this was checked.</b> {c.EVIDENCE_EXPLAIN.get(ev_key, "")} '
            f'Every number on this page appears word for word in the source. '
            f'<a href="?page=method" target="_self"><u>Our method</u></a></div>')
    actions = (f'<div class="mi-actions"><a class="mi-btn" href="?page=generate&from={c.esc(item.get("slug"))}" target="_self">'
               f'Write an article from this</a>'
               f'<a class="mi-btn ghost" href="{c.esc(item.get("url"))}" target="_blank" rel="noopener">Read the original</a></div>')

    related = _related(item, items)
    rel_html = (f'<div class="mi-section">{c.section_head("Related case studies", "All case studies", "?page=cases")}'
                f'{c.grid(related)}</div>') if related else ""

    st.html(c.page(
        c.masthead("cases"),
        f'<div class="mi-crumbs"><a href="?" target="_self">Home</a> / '
        f'<a href="?page=cases" target="_self">Case studies</a> / {c.esc(c.country_name(item.get("country")) or "Railways")}</div>',
        '<div class="mi-article"><article>',
        f'<div class="mi-label">{c.esc(c.kicker(item))}</div>',
        f'<h1>{c.esc(item.get("title"))}</h1>',
        f'<div class="mi-standfirst">{c.esc(item.get("standfirst"))}</div>',
        byline,
        f'<figure class="mi-figure">{c.media(item.get("image"))}{c.credit(item.get("image"))}</figure>',
        c.result_tiles(item),
        f'<div class="mi-body">{"".join(sections)}</div>',
        c.sources_box(item),
        f'</article><aside class="mi-side">{glance}{note}{actions}</aside></div>',
        rel_html,
        c.footer(),
    ))
