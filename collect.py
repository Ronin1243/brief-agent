"""
collect.py - fetch articles and turn them into research records.

This file owns ONE job: get things from the outside world into the exact
record shape the rest of the pipeline expects. Nothing here decides what
is relevant or good - that is S4's job.

S1 builds the RSS half. S2 adds Tavily to the same shape.
"""

from __future__ import annotations

import html
import re
from datetime import datetime, timedelta, timezone

import feedparser
import requests
from urllib.parse import urlparse

import sources

# Some publishers block requests that look automated. A normal browser
# User-Agent is enough; we are reading a feed they publish for reading.
# Some publishers sit behind bot filters. A bare python-requests UA gets a
# 403 from several of them. Sending what a browser sends - a real UA plus
# the Accept headers that normally accompany it - gets past the simpler
# rules. It does not defeat serious protection, and we do not try to:
# a publisher who does not want to serve us a feed is entitled to that.
HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
    ),
    "Accept": "application/rss+xml, application/xml, text/xml;q=0.9, */*;q=0.8",
    "Accept-Language": "en-US,en;q=0.9",
    "Cache-Control": "no-cache",
}

TIMEOUT = 15  # seconds. A slow feed must not stall the whole run.

_TAG_RE = re.compile(r"<[^>]+>")


def strip_html(text: str | None) -> str:
    """Feed summaries arrive as HTML. We want plain text."""
    if not text:
        return ""
    return html.unescape(_TAG_RE.sub("", text)).strip()


def blank_record() -> dict:
    """The one shape every module in this project reads and writes.

    Keeping this in a single function means a change here propagates
    everywhere, and nothing silently invents its own field names.
    """
    return {
        "topic": None,          # which of the five areas - assigned in S4
        "title": None,
        "url": None,            # the ORIGINAL article URL
        "publisher": None,
        "published_at": None,   # ISO date string, or None. Never guessed.
        "event_date": None,     # when the thing happened, if ever known
        "summary": "",
        "source_type": None,    # association | industry_pub | aggregator | ...
        "origin": None,         # rss | tavily
        "retrieved_at": None,
        "provider_score": None,  # Tavily's own relevance number; None for RSS
        "score": 0.0,            # OUR score, computed in S4
        "score_reason": "",
    }


def _parse_date(entry) -> str | None:
    """Return an ISO date, or None.

    feedparser hands back a parsed time tuple when it can read the date.
    If it cannot, we return None and leave it None. We never substitute
    today's date, and we never fall back to the event date - those are
    different things and the brief has to be able to tell them apart.
    """
    for field in ("published_parsed", "updated_parsed"):
        value = getattr(entry, field, None)
        if value:
            try:
                return datetime(*value[:6], tzinfo=timezone.utc).date().isoformat()
            except (TypeError, ValueError):
                continue
    return None


def fetch_feed(url: str, publisher: str, source_type: str,
               topic: str | None = None, window_days: int = 7) -> list[dict]:
    """Read one feed and return records. Never raises - a dead feed
    must not take the run down with it."""
    try:
        response = requests.get(url, headers=HEADERS, timeout=TIMEOUT)
        response.raise_for_status()
    except requests.RequestException as e:
        print(f"   [skip] {publisher}: {type(e).__name__}")
        return []

    parsed = feedparser.parse(response.content)
    if not parsed.entries:
        print(f"   [empty] {publisher}: no entries")
        return []

    cutoff = (datetime.now(timezone.utc) - timedelta(days=window_days)).date().isoformat()
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")

    records, skipped_old = [], 0
    for entry in parsed.entries:
        link = entry.get("link")
        title = strip_html(entry.get("title"))
        if not link or not title:
            continue

        published = _parse_date(entry)

        # Only drop things we KNOW are too old. An unknown date is kept
        # and carried forward - S4 decides what to do with it.
        if published and published < cutoff:
            skipped_old += 1
            continue

        record = blank_record()
        record.update({
            "topic": topic,
            "title": title,
            "url": link,
            "publisher": publisher,
            "published_at": published,
            "summary": strip_html(entry.get("summary") or entry.get("description"))[:600],
            "source_type": source_type,
            "origin": "rss",
            "retrieved_at": now,
        })
        records.append(record)

    note = f" ({skipped_old} older than {window_days}d)" if skipped_old else ""
    print(f"   [ok]   {publisher}: {len(records)} records{note}")
    return records


def collect_rss(window_days: int = 7) -> list[dict]:
    """Read every configured feed. Returns one flat list of records."""
    feeds = sources.VERIFIED_FEEDS or [
        {"publisher": f["publisher"], "source_type": f["source_type"],
         "url": f["urls"][0], "topic": f.get("topic")}
        for f in sources.CANDIDATE_FEEDS
    ]

    if sources.VERIFIED_FEEDS:
        print(f"Using {len(feeds)} verified feeds from feeds_verified.json\n")
    else:
        print("NOTE: no feeds_verified.json found - trying first candidate per publisher.")
        print("      Run: python verify_feeds.py --save\n")

    all_records = []

    print("Industry publications:")
    for feed in feeds:
        all_records += fetch_feed(
            feed["url"], feed["publisher"], feed["source_type"],
            topic=feed.get("topic"), window_days=window_days,
        )

    print("\nGoogle News searches:")
    for feed in sources.GOOGLE_NEWS_FEEDS:
        all_records += fetch_feed(
            feed["url"], feed["publisher"], feed["source_type"],
            topic=feed["topic"], window_days=window_days,
        )

    return all_records



# ======================================================================
#  TAVILY
# ======================================================================
# What Tavily gives us that RSS cannot:
#
#   - Publications that block our feed reader. Four of ours return 403.
#     Their articles are still public, so we ask by domain instead.
#   - Anything outside the curated list entirely.
#   - A relevance score per result, which S4 can use.
#
# What it costs: one credit per search. Six searches per run, so about
# 180 a month on a daily schedule - comfortably inside the free 1,000.
# The expensive mistake would be searching per ARTICLE rather than per
# TOPIC; we never do that.

def _publisher_from_url(url: str) -> tuple[str, str]:
    """Work out who published something from its domain.

    A Tavily hit from plantservices.com is trade press and should be
    tiered as such - not lumped in as a generic aggregator result.
    """
    host = urlparse(url).netloc.lower().removeprefix("www.")
    for domain, (name, tier) in sources.DOMAIN_PUBLISHERS.items():
        if host.endswith(domain):
            return name, tier
    return host or "unknown", "aggregator"


def _tavily_date(value: str | None) -> str | None:
    """Tavily returns RFC-822 dates: 'Thu, 03 Dec 2026 19:00:00 GMT'.
    Returns an ISO date, or None. Never guesses."""
    if not value:
        return None
    try:
        from email.utils import parsedate_to_datetime
        return parsedate_to_datetime(value).date().isoformat()
    except (TypeError, ValueError):
        return None


def _tavily_records(client, query: str, topic: str, window_days: int,
                    include_domains: list[str] | None = None) -> list[dict]:
    """One search. Never raises - a failed search must not end the run."""
    label = f"[{', '.join(include_domains)}]" if include_domains else topic
    try:
        if include_domains:
            # The blocked-publisher sweep. topic="news" searches a much
            # narrower index and returned nothing for these domains, so
            # this one runs as a general search over a wider window.
            kwargs = {
                "query": query,
                "max_results": 10,
                "time_range": "month",
                "include_domains": include_domains,
            }
        else:
            kwargs = {
                "query": query,
                "topic": "news",
                "max_results": 10,
                "days": window_days,
            }
        response = client.search(**kwargs)
    except Exception as e:
        print(f"   [skip] {label}: {type(e).__name__}: {e}")
        return []

    results = response.get("results", [])
    if not results:
        print(f"   [empty] {label}: no results")
        return []

    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    records = []
    for r in results:
        url, title = r.get("url"), r.get("title")
        if not url or not title:
            continue
        publisher, tier = _publisher_from_url(url)

        record = blank_record()
        record.update({
            "topic": topic,
            "title": strip_html(title),
            "url": url,
            "publisher": publisher,
            "published_at": _tavily_date(r.get("published_date")),
            "summary": strip_html(r.get("content"))[:600],
            "source_type": tier,
            "origin": "tavily",
            "retrieved_at": now,
            "provider_score": r.get("score"),
        })
        records.append(record)

    print(f"   [ok]   {label}: {len(records)} records")
    return records


def collect_tavily(window_days: int = 7) -> list[dict]:
    """Five topic searches plus one sweep of the publishers that block us."""
    import os

    from dotenv import load_dotenv
    load_dotenv()

    api_key = os.getenv("TAVILY_API_KEY")
    if not api_key:
        print("TAVILY_API_KEY missing - skipping Tavily entirely.")
        return []

    try:
        from tavily import TavilyClient
        client = TavilyClient(api_key=api_key)
    except Exception as e:
        print(f"Could not start Tavily client: {e}")
        return []

    records = []

    print("Tavily topic searches:")
    for topic, query in sources.TAVILY_QUERIES:
        records += _tavily_records(client, query, topic, window_days)

    print("\nTavily sweep of feed-blocked publishers:")
    records += _tavily_records(
        client,
        "maintenance OR reliability OR facilities OR asset management",
        topic=None,
        window_days=window_days,
        include_domains=sources.BLOCKED_DOMAINS,
    )

    return records


def collect_all(window_days: int = 7) -> list[dict]:
    """Everything, in one list, in one shape."""
    records = collect_rss(window_days=window_days)
    print()
    records += collect_tavily(window_days=window_days)
    return records


if __name__ == "__main__":
    records = collect_all(window_days=7)

    print(f"\n{'=' * 70}")
    print(f"  {len(records)} records collected")
    print(f"{'=' * 70}\n")

    for r in records[:20]:
        date = r["published_at"] or "DATE UNKNOWN"
        print(f"[{date}] {r['publisher']}")
        print(f"   {r['title'][:95]}")
        print(f"   {r['url'][:95]}\n")

    if len(records) > 20:
        print(f"... and {len(records) - 20} more\n")

    undated = sum(1 for r in records if not r["published_at"])
    print(f"Records without a publication date: {undated} of {len(records)}")
    print("Those stay None. We do not guess dates.")
