"""
store.py - remembers what has already been published.

Without this, a daily brief with a 7-day window sends the same stories
every day for a week. This is the file that makes the word "daily" true.

The store lives at data/seen.json and maps a canonical URL to the date we
first published it. A dict rather than a list, so entries can be pruned
once they are too old to matter - otherwise the file grows forever.
"""

from __future__ import annotations

import json
import os
from datetime import datetime, timedelta, timezone

DATA_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data")
SEEN_PATH = os.path.join(DATA_DIR, "seen.json")

# How long a URL stays remembered. Longer than the research window, so a
# story cannot slip back in at the edge; short enough that the file stays
# small. 90 days is roughly 2,000 URLs at our volume.
RETENTION_DAYS = 90


def _today() -> str:
    return datetime.now(timezone.utc).date().isoformat()


def load_seen() -> dict[str, str]:
    """Return {canonical_url: first_seen_date}. Empty dict on first run."""
    if not os.path.exists(SEEN_PATH):
        return {}
    try:
        with open(SEEN_PATH, encoding="utf-8") as fh:
            data = json.load(fh)
    except (OSError, json.JSONDecodeError) as e:
        # A corrupt store must not stop the run. Worst case we repeat a
        # day's stories once, which is better than failing to produce one.
        print(f"   WARNING: could not read seen.json ({e}). Starting empty.")
        return {}

    urls = data.get("urls", {})
    return urls if isinstance(urls, dict) else {}


def save_seen(seen: dict[str, str], new_urls: list[str]) -> int:
    """Add new URLs, prune expired ones, write the file.

    Returns how many were newly added. Merges rather than replaces, so a
    run that collects nothing never wipes the memory.
    """
    today = _today()
    added = 0
    for url in new_urls:
        if url not in seen:
            seen[url] = today
            added += 1

    cutoff = (datetime.now(timezone.utc) - timedelta(days=RETENTION_DAYS)).date().isoformat()
    kept = {u: d for u, d in seen.items() if d >= cutoff}
    pruned = len(seen) - len(kept)

    os.makedirs(DATA_DIR, exist_ok=True)
    payload = {
        "updated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "retention_days": RETENTION_DAYS,
        "urls": kept,
    }
    # Write to a temp file then move it into place, so an interrupted run
    # cannot leave a half-written store behind.
    tmp = SEEN_PATH + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(payload, fh, indent=2)
    os.replace(tmp, SEEN_PATH)

    if pruned:
        print(f"   pruned {pruned} URLs older than {RETENTION_DAYS} days")
    return added


def stats() -> str:
    seen = load_seen()
    if not seen:
        return "seen.json: empty (nothing published yet)"
    return f"seen.json: {len(seen)} URLs, oldest {min(seen.values())}"


if __name__ == "__main__":
    print(stats())
