"""ui/pages/method.py - How we verify (S18). Plain English, no jargon."""

from __future__ import annotations

import os

import streamlit as st

import sources
from ui import components as c


def _evidence_table() -> str:
    rows = "".join(
        f'<tr><td><span class="mi-badge mi-ev-{c.esc(k)}">{c.esc(label)}</span></td>'
        f'<td>{c.esc(c.EVIDENCE_EXPLAIN.get(k, ""))}</td></tr>'
        for k, (label, _rank) in sorted(sources.EVIDENCE_LABELS.items(), key=lambda kv: kv[1][1]))
    return f'<table class="mi-table"><tbody>{rows}</tbody></table>'


def _step(n: int, title: str, text: str) -> str:
    return (f'<div class="mi-step"><div class="mi-step-n">{n}</div>'
            f'<div><h3>{c.esc(title)}</h3><p>{text}</p></div></div>')


def render(items: list[dict]) -> None:
    cases = [i for i in items if i.get("type") == "case_study"]
    contact = os.getenv("CORRECTIONS_EMAIL")
    correction = (f'Write to <a href="mailto:{c.esc(contact)}">{c.esc(contact)}</a>' if contact
                  else "Contact the editorial team")
    steps = "".join([
        _step(1, "We search known sources",
              "Every day we search railway operators, EU research programmes, trade press, industry bodies, "
              "consultancies and suppliers for maintenance projects with a reported outcome."),
        _step(2, "We keep only real case studies",
              "A page counts as a case study only if it names the organisation, says what was done, and "
              "reports a result. Opinion pieces, product pages and reports without an outcome are left out."),
        _step(3, "Every number is checked against the source",
              "AI reads the page and lists the results. A computer program then looks for each number and "
              "quote in the page's own text. Anything it cannot find is removed, never shown."),
        _step(4, "We label who is speaking",
              "Each case study carries a label showing who published it, so you can judge the claim. "
              "A supplier describing its own project is useful, but it is not the same as independent proof."),
        _step(5, "Every page links to its source",
              "Each case study links to the original page, with its publication date and the date we read it."),
        _step(6, "AI-written articles are approved by a person",
              "Articles, blog posts and newsletters are drafted by AI only from case studies already in "
              "the library. Every fact carries a numbered citation; a program flags any number not found in "
              "the sources. Nothing is published until an editor has read it and approved it with their "
              "initials, which are shown on the article."),
    ])
    figures = (f'<div class="mi-glance"><h3>The library today</h3>'
               f'{c.fact("Case studies", str(len(cases)))}'
               f'{c.fact("Countries", str(len({i.get("country") for i in cases if i.get("country")})))}'
               f'{c.fact("Updated", "Every morning at 06:00")}'
               '</div>')
    st.html(c.page(
        c.masthead("method"),
        '<div class="mi-article"><article>'
        '<div class="mi-label">Our method</div><h1>How we verify</h1>'
        '<div class="mi-standfirst">What we publish, where it comes from, and what we check before you see it.'
        '</div>'
        f'<div class="mi-steps">{steps}</div>'
        '<h2 class="mi-h2">Evidence labels</h2>'
        '<p class="mi-p">Ordered from the strongest evidence to the weakest. Case studies are ranked by this '
        'label, by how many results we could confirm, and by how recent they are.</p>'
        f'{_evidence_table()}'
        '<h2 class="mi-h2">What we do not do</h2>'
        '<ul class="mi-ul"><li>We do not invent or estimate numbers. If the source gives no figure, we say so.</li>'
        '<li>We do not guess dates. An item without a stated date is shown as "date not stated".</li>'
        '<li>We do not use a source website\'s own images in our articles; we use licensed photos, credited.</li></ul>'
        '<h2 class="mi-h2">Corrections</h2>'
        f'<p class="mi-p">Found an error? {correction} with the page address and we will correct it and '
        'note the change.</p>'
        f'</article><aside class="mi-side">{figures}</aside></div>',
        c.footer(),
    ))
