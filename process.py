"""
process.py - normalise, deduplicate, and drop what we've already published.

Everything here is mechanical and deterministic: same records in, same
records out, every time. No AI involved. That matters, because when Fahad
asks why a story was dropped, "it matched an earlier URL" is an answer and
"the model decided" is not.

S4 adds filtering and ranking to this file.
"""

from __future__ import annotations

import re
from datetime import date, datetime, timezone
from urllib.parse import parse_qsl, urlencode, urlparse, urlunparse

import sources

# Parameters that identify a campaign, not an article. Two links that
# differ only by these point at the same page.
TRACKING_PREFIXES = ("utm_", "pk_", "mtm_", "hsa_", "ga_")
TRACKING_EXACT = {
    "fbclid", "gclid", "gbraid", "wbraid", "msclkid", "igshid", "twclid",
    "mc_cid", "mc_eid", "ref", "ref_src", "source", "cmpid", "sc_campaign",
    "spm", "_hsenc", "_hsmi", "yclid", "dclid",
}

_PUNCT = re.compile(r"[^\w\s]")
_SPACE = re.compile(r"\s+")

# Google News appends the publisher: "Some Headline - Facilitiesnet".
# Stripping it lets the aggregator copy match the publisher's own feed.
_TRAILING_SOURCE = re.compile(r"\s+[-–|]\s+[^-–|]{2,40}$")


def canonical_url(url: str) -> str:
    """Reduce a URL to what identifies the article.

    Lowercases the host, drops 'www.', removes tracking parameters and
    the fragment, and strips a trailing slash. Keeps real query
    parameters, because on some sites they select the article.
    """
    if not url:
        return ""
    try:
        parts = urlparse(url.strip())
    except ValueError:
        return url.strip()

    host = parts.netloc.lower().removeprefix("www.")

    kept = [
        (k, v) for k, v in parse_qsl(parts.query, keep_blank_values=True)
        if k.lower() not in TRACKING_EXACT
        and not k.lower().startswith(TRACKING_PREFIXES)
    ]

    path = parts.path.rstrip("/") or "/"
    return urlunparse((
        parts.scheme.lower() or "https",
        host,
        path,
        "",
        urlencode(kept),
        "",          # fragment always dropped
    ))


def title_key(title: str) -> str:
    """A comparable form of a headline.

    Lowercased, publisher suffix removed, punctuation stripped, spaces
    collapsed. Two headlines with the same key are the same story.
    """
    if not title:
        return ""
    t = _TRAILING_SOURCE.sub("", title.strip())
    t = _PUNCT.sub(" ", t.lower())
    return _SPACE.sub(" ", t).strip()


# Words that carry no identity. "Sinkhole near SEMO" and "Sinkhole
# reported near SEMO" are the same story; only "reported" differs.
_STOPWORDS = {
    "the", "a", "an", "of", "for", "to", "in", "on", "and", "with", "at",
    "is", "are", "as", "by", "from", "how", "why", "what", "when", "its",
    "this", "that", "new", "more", "can", "will", "has", "have", "been",
    "reported", "says", "said", "amid", "after", "before", "over",
}


def _title_tokens(title: str) -> set[str]:
    return {w for w in title_key(title).split()
            if len(w) > 2 and w not in _STOPWORDS}


def _near_duplicate(a: set[str], b: set[str], threshold: float = 0.8) -> bool:
    """True when two headlines are the same story worded differently.

    Compared against the SHORTER title, so a headline that adds words
    still matches the one it was expanded from.
    """
    if not a or not b:
        return False
    return len(a & b) / min(len(a), len(b)) >= threshold


def _quality(record: dict) -> float:
    """How much we'd rather keep this copy of a story than another.

    A publisher's own feed beats an aggregator's redirect: better URL,
    better metadata, and the real publisher name.
    """
    tier = sources.TIER_WEIGHTS.get(record.get("source_type"), 0.5)
    bonus = 0.05 if record.get("origin") == "rss" else 0.0
    dated = 0.05 if record.get("published_at") else 0.0
    return tier + bonus + dated


def dedupe(records: list[dict]) -> tuple[list[dict], dict]:
    """Remove repeats within one run.

    Two passes: exact canonical URL, then normalised title. The title pass
    is what catches the same article arriving from a publisher's feed and
    from Google News, whose URLs are opaque redirects and can never match.

    When copies collide, the better-sourced one is kept.
    """
    by_url: dict[str, dict] = {}
    url_dupes = 0

    for r in records:
        key = canonical_url(r.get("url", ""))
        if not key:
            continue
        r["url_canonical"] = key
        existing = by_url.get(key)
        if existing is None:
            by_url[key] = r
        else:
            url_dupes += 1
            if _quality(r) > _quality(existing):
                by_url[key] = r

    by_title: dict[str, dict] = {}
    title_dupes = 0

    for r in by_url.values():
        key = title_key(r.get("title", ""))
        if not key:
            by_title[r["url_canonical"]] = r      # keep untitled oddities
            continue
        existing = by_title.get(key)
        if existing is None:
            by_title[key] = r
        else:
            title_dupes += 1
            if _quality(r) > _quality(existing):
                by_title[key] = r

    # Third pass: same story, different wording. O(n^2) but n is small,
    # and it catches what exact matching cannot.
    survivors: list[tuple[set[str], dict]] = []
    near_dupes = 0
    for r in sorted(by_title.values(), key=lambda x: -_quality(x)):
        tokens = _title_tokens(r.get("title", ""))
        if any(_near_duplicate(tokens, seen_tokens) for seen_tokens, _ in survivors):
            near_dupes += 1
            continue
        survivors.append((tokens, r))

    return [r for _, r in survivors], {
        "in": len(records),
        "url_dupes": url_dupes,
        "title_dupes": title_dupes,
        "near_dupes": near_dupes,
        "out": len(survivors),
    }


def drop_seen(records: list[dict], seen: dict[str, str]) -> tuple[list[dict], int]:
    """Remove anything already published in an earlier run."""
    fresh = [r for r in records
             if r.get("url_canonical", canonical_url(r.get("url", ""))) not in seen]
    return fresh, len(records) - len(fresh)


def process(records: list[dict], seen: dict[str, str]) -> tuple[list[dict], dict]:
    """Normalise, dedupe within the run, then drop what we've seen before."""
    deduped, stats = dedupe(records)
    fresh, already = drop_seen(deduped, seen)
    stats["already_published"] = already
    stats["fresh"] = len(fresh)
    return fresh, stats



# ======================================================================
#  S4 - FILTER, CLASSIFY, RANK
# ======================================================================
# Everything below is deterministic. No model is consulted. When Fahad
# asks why a story ranked where it did, every record carries a
# score_reason in plain words that answers him.

# --- what topic is this about? ----------------------------------------
# RSS records arrive with topic=None: a publication's feed covers all
# five areas at once. We assign by keyword, and a record can match more
# than one - we take the strongest.
TOPIC_KEYWORDS = {
    "Physical Asset Management": [
        "asset management", "asset integrity", "iso 55001", "iso 55000",
        "enterprise asset", "asset lifecycle", "capital asset", "eam",
        "asset performance", "asset register", "depreciation",
    ],
    "Facilities Management": [
        "facility", "facilities", "building", "hvac", "boiler", "chiller",
        "janitorial", "workplace", "tenant", "occupancy", "roofing",
        "lighting", "energy efficiency", "heat pump", "indoor air",
    ],
    "Maintenance Management": [
        "maintenance", "cmms", "work order", "predictive maintenance",
        "preventive maintenance", "spare parts", "lubrication", "grease",
        "technician", "downtime", "repair", "servicing", "inspection",
    ],
    "Reliability Engineering": [
        "reliability", "condition monitoring", "vibration", "failure",
        "fmea", "mtbf", "root cause", "rcm", "thermography", "asset health",
        "degradation", "prognostic",
    ],
    "Operations Management": [
        "operations", "operational excellence", "oee", "lean", "throughput",
        "production", "plant floor", "continuous improvement", "six sigma",
        "supply chain", "automation",
    ],
}

# --- things that are not articles -------------------------------------
# Drawn from what actually turned up: job boards, section index pages,
# magazine issue pages, vendor service pages.
# Matched against the HOST only, with a boundary, so "x.com" cannot
# accidentally match "matrix.com".
JUNK_HOSTS = (
    "joinhandshake.com", "indeed.com", "linkedin.com", "glassdoor.com",
    "ziprecruiter.com", "monster.com", "simplyhired.com", "lever.co",
    "greenhouse.io", "youtube.com", "facebook.com", "twitter.com",
    "x.com", "reddit.com", "pinterest.com",
)

# A title that is a page, not a story.
JUNK_TITLE_PATTERNS = [
    (re.compile(r"^(latest news|news|home|archive|events?|about|contact)\b", re.I),
     "index page"),
    (re.compile(r"^(january|february|march|april|may|june|july|august|"
                r"september|october|november|december)\s+\d{4}\s*[|\-]", re.I),
     "magazine issue page"),
    (re.compile(r"\b(hiring|apply now|job opening|careers?)\b", re.I),
     "job posting"),
    (re.compile(r"\b(manager|engineer|technician|director|supervisor|specialist)"
                r"\s*,?\s+.*\bat\s+[A-Z]", re.I),
     "job posting"),
    (re.compile(r"\b(webinar|webcast|register now|save the date|call for papers)\b", re.I),
     "event promotion"),
    # SEO market-report spam: "... Market To 2035", "Market Size & Share"
    (re.compile(r"\bmarket\s+(to|by)\s+20\d\d\b|\bmarket\s+(size|share|report|outlook|forecast)\b", re.I),
     "market-report SEO page"),
    # The publication's own roundups and housekeeping, not news
    (re.compile(r"\b(most[- ]read|top \d+ stories|this week in|editor'?s? (note|letter)|"
                r"year in review|our favorite)\b", re.I),
     "publication roundup"),
    # Job postings off the job boards: a graded civil-service title
    # ("Principal Manager I, Facilities Project Management").
    (re.compile(r"\b(manager|engineer|analyst|technician|director|supervisor|"
                r"coordinator|specialist)\s+(I{1,3}|IV|VI{0,3})\b"),
     "job posting"),
    # A section index: "Facility Management News > Workplace Safety News"
    (re.compile(r">\s*\w+.*\bnews\b\s*[|\-]|\bnews\s*>\s*", re.I),
     "section index page"),
    # Market-research SEO, second shape
    (re.compile(r"\b(market insights|competitive landscape|market analysis|"
                r"industry report 20\d\d|cagr)\b", re.I),
     "market-report SEO page"),
]

# Words that mark a vendor announcement. Real news, but commercial, so it
# is labelled and down-weighted rather than presented as reporting.
VENDOR_MARKERS = re.compile(
    r"\b(launch(es|ed)?|announce(s|d)?|unveil(s|ed)?|introduc(es|ed)|"
    r"partner(s|ship)?|awarded|acquires?|acquisition|"
    r"appoint(s|ed|ment)?|"
    r"name[sd]?\s+[\w\s]{0,24}?(director|head|ceo|president|vice president|vp|"
    r"chief|officer|manager|dean|administrator)|"
    r"showcas(e|es|ing)|exhibit(s|ing)?\s+at|"
    r"wins?\s+[\w\s]{0,20}award|product of the year|"
    r"to\s+(showcase|exhibit|demonstrate)\s+at)\b", re.I)

# Human-interest and in-house pieces: genuine articles, low value in a
# daily industry brief.
SOFT_MARKERS = re.compile(
    r"\b(career|legacy|profile|celebrat\w+|anniversary|obituary|"
    r"in memoriam|award winner|hall of fame)\b", re.I)


def assign_topic(record: dict) -> tuple[str | None, float, list[str]]:
    """Return (topic, strength 0-1, matched keywords).

    Strength is how many distinct keywords hit, capped. A record that
    matches nothing gets None and will be dropped as off-subject.
    """
    text = f"{record.get('title', '')} {record.get('summary', '')}".lower()

    # Score every topic by keyword, always.
    scored = {}
    for topic, words in TOPIC_KEYWORDS.items():
        hits = [w for w in words if w in text]
        if hits:
            scored[topic] = hits

    pre = record.get("topic")
    if pre:
        # A record arrives labelled when its FEED was topic-specific - a
        # Google News query, or a section feed. That says what we searched
        # for, not what the article is about: a search for "facilities
        # management" returns a sinkhole near a building of that name.
        # So keep the label, but let the keywords set the confidence.
        hits = scored.get(pre, [])
        if not hits:
            return pre, 0.25, ["labelled by source, no keyword support"]
        return pre, min(1.0, 0.4 + len(hits) / 4.0), hits

    if not scored:
        return None, 0.0, []
    best = max(scored, key=lambda t: len(scored[t]))
    return best, min(1.0, len(scored[best]) / 3.0), scored[best]


def is_junk(record: dict) -> str | None:
    """Return a reason to drop this record, or None to keep it."""
    url = (record.get("url_canonical") or record.get("url") or "").lower()
    title = record.get("title", "")

    host = urlparse(url).netloc.lower().removeprefix("www.")
    for junk in JUNK_HOSTS:
        if host == junk or host.endswith("." + junk):
            return f"non-article source ({junk})"

    # A university's or an agency's own department page describes itself;
    # it is not a development in the field. Known .gov and .edu sources we
    # deliberately trust (NIST, DOE, EPA) are in DOMAIN_PUBLISHERS and are
    # let through by the check below.
    known = any(host.endswith(d) for d in sources.DOMAIN_PUBLISHERS)
    if not known and (host.endswith(".edu") or ".edu." in host):
        return "institutional page (.edu)"
    if not known and host.endswith(".gov"):
        return "institutional page (.gov)"

    for pattern, reason in JUNK_TITLE_PATTERNS:
        if pattern.search(title):
            return reason

    if len(title.strip()) < 20:
        return "title too short to be a story"

    # Tavily's own relevance score - but only trust it where we have
    # nothing better. A domain-restricted search of Plant Services scores
    # lower by construction than an open news search, and an article in
    # Plant Services is worth reading whatever a search engine thinks of
    # it. So the floor applies only where the publisher is unknown.
    ps = record.get("provider_score")
    if ps is not None and ps < 0.20:
        tier = record.get("source_type")
        if tier in (None, "aggregator"):
            return f"unknown publisher, search relevance {ps:.2f}"

    return None


def _freshness(published_at: str | None, window_days: int) -> tuple[float, str]:
    """1.0 today, falling to 0 at the window's edge. Unknown dates get a
    middling score and say so - we never pretend to know."""
    if not published_at:
        return 0.45, "undated"
    try:
        age = (datetime.now(timezone.utc).date()
               - date.fromisoformat(published_at)).days
    except ValueError:
        return 0.45, "undated"
    if age < 0:
        return 1.0, "today"
    score = max(0.0, 1.0 - age / max(window_days, 1))
    return score, f"{age}d old"


def score_record(record: dict, window_days: int = 7) -> dict:
    """Attach score and score_reason. Four parts plus penalties."""
    tier_name = record.get("source_type") or "aggregator"
    tier = sources.TIER_WEIGHTS.get(tier_name, 0.5)

    topic, strength, hits = assign_topic(record)
    fresh, fresh_label = _freshness(record.get("published_at"), window_days)
    provider = record.get("provider_score")
    provider_part = provider if provider is not None else 0.5

    score = (0.35 * tier) + (0.25 * fresh) + (0.30 * strength) + (0.10 * provider_part)

    reasons = [
        f"{tier_name} ({tier:.2f})",
        fresh_label,
        f"topic: {topic or 'none'}" + (f" [{', '.join(hits[:3])}]" if hits else ""),
    ]

    title = record.get("title", "")
    if VENDOR_MARKERS.search(title):
        score -= 0.12
        record["is_vendor_announcement"] = True
        reasons.append("vendor announcement -0.12")
    if SOFT_MARKERS.search(title):
        score -= 0.15
        reasons.append("human interest -0.15")

    record["topic"] = topic
    record["score"] = round(max(0.0, score), 4)
    record["score_reason"] = " | ".join(reasons)
    return record


def filter_and_rank(records: list[dict], window_days: int = 7,
                    per_topic: int = 6) -> tuple[list[dict], dict]:
    """Drop junk and off-subject records, score the rest, keep the best
    few per topic so no single subject swamps the brief."""
    kept, dropped = [], {}

    for r in records:
        reason = is_junk(r)
        if reason:
            dropped[reason] = dropped.get(reason, 0) + 1
            continue
        score_record(r, window_days)
        if r["topic"] is None:
            dropped["off-subject"] = dropped.get("off-subject", 0) + 1
            continue
        kept.append(r)

    by_topic: dict[str, list[dict]] = {}
    for r in kept:
        by_topic.setdefault(r["topic"], []).append(r)

    selected = []
    for topic in sources.TOPICS:
        group = sorted(by_topic.get(topic, []), key=lambda x: -x["score"])
        selected.extend(group[:per_topic])

    selected.sort(key=lambda x: -x["score"])
    return selected, {"dropped": dropped, "kept": len(kept), "selected": len(selected)}


if __name__ == "__main__":
    import sys

    import collect
    import store

    WINDOW = 7

    print("Collecting...\n")
    raw = collect.collect_all(window_days=WINDOW)

    print(f"\n{'=' * 72}")
    seen = store.load_seen()
    print(f"  {store.stats()}")

    fresh, s = process(raw, seen)
    print(f"\n  collected          {s['in']}")
    print(f"  same URL           -{s['url_dupes']}")
    print(f"  same headline      -{s['title_dupes']}")
    print(f"  near-duplicate     -{s.get('near_dupes', 0)}")
    print(f"  already published  -{s['already_published']}")
    print(f"  FRESH              {s['fresh']}")

    selected, fs = filter_and_rank(fresh, window_days=WINDOW, per_topic=6)

    print("\n  dropped as not worth briefing:")
    for reason, n in sorted(fs["dropped"].items(), key=lambda x: -x[1]):
        print(f"     {n:3}  {reason}")
    print(f"\n  SELECTED FOR THE BRIEF  {fs['selected']}")
    print(f"{'=' * 72}")

    by_topic = {}
    for r in selected:
        by_topic.setdefault(r["topic"], []).append(r)

    for topic in sources.TOPICS:
        group = by_topic.get(topic, [])
        print(f"\n### {topic}  ({len(group)})")
        if not group:
            print("   nothing to report in this window")
            continue
        for r in group:
            date_s = r["published_at"] or "undated"
            flag = "  [VENDOR]" if r.get("is_vendor_announcement") else ""
            print(f"\n   {r['score']:.3f}  [{date_s}] {r['publisher']}{flag}")
            print(f"          {r['title'][:88]}")
            print(f"          why: {r['score_reason']}")

    if "--dry-run" in sys.argv:
        print("\n\nDRY RUN - nothing written to seen.json.")
        print("These articles stay available for the next real run.")
    elif selected:
        added = store.save_seen(seen, [r["url_canonical"] for r in selected])
        print(f"\n\nRemembered {added} published URLs. {store.stats()}")
