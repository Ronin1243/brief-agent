"""ui/pages/brief.py - Today's brief (S18, split by topic in S18b).

The brief is long, so it is shown as one short overview page plus one page
per topic, the way a newspaper has sections:

    ?page=brief                 overview: At a glance + one card per topic
    ?page=brief&topic=<slug>    that topic's stories only, with its sources
    ?page=brief&topic=themes    Themes, thin coverage and what was left out

Nothing is generated here; the daily job wrote the brief, so pages open
instantly.
"""

from __future__ import annotations

import re

import streamlit as st

import sources
from ui import components as c

SPECIAL = {"at a glance", "themes", "thin coverage", "excluded"}
_HEADLINE = re.compile(r"^\*\*(.+?)\*\*\s*$")


def slug(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", (name or "").lower()).strip("-")


def split_sections(md: str) -> dict[str, str]:
    """'## Heading' -> text. The '# title' and date line are dropped."""
    sections, current, buf = {}, None, []
    for line in (md or "").splitlines():
        if line.startswith("## "):
            if current:
                sections[current] = "\n".join(buf).strip()
            current, buf = line[3:].strip(), []
        elif line.startswith("# "):
            continue
        elif current:
            buf.append(line)
    if current:
        sections[current] = "\n".join(buf).strip()
    return sections


def split_stories(text: str) -> list[str]:
    """One chunk per story: each starts at a bold headline line."""
    stories, buf = [], []
    for line in (text or "").splitlines():
        if _HEADLINE.match(line.strip()) and buf and any(_HEADLINE.match(b.strip()) for b in buf):
            stories.append("\n".join(buf).strip())
            buf = []
        buf.append(line)
    if "\n".join(buf).strip():
        stories.append("\n".join(buf).strip())
    return [s for s in stories if _HEADLINE.search(s.splitlines()[0].strip()) or len(stories) == 1]


def topics_in(sections: dict[str, str]) -> list[tuple[str, str]]:
    """The five topics in their usual order, then any extra the writer used."""
    found = {k: v for k, v in sections.items() if k.lower() not in SPECIAL}
    ordered = [(t, found.pop(t)) for t in sources.TOPICS if t in found]
    return ordered + list(found.items())


def _chips(sections: dict, current: str) -> str:
    chips = [c.chip("Overview", "?page=brief", on=current == "")]
    present = {name for name, _ in topics_in(sections)}
    for t in sources.TOPICS + [n for n in present if n not in sources.TOPICS]:
        if t in present:
            chips.append(c.chip(t, f"?page=brief&topic={slug(t)}", on=current == slug(t)))
        else:
            chips.append(c.chip(t, None, soon=True).replace('title="Coming soon"', 'title="Nothing new today"'))
    if any(k.lower() in ("themes", "thin coverage", "excluded") for k in sections):
        chips.append(c.chip("Themes & notes", "?page=brief&topic=themes", on=current == "themes"))
    return f'<div class="mi-chiprow mi-brief-tabs">{"".join(chips)}</div>'


def _header(brief: dict, title: str, standfirst: str) -> str:
    return (f'<div class="mi-label">Daily brief · {c.esc(c.fmt_date(brief.get("published_at")))}</div>'
            f'<h1>{c.esc(title)}</h1><div class="mi-standfirst">{standfirst}</div>')


def _sources_for(brief: dict, text: str) -> str:
    used = [s for s in brief.get("sources") or [] if s.get("url") and s["url"] in text]
    if not used:
        return ""
    rows = "".join(
        f'<li><a href="{c.esc(s["url"])}" target="_blank" rel="noopener">{c.esc(s.get("title"))}</a>'
        f'<div class="mi-meta">{c.esc(s.get("publisher"))} · {c.fmt_date(s.get("published_at"))}</div></li>'
        for s in used)
    return f'<div class="mi-sources"><h3>Sources</h3><ol>{rows}</ol></div>'


def _side(brief: dict) -> str:
    checked = ("Every link checked against the articles read" if brief.get("citations_ok")
               else "Some links could not be checked - read the originals before quoting")
    return ('<div class="mi-glance"><h3>About this brief</h3>'
            '<div class="mi-fact"><span>How it was made</span><b>Industry feeds and a web search are read '
            'every morning; the most relevant new items are summarised by AI, each with a link to the '
            'original.</b></div>'
            f'{c.fact("Articles read", str(len(brief.get("sources") or [])))}'
            f'{c.fact("Links", checked)}'
            f'{c.fact("Updated", c.fmt_date(brief.get("published_at")))}'
            '</div><div class="mi-actions"><a class="mi-btn ghost" href="?page=method" target="_self">'
            'How we verify</a></div>')


def _overview(brief: dict, sections: dict) -> str:
    glance = sections.get(next((k for k in sections if k.lower() == "at a glance"), ""), "")
    cards = []
    topics = dict(topics_in(sections))
    for t in sources.TOPICS + [n for n in topics if n not in sources.TOPICS]:
        stories = split_stories(topics[t]) if t in topics else []
        if stories:
            first = _HEADLINE.match(stories[0].splitlines()[0].strip())
            lead = first.group(1) if first else ""
            n = len(stories)
            cards.append(
                f'<a class="mi-topic-card" href="?page=brief&topic={slug(t)}" target="_self">'
                f'<span class="mi-topic-n">{n} {"story" if n == 1 else "stories"}</span>'
                f'<h3>{c.esc(t)}</h3><p>{c.esc(lead)}</p><span class="mi-topic-go">Read {t.split()[0].lower()} '
                f'news &rarr;</span></a>')
        else:
            cards.append(f'<div class="mi-topic-card empty"><span class="mi-topic-n">0 stories</span>'
                         f'<h3>{c.esc(t)}</h3><p>Nothing new worth reporting today.</p></div>')
    return (_header(brief, "Today's brief", "What changed in maintenance and asset management, "
                    "one topic at a time.")
            + (f'<div class="mi-glance-box"><h2>At a glance</h2>{c.md_to_html(glance)}</div>' if glance else "")
            + f'<div class="mi-topic-grid">{"".join(cards)}</div>')


def _story(text: str) -> str:
    """Headline, then 'Publisher | date' as a quiet line, then the story."""
    lines = [l for l in text.splitlines()]
    head = _HEADLINE.match(lines[0].strip()) if lines else None
    if not head:
        return f'<div class="mi-story">{c.md_to_html(text)}</div>'
    rest = lines[1:]
    while rest and not rest[0].strip():
        rest = rest[1:]
    meta = ""
    if rest and "|" in rest[0] and len(rest[0]) < 160:
        meta, rest = rest[0].strip(), rest[1:]
    return (f'<div class="mi-story"><h3>{c.esc(head.group(1))}</h3>'
            + (f'<div class="mi-story-meta">{c.esc(meta)}</div>' if meta else "")
            + f'{c.md_to_html(chr(10).join(rest))}</div>')


def _topic(brief: dict, name: str, text: str) -> str:
    stories = split_stories(text)
    cards = "".join(_story(s) for s in stories)
    n = len(stories)
    return (_header(brief, name, f'{n} {"story" if n == 1 else "stories"} today, each with a link to the original.')
            + f'<div class="mi-stories">{cards}</div>{_sources_for(brief, text)}')


def _notes(brief: dict, sections: dict) -> str:
    parts = []
    for key, title in (("themes", "Themes"), ("thin coverage", "Thin coverage"), ("excluded", "What we left out")):
        k = next((s for s in sections if s.lower() == key), None)
        if k and sections[k].strip():
            parts.append(f'<div class="mi-story"><h2>{title}</h2>{c.md_to_html(sections[k])}</div>')
    text = "\n".join(sections.get(s, "") for s in sections if s.lower() in ("themes", "thin coverage", "excluded"))
    return (_header(brief, "Themes & notes", "Patterns across sources, topics with little news, "
                    "and what was left out and why.")
            + f'<div class="mi-stories">{"".join(parts)}</div>{_sources_for(brief, text)}')


def render(brief: dict | None, params=None) -> None:
    if not brief:
        st.html(c.page(c.masthead("brief"),
                       c.empty("No brief yet", "The brief is written every morning at 06:00 and appears here."),
                       c.footer()))
        return
    params = params or {}
    sections = split_sections(brief.get("markdown"))
    want = params.get("topic") or ""
    topics = {slug(n): (n, t) for n, t in topics_in(sections)}
    if not sections:                         # an unexpected layout: show it whole rather than nothing
        body = _header(brief, "Today's brief", "") + f'<div class="mi-body">{c.md_to_html(brief.get("markdown"))}</div>'
        want = ""
    elif want == "themes":
        body = _notes(brief, sections)
    elif want in topics:
        body = _topic(brief, *topics[want])
    else:
        want, body = "", _overview(brief, sections)
    st.html(c.page(c.masthead("brief"), _chips(sections, want) if sections else "",
                   f'<div class="mi-article"><article>{body}</article>'
                   f'<aside class="mi-side">{_side(brief)}</aside></div>',
                   c.footer()))
