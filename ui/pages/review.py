"""ui/pages/review.py - the editor's queue (S17).

Password-protected. The editor reads each draft next to its automatic
checks, can change any text or the picture, then approves or rejects.
Approve is the ONLY way an AI-written piece becomes public.
"""

from __future__ import annotations

import os
from datetime import date

import streamlit as st

import generate
import library
from ui import components as c
from ui.pages.article import render_body
from ui.pages.generate_page import _checks_html


def _login() -> bool:
    if st.session_state.get("editor_ok"):
        return True
    expected = os.getenv("EDITOR_PASSWORD")
    if not expected:
        st.warning("Set EDITOR_PASSWORD in .env (or Streamlit secrets) to use the review page.")
        return False
    with st.container(border=True):
        pw = st.text_input("Editor password", type="password")
        if st.button("Sign in", type="primary"):
            if pw == expected:
                st.session_state["editor_ok"] = True
                st.rerun()
            st.error("Wrong password.")
    return False


def _save(arts: list[dict], message: str) -> None:
    ok, note = library.save_articles(arts, message)
    st.cache_data.clear()                     # the site shows the change at once
    (st.success if ok else st.error)(note)


def render(_items: list[dict]) -> None:
    st.html(c.page(c.masthead(""), '<h1 class="mi-sentence">Editor review</h1>'
                   '<p class="mi-lead">Nothing AI-written is public until it is approved here.</p>'))
    if not _login():
        return
    if st.button("Refresh now", help="Show the newest library, brief and articles without waiting"):
        st.cache_data.clear()
        st.rerun()
    arts = library.load_articles()
    queue = sorted([a for a in arts if a.get("status") == "in_review"],
                   key=lambda a: a.get("created_at") or "", reverse=True)
    if not queue:
        st.info("The review queue is empty. Drafts sent from Generate appear here.")

    for a in queue:
        with st.expander(f"{generate.FORMATS.get(a.get('format'), {}).get('label', 'Draft')}: {a.get('title')}",
                         expanded=len(queue) == 1):
            st.html(c.page(_checks_html(a.get("checks") or {})))
            title = st.text_input("Headline", a.get("title", ""), key=f"t-{a['slug']}")
            stand = st.text_area("Standfirst", a.get("standfirst", ""), height=80, key=f"s-{a['slug']}")
            body = st.text_area("Text (Markdown; keep the [n] citations)", a.get("body", ""), height=360,
                                key=f"b-{a['slug']}")
            options = [a.get("image") or {}] + list((a.get("image") or {}).get("alternatives") or [])
            options = [o for o in options if o.get("url")]
            pick = 0
            if options:
                cols = st.columns(len(options))
                for n, (col, o) in enumerate(zip(cols, options)):
                    col.image(o["url"], caption=o.get("credit"), use_container_width=True)
                pick = st.radio("Picture", list(range(len(options))), horizontal=True,
                                format_func=lambda n: f"Option {n + 1}", key=f"p-{a['slug']}")
            initials = st.text_input("Your initials", key=f"i-{a['slug']}", max_chars=6)

            edited = dict(a, title=title, standfirst=stand, body=body)
            if options:
                chosen = dict(options[pick])
                chosen["alternatives"] = [o for n, o in enumerate(options) if n != pick]
                edited["image"] = chosen
            evidence = "\n".join(f"{s.get('title')}" for s in a.get("sources") or [])
            # Re-check citations after the editor's changes; numbers were
            # checked against the full evidence when the draft was made.
            recheck = generate.check_draft(body, title, len(a.get("sources") or []), evidence)
            edited["checks"] = dict(a.get("checks") or {}, invalid_refs=recheck["invalid_refs"],
                                    citations=recheck["citations"],
                                    uncited_paragraphs=recheck["uncited_paragraphs"])

            with st.container(border=True):
                st.html(c.page(f'<div class="mi-article"><article>{render_body(edited)}</article><aside></aside></div>'))

            col1, col2, col3 = st.columns([1, 1, 2])
            if col1.button("Approve and publish", type="primary", key=f"ok-{a['slug']}"):
                if recheck["invalid_refs"]:
                    st.error(f"Fix the citations first: {recheck['invalid_refs']} point at no source.")
                elif not initials.strip():
                    st.error("Add your initials so readers can see who approved it.")
                else:
                    edited.update(status="published", published_at=date.today().isoformat(),
                                  approved_by=initials.strip().upper())
                    _save([edited if x.get("slug") == a["slug"] else x for x in arts],
                          f"approved: {title[:60]}")
                    st.markdown(f"[Open the published page](?article={a['slug']})")
            note = col3.text_input("Reason (for reject)", key=f"r-{a['slug']}")
            if col2.button("Reject", key=f"no-{a['slug']}"):
                _save([dict(x, status="rejected", reject_note=note) if x.get("slug") == a["slug"] else x
                       for x in arts], f"rejected: {title[:60]}")

    published = [a for a in arts if a.get("status") == "published"]
    if published:
        st.html(c.page(f'<div class="mi-section">{c.section_head("Published")}</div>'))
        for a in published:
            col1, col2 = st.columns([4, 1])
            col1.markdown(f"[{a.get('title')}](?article={a.get('slug')}) · {a.get('published_at')}")
            if col2.button("Unpublish", key=f"un-{a['slug']}"):
                _save([dict(x, status="in_review") if x.get("slug") == a["slug"] else x for x in arts],
                      f"unpublished: {a.get('title', '')[:60]}")
                st.rerun()
