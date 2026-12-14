"""ui/pages/article.py - one AI-written piece, approved by the editor (S17)."""

from __future__ import annotations

import re

import streamlit as st

from ui import components as c


def render_body(item: dict) -> str:
    """The article itself; also used by the review page as its preview."""
    return (
        f'<div class="mi-label">{c.esc(c.kicker(item))}</div>'
        f'<h1>{c.esc(item.get("title"))}</h1>'
        f'<div class="mi-standfirst">{c.esc(re.sub(r"\s*\[\d+\]", "", item.get("standfirst") or ""))}</div>'
        f'{c.ai_byline(item)}'
        f'<figure class="mi-figure">{c.media(item.get("image"))}{c.credit(item.get("image"))}</figure>'
        f'<div class="mi-body">{c.md_to_html(item.get("body"))}</div>'
        f'{c.sources_box(item)}'
    )


def render(items: list[dict], slug: str) -> None:
    item = next((i for i in items if i.get("slug") == slug and i.get("status") == "published"
                 and i.get("type") in ("ai_article", "blog", "newsletter")), None)
    if not item:
        st.html(c.page(c.masthead("articles"), c.empty("Article not found", "It may not be published yet."),
                       c.footer()))
        return
    based_on = [i for i in items if i.get("type") == "case_study"
                and i.get("slug") in {s.get("slug") for s in item.get("sources") or []}]
    side = ('<div class="mi-glance"><h3>About this article</h3>'
            '<div class="mi-fact"><span>How it was made</span><b>Written with AI from the sources listed, '
            'every fact cited, then checked and approved by an IMA editor.</b></div>'
            f'{c.fact("Sources", str(len(item.get("sources") or [])))}'
            f'{c.fact("Approved by", item.get("approved_by"))}'
            '</div>'
            '<div class="mi-actions"><a class="mi-btn ghost" href="?page=method" target="_self">How we verify</a></div>')
    st.html(c.page(
        c.masthead("newsletter" if item.get("type") == "newsletter" else "articles"),
        f'<div class="mi-crumbs"><a href="?" target="_self">Home</a> / '
        f'<a href="?page=articles" target="_self">Articles</a></div>',
        f'<div class="mi-article"><article>{render_body(item)}</article><aside class="mi-side">{side}</aside></div>',
        (f'<div class="mi-section">{c.section_head("Based on these case studies")}{c.grid(based_on[:3])}</div>'
         if based_on else ""),
        c.footer(),
    ))
