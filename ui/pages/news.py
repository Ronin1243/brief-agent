"""ui/pages/news.py - project updates and news, newest first (S16).

News items open the original article: we summarise and link, never copy.
"""

from __future__ import annotations

import streamlit as st

from ui import components as c


def render(items: list[dict]) -> None:
    news = sorted([i for i in items if i.get("type") == "news" and i.get("status") == "published"
                   and i.get("region") in ("europe", None)],
                  key=lambda i: i.get("published_at") or "", reverse=True)
    if not news:
        st.html(c.page(c.masthead("news"), c.empty("No news yet", "The daily job adds news every morning."), c.footer()))
        return
    lead, rest = news[0], news[1:]
    st.html(c.page(
        c.masthead("news"),
        '<h1 class="mi-sentence">News and project updates from European railways</h1>',
        c.grid(news[:3]),
        (f'<div class="mi-section">{c.section_head("More updates")}{c.row_list(rest[2:])}</div>') if len(rest) > 2 else "",
        c.footer(),
    ))
