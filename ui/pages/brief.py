"""ui/pages/brief.py - Today's brief (S18).

The Phase 1 brief, written by the daily job and published to the data
branch. Nothing is generated when a visitor opens this page, so it opens
instantly.
"""

from __future__ import annotations

import streamlit as st

from ui import components as c


def _sources(brief: dict) -> str:
    rows = "".join(
        f'<li><a href="{c.esc(s.get("url"))}" target="_blank" rel="noopener">{c.esc(s.get("title"))}</a>'
        f'<div class="mi-meta">{c.esc(s.get("publisher"))} · {c.fmt_date(s.get("published_at"))}</div></li>'
        for s in brief.get("sources") or [] if s.get("url"))
    return f'<div class="mi-sources"><h3>Sources</h3><ol>{rows}</ol></div>' if rows else ""


def render(brief: dict | None) -> None:
    if not brief:
        st.html(c.page(c.masthead("brief"),
                       c.empty("No brief yet", "The brief is written every morning at 06:00 and appears here."),
                       c.footer()))
        return
    checked = ("Every link checked against the articles read" if brief.get("citations_ok")
               else "Some links could not be checked - read the originals before quoting")
    side = ('<div class="mi-glance"><h3>About this brief</h3>'
            '<div class="mi-fact"><span>How it was made</span><b>Industry feeds and a web search are read '
            'every morning; the most relevant new items are summarised by AI, each with a link to the original.'
            '</b></div>'
            f'{c.fact("Articles read", str(len(brief.get("sources") or [])))}'
            f'{c.fact("Links", checked)}'
            f'{c.fact("Updated", c.fmt_date(brief.get("published_at")))}'
            '</div>'
            '<div class="mi-actions"><a class="mi-btn ghost" href="?page=method" target="_self">How we verify</a>'
            '<a class="mi-btn" href="?page=cases" target="_self">Browse case studies</a></div>')
    article = (f'<div class="mi-label">Daily brief · {c.esc(c.fmt_date(brief.get("published_at")))}</div>'
               '<h1>Today\'s brief</h1>'
               '<div class="mi-standfirst">What changed in maintenance and asset management since yesterday, '
               'with a link to every original.</div>'
               f'<div class="mi-body mi-brief">{c.md_to_html(brief.get("markdown"))}</div>'
               f'{_sources(brief)}')
    st.html(c.page(c.masthead("brief"),
                   f'<div class="mi-article"><article>{article}</article><aside class="mi-side">{side}</aside></div>',
                   c.footer()))
