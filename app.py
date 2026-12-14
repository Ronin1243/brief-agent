"""
app.py - the public site (Phase 2).

Run:  streamlit run app.py
The Phase 1 dashboard is still available:  streamlit run dashboard.py

How a page is chosen: the address. Every link on the site is an ordinary
link with a query parameter, the way a real website has one address per
page, so any page can be shared:

    /                     home
    /?page=cases          case-study library, filters in the address
    /?case=<slug>         one case study
    /?page=news           news and project updates
    /?page=articles       approved AI articles and blog posts
    /?article=<slug>      one approved article
    /?page=newsletter     latest newsletter issue
    /?page=generate       Generate studio (drafts go to the editor)
    /?page=review         editor review (password)

Where content comes from: data/library.json + data/articles.json on this
computer if they exist, otherwise the "data" branch on GitHub (that is what
the deployed site uses). Nothing calls an AI while a visitor just reads.
"""

from __future__ import annotations

import os

import streamlit as st

st.set_page_config(page_title="Maintenance Intelligence", page_icon="🛤️",
                   layout="wide", initial_sidebar_state="collapsed")


def _load_secrets() -> None:
    """Streamlit Cloud keeps keys in st.secrets; the code reads os.environ."""
    try:
        for key in ("GEMINI_API_KEY", "TAVILY_API_KEY", "GROQ_API_KEY", "GEMINI_MODEL",
                    "LLM_PROVIDER", "GITHUB_TOKEN", "EDITOR_PASSWORD", "PEXELS_API_KEY"):
            if key in st.secrets and not os.getenv(key):
                os.environ[key] = str(st.secrets[key])
    except Exception:
        from dotenv import load_dotenv     # running locally: read .env
        load_dotenv()


_load_secrets()

import analyse  # noqa: E402  (after secrets, so it sees LLM_PROVIDER)
import library  # noqa: E402
from ui import components as c  # noqa: E402
from ui.pages import (article, articles, brief, case, cases,  # noqa: E402
                      generate_page, home, method, news, review)

analyse.PROVIDER = os.getenv("LLM_PROVIDER", "auto").lower()
_CSS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "ui", "styles.css")


@st.cache_data(ttl=600, show_spinner=False)
def _load_items() -> list[dict]:
    return library.load_site_items()


@st.cache_data(ttl=600, show_spinner=False)
def _load_brief() -> dict | None:
    return library.load_brief()


@st.cache_data(show_spinner=False)
def _css() -> str:
    with open(_CSS, encoding="utf-8") as fh:
        return fh.read()


st.html(f"<style>{_css()}</style>")
items = _load_items()
params = st.query_params
page = params.get("page", "home")

if params.get("case"):
    case.render(items, params.get("case"))
elif params.get("article"):
    article.render(items, params.get("article"))
elif page == "cases":
    cases.render(items, params)
elif page == "news":
    news.render(items)
elif page == "articles":
    articles.render(items)
elif page == "newsletter":
    articles.render_newsletter(items)
elif page == "generate":
    generate_page.render(items, params)
elif page == "brief":
    brief.render(_load_brief(), params)
elif page == "method":
    method.render(items)
elif page == "review":
    review.render(items)
elif page == "home":
    home.render(items)
else:
    active = page if page in {k for k, _, _ in c.NAV} else ""
    st.html(c.page(c.masthead(active),
                   c.empty("This page is being built", "It arrives in the next sprint."),
                   c.footer()))
