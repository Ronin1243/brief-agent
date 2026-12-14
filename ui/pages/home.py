"""ui/pages/home.py - the front page, laid out like a trade magazine."""

from __future__ import annotations

import streamlit as st

from ui import components as c


def _newest(items: list[dict]) -> list[dict]:
    return sorted(items, key=lambda i: i.get("published_at") or "", reverse=True)


def render(items: list[dict]) -> None:
    published = [i for i in items if i.get("status") == "published"]
    cases = sorted([i for i in published if i.get("type") == "case_study"],
                   key=lambda i: i.get("score") or 0, reverse=True)
    europe = [i for i in cases if i.get("region") == "europe"]
    updates = _newest([i for i in published if i.get("type") == "news"])
    arts = _newest([i for i in published if i.get("type") in ("ai_article", "blog")])

    if not cases:
        st.html(c.page(c.masthead("home"),
                       c.empty("The library is being built",
                               "Run python casestudy.py and python images.py, then refresh."),
                       c.footer()))
        return

    lead = (europe or cases)[0]
    rest = [i for i in (europe or cases) if i is not lead]
    with_numbers = [i for i in rest if i.get("results")]

    st.html(c.page(
        c.masthead("home"),
        c.hero(lead),
        f'<div class="mi-section">{c.section_head("Results at a glance", "All case studies", "?page=cases")}'
        f'{c.numbers_strip(with_numbers)}</div>',
        f'<div class="mi-section">{c.section_head("Latest case studies", "See all", "?page=cases")}'
        f'{c.grid(_newest(rest)[:6])}</div>',
        f'<div class="mi-section">{c.explore_band(sum(1 for i in europe if i.get("year") == 2026))}</div>',
        (f'<div class="mi-section">{c.section_head("Latest articles", "All articles", "?page=articles")}'
         f'{c.grid(arts[:3])}</div>') if arts else "",
        (f'<div class="mi-section">{c.section_head("Project updates", "All news", "?page=news")}'
         f'{c.row_list(updates[:6])}</div>') if updates else "",
        f'<div class="mi-section">{c.newsletter_band()}</div>',
        c.footer(),
    ))
