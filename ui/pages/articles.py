"""ui/pages/articles.py - approved AI articles and blog posts; newsletter issues."""

from __future__ import annotations

import streamlit as st

from ui import components as c


def _published(items, types):
    return sorted([i for i in items if i.get("type") in types and i.get("status") == "published"],
                  key=lambda i: i.get("published_at") or "", reverse=True)


def render(items: list[dict]) -> None:
    arts = _published(items, ("ai_article", "blog"))
    body = c.grid(arts) if arts else c.empty("No articles yet",
                                             "Drafts appear here once an editor approves them.")
    st.html(c.page(c.masthead("articles"), '<h1 class="mi-sentence">Articles and blog</h1>', body, c.footer()))


def render_newsletter(items: list[dict]) -> None:
    issues = _published(items, ("newsletter",))
    if not issues:
        st.html(c.page(c.masthead("newsletter"),
                       c.empty("No newsletter issue yet", "The first issue appears once an editor approves it."),
                       c.footer()))
        return
    from ui.pages.article import render_body
    latest, older = issues[0], issues[1:]
    st.html(c.page(
        c.masthead("newsletter"),
        f'<div class="mi-article"><article>{render_body(latest)}</article>'
        f'<aside class="mi-side"><div class="mi-glance"><h3>Past issues</h3>'
        + ("".join(f'<div class="mi-fact"><a href="?article={c.esc(i.get("slug"))}" target="_self">'
                   f'<b>{c.esc(i.get("title"))}</b></a><span>{c.fmt_date(i.get("published_at"))}</span></div>'
                   for i in older[:8]) or '<div class="mi-fact"><b>This is the first issue.</b></div>')
        + '</div></aside></div>',
        c.footer(),
    ))
