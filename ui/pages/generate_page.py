"""ui/pages/generate_page.py - the Generate studio (S17).

Pick a format and some library items; the AI drafts with numbered
citations; Python checks the draft; "Send to editor" puts it in the review
queue. Nothing here publishes anything.
"""

from __future__ import annotations

import streamlit as st

import generate
import library
from ui import components as c
from ui.pages.article import render_body


def _checks_html(checks: dict) -> str:
    rows = [
        ("Citations in the text", str(checks.get("citations", 0)), checks.get("citations", 0) > 0),
        ("Citations pointing at a source that doesn't exist",
         ", ".join(map(str, checks.get("invalid_refs") or [])) or "none", not checks.get("invalid_refs")),
        ("Numbers not found in the evidence",
         ", ".join(checks.get("unknown_numbers") or []) or "none", not checks.get("unknown_numbers")),
        ("Paragraphs without a citation", str(checks.get("uncited_paragraphs", 0)),
         checks.get("uncited_paragraphs", 0) == 0),
    ]
    cells = "".join(
        f'<div class="mi-check {"ok" if good else "warn"}"><span>{c.esc(label)}</span><b>{c.esc(val)}</b></div>'
        for label, val, good in rows)
    return f'<div class="mi-checks">{cells}</div>'


def render(items: list[dict], params) -> None:
    st.html(c.page(c.masthead(""), '<h1 class="mi-sentence">Generate an article, blog post or newsletter</h1>'
                   '<p class="mi-lead">Choose a format and the case studies to write from. The draft cites '
                   'every fact, is checked automatically, and goes to an editor before anything is published.</p>'))
    cases = sorted([i for i in items if i.get("type") == "case_study" and i.get("status") == "published"
                    and i.get("region") == "europe"], key=lambda i: i.get("score") or 0, reverse=True)
    by_slug = {i["slug"]: i for i in cases}
    preselect = [params.get("from")] if params.get("from") in by_slug else []

    with st.container(border=True):
        fmt = st.selectbox("Format", list(generate.FORMATS),
                           index=list(generate.FORMATS).index("digest" if preselect else "article"),
                           format_func=lambda k: generate.FORMATS[k]["label"])
        spec = generate.FORMATS[fmt]
        chosen = st.multiselect(("Case study to write from" if spec['max'] == 1 else f"Case studies to write from (choose {spec['min']} to {spec['max']})"),
                                list(by_slug), default=preselect,
                                format_func=lambda s: f"{by_slug[s].get('organisation')}: {by_slug[s].get('title')}")
        go = st.button("Write draft", type="primary", use_container_width=True)

    if go:
        with st.spinner("Writing - usually 15-40 seconds..."):
            draft, msg = generate.generate(fmt, [by_slug[s] for s in chosen])
        st.session_state["gen_draft"], st.session_state["gen_msg"] = draft, msg

    draft = st.session_state.get("gen_draft")
    msg = st.session_state.get("gen_msg")
    if msg and not draft:
        st.error(msg)
    if not draft:
        return

    st.html(c.page(f'<div class="mi-section">{c.section_head("Automatic checks")}'
                   f'{_checks_html(draft["checks"])}<p class="mi-check-msg">{c.esc(msg)}</p></div>',
                   f'<div class="mi-section">{c.section_head("Preview")}'
                   f'<div class="mi-article"><article>{render_body(draft)}</article><aside></aside></div></div>'))
    col1, col2 = st.columns(2)
    if col1.button("Send to editor", type="primary", use_container_width=True):
        draft = dict(draft, status="in_review")
        arts = library.load_articles()
        arts = [a for a in arts if a.get("slug") != draft["slug"]] + [draft]
        ok, note = library.save_articles(arts, f"draft: {draft['title'][:60]}")
        if ok:
            st.session_state.pop("gen_draft", None)
            st.success("Sent to the editor's review queue.")
        else:
            st.error(note)
    if col2.button("Discard draft", use_container_width=True):
        st.session_state.pop("gen_draft", None)
        st.session_state.pop("gen_msg", None)
        st.rerun()
