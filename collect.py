"""
collect.py - fetch articles and turn them into research records.

This file owns ONE job: get things from the outside world into the exact
record shape the rest of the pipeline expects. Nothing here decides what
is relevant or good - that is S4's job.

S1 builds the RSS half. S2 adds Tavily to the same shape.
"""

from __future__ import annotations

import html
import json
import os
import re
from datetime import date, datetime, timedelta, timezone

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
    General (non-news) searches sometimes return ISO dates instead.
    Returns an ISO date, or None. Never guesses."""
    if not value or not isinstance(value, str):
        return None
    if re.match(r"^\d{4}-\d{2}-\d{2}", value):
        try:
            return date.fromisoformat(value[:10]).isoformat()
        except ValueError:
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


# ======================================================================
#  PHASE 2 - CASE STUDIES (S12)
# ======================================================================
# Same rule as everything above: this file only FETCHES. Whether a page
# really is a case study, which country it is about, and what its results
# are is decided in S13 (casestudy.py). Here we gather candidate pages,
# with their full text, and save them so S13 can be re-run as often as we
# like without spending a single extra Tavily credit.

_HERE = os.path.dirname(os.path.abspath(__file__))
CANDIDATES_PATH = os.path.join(_HERE, "data", "candidates.json")
RAW_CONTENT_LIMIT = 20_000   # characters kept per page; plenty for extraction

# /2026/04/10/ or /2026-04-10  -> a full date we can trust
_URL_DATE_RE = re.compile(r"/(20\d{2})[/-](\d{1,2})[/-](\d{1,2})(?=[/\-_.]|$)")
# /2026/ or /2026-  -> only a year, kept as a hint, never as a date
_URL_YEAR_RE = re.compile(r"/(20\d{2})(?=[/\-_])")


def blank_candidate() -> dict:
    """The Phase 1 record plus the fields the case-study library needs.

    Built on blank_record() so nothing downstream breaks: every Phase 1
    field is still there, with the same meaning.
    """
    record = blank_record()
    record.update({
        "type": "candidate",   # becomes case_study / news / dropped in S13
        "industry": None,      # S13
        "region": None,        # S13
        "country": None,       # S13, ISO code
        "year": None,          # S13, from the publication date
        "year_hint": None,     # year seen in the URL or Tavily date
        "evidence": None,      # vendor / operator / press / ... from the domain
        "raw_content": "",     # the page text the extraction will read
        "query_label": None,   # which search found it, for debugging
        "image": None,         # S14
    })
    return record


def _host(url: str) -> str:
    return urlparse(url).netloc.lower().removeprefix("www.")


def _case_source(url: str) -> tuple[str, str | None]:
    """(publisher, evidence) for a URL.

    Matches on a domain boundary, so "siemens.com" matches
    "mobility.siemens.com" but not "notsiemens.com". Unknown domains get
    evidence None; S13 decides what they are.
    """
    host = _host(url)
    for domain, (name, evidence) in sources.CASE_STUDY_SOURCES.items():
        if host == domain or host.endswith("." + domain):
            return name, evidence
    return host or "unknown", None


def _date_from_url(url: str) -> tuple[str | None, int | None]:
    """(ISO date or None, year hint or None) read from the URL path.

    A full /YYYY/MM/DD/ is a date. A lone /YYYY/ is only a hint: a page
    under /2025/ might have been updated in 2026, so it never becomes
    published_at.
    """
    path = urlparse(url).path
    this_year = date.today().year
    m = _URL_DATE_RE.search(path)
    if m:
        try:
            d = date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
            if 2000 <= d.year <= this_year:
                return d.isoformat(), d.year
        except ValueError:
            pass
    m = _URL_YEAR_RE.search(path)
    if m and 2000 <= int(m.group(1)) <= this_year:
        return None, int(m.group(1))
    return None, None


def _norm_url(url: str) -> str:
    """Same page, different tracking codes -> one key."""
    p = urlparse(url)
    return f"{p.netloc.lower().removeprefix('www.')}{p.path.rstrip('/')}"


def _search_case_studies(client, label: str, query: str,
                         include_domains: list[str] | None,
                         year_from: int, max_results: int) -> list[dict]:
    """One case-study search with full page text. Never raises.

    Tries an exact date range first (from 1 Jan of year_from to today).
    If the API or the installed client refuses that, retries once with
    "the last 12 months" - fewer 2025 pages, but the run carries on.
    """
    base = {
        "query": query,
        "topic": "general",
        "search_depth": "basic",          # 1 credit per search
        "max_results": max_results,
        "include_raw_content": True,      # the full page text, for S13
    }
    if include_domains:
        base["include_domains"] = include_domains

    attempts = [
        dict(base, start_date=f"{year_from}-01-01", end_date=date.today().isoformat()),
        dict(base, time_range="year"),
    ]
    response, last_error = None, None
    for i, kwargs in enumerate(attempts):
        try:
            response = client.search(**kwargs)
            break
        except Exception as e:
            last_error = e
            if i == 0:
                print(f"   [retry] {label}: date range refused "
                      f"({type(e).__name__}) - trying the last 12 months")
    if response is None:
        print(f"   [skip] {label}: {type(last_error).__name__}: {last_error}")
        return []

    results = response.get("results") if isinstance(response, dict) else None
    if not results:
        print(f"   [empty] {label}: no results")
        return []

    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    records = []
    for r in results:
        if not isinstance(r, dict):
            continue
        url, title = r.get("url"), r.get("title")
        if not url or not title:
            continue

        publisher, evidence = _case_source(url)
        url_date, url_year = _date_from_url(url)
        published = _tavily_date(r.get("published_date")) or url_date
        raw = r.get("raw_content")
        raw = raw if isinstance(raw, str) else ""

        record = blank_candidate()
        record.update({
            "title": strip_html(title),
            "url": url,
            "publisher": publisher,
            "published_at": published,
            "summary": strip_html(r.get("content"))[:600],
            "source_type": evidence or "unknown",
            "origin": "tavily_case",
            "retrieved_at": now,
            "provider_score": r.get("score"),
            "evidence": evidence,
            "raw_content": raw[:RAW_CONTENT_LIMIT],
            "year_hint": int(published[:4]) if published else url_year,
            "query_label": label,
        })
        records.append(record)

    with_text = sum(1 for x in records if x["raw_content"])
    print(f"   [ok]   {label}: {len(records)} pages ({with_text} with full text)")
    return records


def _save_candidates(records: list[dict], path: str | None = None) -> None:
    """Atomic write, same pattern as store.py: never leave half a file."""
    path = path or CANDIDATES_PATH
    os.makedirs(os.path.dirname(path), exist_ok=True)
    payload = {
        "saved_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "count": len(records),
        "records": records,
    }
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(payload, fh, ensure_ascii=False, indent=1)
    os.replace(tmp, path)


def load_candidates(path: str | None = None) -> list[dict]:
    """The last saved case-study candidates, or [] if there are none."""
    path = path or CANDIDATES_PATH
    try:
        with open(path, encoding="utf-8") as fh:
            data = json.load(fh)
        records = data.get("records", []) if isinstance(data, dict) else []
        return [r for r in records if isinstance(r, dict)]
    except (OSError, json.JSONDecodeError):
        return []


def collect_case_studies(year_from: int | None = None,
                         max_results: int | None = None,
                         client=None, save: bool = True,
                         queries: list | None = None,
                         merge: bool = False) -> list[dict]:
    """Run every case-study search, merge duplicates, save the candidates.

    About 12 Tavily credits per run. Returns the candidate records; the
    same list is written to data/candidates.json unless save=False.
    """
    year_from = year_from or sources.CASE_STUDY_YEAR_FROM
    max_results = max_results or sources.CASE_STUDY_MAX_RESULTS

    if client is None:
        from dotenv import load_dotenv
        load_dotenv()
        api_key = os.getenv("TAVILY_API_KEY")
        if not api_key:
            print("TAVILY_API_KEY missing - cannot search for case studies.")
            return []
        try:
            from tavily import TavilyClient
            client = TavilyClient(api_key=api_key)
        except Exception as e:
            print(f"Could not start Tavily client: {e}")
            return []

    queries = queries or sources.CASE_STUDY_QUERIES
    print(f"Case-study searches ({len(queries)} queries, from {year_from}):")
    found: dict[str, dict] = {}
    if merge:   # add to what we already have instead of replacing it
        for rec in load_candidates():
            found[_norm_url(rec.get("url") or "")] = rec
    before = len(found)
    for label, query, domains in queries:
        for rec in _search_case_studies(client, label, query, domains,
                                        year_from, max_results):
            key = _norm_url(rec["url"])
            kept = found.get(key)
            # Same page found by two searches: keep the copy with more text.
            if kept is None or len(rec["raw_content"]) > len(kept["raw_content"]):
                found[key] = rec

    records = list(found.values())
    if merge:
        print(f"\n{len(records) - before} new pages added to the {before} already saved.")
    if save and records:
        _save_candidates(records)
        print(f"\nSaved {len(records)} candidates to {CANDIDATES_PATH}")
    elif save:
        print("\nNothing found - existing candidates file left untouched.")
    return records


def _print_candidate_summary(records: list[dict]) -> None:
    from collections import Counter

    print(f"\n{'=' * 70}\n  {len(records)} case-study candidates\n{'=' * 70}")
    ev = Counter(sources.EVIDENCE_LABELS.get(r.get("evidence"), ("Unknown source",))[0]
                 for r in records)
    print("\nBy who published it:")
    for name, n in ev.most_common():
        print(f"   {n:>3}  {name}")
    yrs = Counter(r.get("year_hint") or "unknown" for r in records)
    print("\nBy year (from date or URL, S13 confirms):")
    for y, n in sorted(yrs.items(), key=lambda kv: str(kv[0]), reverse=True):
        print(f"   {n:>3}  {y}")
    with_text = sum(1 for r in records if r.get("raw_content"))
    print(f"\nWith full page text: {with_text} of {len(records)}")
    print("\nFirst 15:")
    for r in records[:15]:
        print(f"   [{r.get('year_hint') or '----'}] {r.get('publisher')}: "
              f"{(r.get('title') or '')[:80]}")


if __name__ == "__main__":
    import sys

    if "--case-studies" in sys.argv:
        if "--from-cache" in sys.argv:
            cached = load_candidates()
            if not cached:
                print("No saved candidates yet. Run: python collect.py --case-studies")
            else:
                _print_candidate_summary(cached)
        elif "--boost" in sys.argv:
            _print_candidate_summary(collect_case_studies(
                queries=sources.CASE_STUDY_BOOST_QUERIES, merge=True))
        else:
            _print_candidate_summary(collect_case_studies())
        raise SystemExit(0)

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
