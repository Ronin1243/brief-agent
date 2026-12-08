"""
app.py - the dashboard.

Run:  streamlit run app.py

THE ONE THING TO UNDERSTAND ABOUT STREAMLIT

This whole file re-executes from the top every time anyone clicks
anything. There is no event handler that runs in isolation. So:

  - Anything expensive must sit INSIDE a button's `if`, or it runs on
    every click and spends API credits doing it.
  - Anything that must survive a click lives in st.session_state, which
    is the only thing that persists across re-runs.

Once that clicks, the rest of Streamlit is obvious.
"""

from __future__ import annotations

import os
from datetime import datetime

import streamlit as st

import analyse
import collect
import process
import sources
import store

st.set_page_config(
    page_title="IMA Intelligence Briefing Agent",
    page_icon="📋",
    layout="wide",
)


# ----------------------------------------------------------------------
# Secrets: .env locally, st.secrets on Streamlit Cloud.
# Handled here so the same code runs in both places (needed for S10).
# ----------------------------------------------------------------------
def _load_secrets() -> None:
    try:
        for key in ("GEMINI_API_KEY", "TAVILY_API_KEY", "GROQ_API_KEY",
                    "GEMINI_MODEL", "LLM_PROVIDER"):
            if key in st.secrets and not os.getenv(key):
                os.environ[key] = str(st.secrets[key])
    except Exception:
        pass  # no secrets.toml - running locally off .env, which is fine


_load_secrets()
# analyse read LLM_PROVIDER when it was imported above, before the secrets
# were loaded. Re-read it now so the Streamlit secret takes effect.
analyse.PROVIDER = os.getenv("LLM_PROVIDER", "auto").lower()


# ----------------------------------------------------------------------
# State. Everything here survives a re-run; everything else does not.
# ----------------------------------------------------------------------
for key, default in [
    ("records", None), ("brief", None), ("newsletter", None),
    ("article", None), ("meta", {}), ("error", None),
]:
    st.session_state.setdefault(key, default)


def run_pipeline(window_days: int, per_topic: int,
                 dry_run: bool, drafts: bool) -> None:
    """The whole job. Called only from inside the button."""
    st.session_state.error = None
    try:
        with st.status("Researching...", expanded=True) as status:
            st.write("Reading industry feeds and searching the web...")
            raw = collect.collect_all(window_days=window_days)
            st.write(f"Collected {len(raw)} articles")

            st.write("Removing duplicates and anything already published...")
            seen = store.load_seen()
            fresh, pstats = process.process(raw, seen)
            st.write(f"{pstats['fresh']} new "
                     f"({pstats['url_dupes'] + pstats['title_dupes'] + pstats.get('near_dupes', 0)} "
                     f"duplicates, {pstats['already_published']} seen before)")

            st.write("Filtering and ranking...")
            selected, fstats = process.filter_and_rank(
                fresh, window_days=window_days, per_topic=per_topic)
            st.write(f"{len(selected)} selected for the brief")

            if not selected:
                status.update(label="Nothing new to report", state="complete")
                st.session_state.records = []
                st.session_state.error = (
                    "No new articles in this window. Everything found has "
                    "already been published in an earlier brief."
                )
                return

            st.write("Writing the brief...")
            brief_raw, model = analyse.generate_brief(selected)
            meta = {"brief_model": model, "stats": fstats, "pstats": pstats}

            if drafts:
                st.write("Writing the newsletter...")
                news_raw, m2 = analyse.generate_newsletter(brief_raw)
                st.write("Writing the article...")
                art_raw, m3 = analyse.generate_article(brief_raw)
                meta["newsletter_model"] = m2
                meta["article_model"] = m3
            else:
                news_raw = art_raw = None

            brief, _ = analyse.inject_sources(brief_raw, selected)
            st.session_state.brief = brief
            if drafts:
                st.session_state.newsletter = analyse.inject_sources(news_raw, selected)[0]
                st.session_state.article = analyse.inject_sources(art_raw, selected)[0]
            else:
                st.session_state.newsletter = None
                st.session_state.article = None

            check = analyse.verify_citations(
                "\n".join(x for x in [brief, st.session_state.newsletter,
                                      st.session_state.article] if x),
                selected)
            meta["citations"] = check
            meta["generated_at"] = datetime.now()

            # Archive every run. Without this, closing the browser loses
            # the brief - the CLI saved to output/ and the dashboard did not.
            try:
                os.makedirs("output", exist_ok=True)
                stamp = datetime.now().strftime("%Y-%m-%d_%H%M")
                saved = []
                for name, text in [("brief", brief),
                                   ("newsletter", st.session_state.newsletter),
                                   ("article", st.session_state.article)]:
                    if text:
                        path = os.path.join("output", f"{name}_{stamp}.md")
                        with open(path, "w", encoding="utf-8") as fh:
                            fh.write(text)
                        saved.append(path)
                meta["saved"] = saved
            except OSError as e:
                # A read-only filesystem (Streamlit Cloud) must not kill
                # a run that otherwise worked. Downloads still work.
                meta["saved"] = []
                meta["save_error"] = str(e)

            st.session_state.records = selected
            st.session_state.meta = meta

            if not dry_run:
                added = store.save_seen(
                    seen, [r["url_canonical"] for r in selected])
                meta["remembered"] = added

            status.update(label="Done", state="complete", expanded=False)

    except Exception as e:  # noqa: BLE001 - the UI must never show a traceback
        st.session_state.error = f"{type(e).__name__}: {e}"


# ----------------------------------------------------------------------
# Sidebar
# ----------------------------------------------------------------------
with st.sidebar:
    st.header("Settings")

    window = st.select_slider(
        "Look back",
        options=[3, 7, 14, 30],
        value=7,
        format_func=lambda d: f"{d} days",
        help="Specialist topics are quiet some days. Widen this if a run "
             "comes back thin.",
    )

    per_topic = st.slider("Max items per topic", 2, 10, 6)

    drafts = st.checkbox(
        "Also write newsletter and article", value=True,
        help="Two extra AI calls. Turn off for a faster brief-only run.")

    dry_run = st.checkbox(
        "Test mode", value=True,
        help="Leave on while testing. Articles stay available for the next "
             "run instead of being marked as published.")

    st.divider()
    st.caption("**Topics**")
    for t in sources.TOPICS:
        st.caption(f"· {t}")

    st.divider()
    st.caption(store.stats())


# ----------------------------------------------------------------------
# Main
# ----------------------------------------------------------------------
st.title("IMA Intelligence Briefing Agent")
st.caption(
    "Researches physical asset management, facilities management, "
    "maintenance, reliability and operations across industry publications "
    "and the web, then drafts a daily brief, a member newsletter and an "
    "article. Every claim keeps its source. Nothing publishes automatically."
)

if st.button("Generate Daily Intelligence Brief", type="primary",
             use_container_width=True):
    run_pipeline(window, per_topic, dry_run, drafts)

if st.session_state.error:
    st.warning(st.session_state.error)

if st.session_state.brief:
    meta = st.session_state.meta
    records = st.session_state.records or []

    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Articles in brief", len(records))
    c2.metric("Sources", len({r.get("publisher") for r in records}))
    cites = meta.get("citations", {})
    c3.metric("Links", cites.get("urls_in_brief", 0),
              "all traceable" if cites.get("ok") else "CHECK",
              delta_color="normal" if cites.get("ok") else "inverse")
    c4.metric("Written by", (meta.get("brief_model", "") or "").split("/")[-1])

    notes = []
    if meta.get("remembered"):
        notes.append(f"{meta['remembered']} articles marked as published")
    else:
        notes.append("Test mode - nothing marked as published")
    if meta.get("saved"):
        notes.append(f"{len(meta['saved'])} file(s) saved to output/")
    elif meta.get("save_error"):
        notes.append("could not write to output/ - use the download buttons")
    st.caption(" · ".join(notes))

    tabs = st.tabs(["Daily Brief", "Newsletter Draft", "Article Draft",
                    "Research Findings"])

    with tabs[0]:
        st.markdown(st.session_state.brief)

    with tabs[1]:
        if st.session_state.newsletter:
            st.markdown(st.session_state.newsletter)
        else:
            st.info("Not generated. Tick 'Also write newsletter and article'.")

    with tabs[2]:
        if st.session_state.article:
            st.markdown(st.session_state.article)
        else:
            st.info("Not generated. Tick 'Also write newsletter and article'.")

    with tabs[3]:
        st.caption(
            "What the AI was given, and why each item ranked where it did. "
            "Nothing here was chosen by a model."
        )
        for topic in sources.TOPICS:
            group = [r for r in records if r.get("topic") == topic]
            if not group:
                continue
            st.subheader(topic)
            for r in group:
                date = r.get("published_at") or "date not stated"
                vendor = " · vendor announcement" if r.get("is_vendor_announcement") else ""
                with st.expander(f"{r['score']:.2f} — {r['title'][:90]}"):
                    st.write(f"**{r.get('publisher')}** · {date}{vendor}")
                    if r.get("summary"):
                        st.write(r["summary"][:400])
                    else:
                        st.caption("No description supplied by this feed.")
                    st.caption(f"Why it ranked here: {r.get('score_reason')}")
                    # Truncated so a 300-character Google News redirect
                    # cannot blow out the layout.
                    url = r.get("url", "")
                    st.markdown(f"[Open source]({url})"
                                f" · `{url[:60]}{'...' if len(url) > 60 else ''}`")

    st.divider()
    stamp = (meta.get("generated_at") or datetime.now()).strftime("%Y-%m-%d_%H%M")
    d1, d2, d3 = st.columns(3)
    d1.download_button("Download brief", st.session_state.brief,
                       f"ima_brief_{stamp}.md", "text/markdown",
                       use_container_width=True)
    if st.session_state.newsletter:
        d2.download_button("Download newsletter", st.session_state.newsletter,
                           f"ima_newsletter_{stamp}.md", "text/markdown",
                           use_container_width=True)
    if st.session_state.article:
        d3.download_button("Download article", st.session_state.article,
                           f"ima_article_{stamp}.md", "text/markdown",
                           use_container_width=True)

elif not st.session_state.error:
    st.info("Press **Generate Daily Intelligence Brief** to start a research run. "
            "It takes under a minute.")
