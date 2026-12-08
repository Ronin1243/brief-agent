"""
verify_feeds.py - find out which candidate feeds actually work.

Run:  python verify_feeds.py           # report only
      python verify_feeds.py --save    # report AND write feeds_verified.json

With --save you never paste anything by hand: sources.py reads that file
automatically on import.

The three failure modes mean different things:

  HTTP 403   The feed probably EXISTS but a bot filter refused us.
             Worth retrying with better headers, or finding a mirror.
  HTTP 404   Wrong URL. The feed is somewhere else, or there isn't one.
  no entries We got a 200 and it wasn't a feed - usually an HTML page.
             Also a wrong URL, just a politer one.
"""

import json
import os
import sys
from datetime import datetime, timedelta, timezone

import feedparser
import requests

import sources
from collect import HEADERS, TIMEOUT, _parse_date

OUT_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                        "feeds_verified.json")


def probe(url: str) -> dict:
    try:
        r = requests.get(url, headers=HEADERS, timeout=TIMEOUT)
    except requests.RequestException as e:
        return {"ok": False, "why": type(e).__name__, "hint": "network"}

    if r.status_code == 403:
        return {"ok": False, "why": "HTTP 403", "hint": "blocked - feed likely exists"}
    if r.status_code == 404:
        return {"ok": False, "why": "HTTP 404", "hint": "wrong URL"}
    if r.status_code != 200:
        return {"ok": False, "why": f"HTTP {r.status_code}", "hint": ""}

    parsed = feedparser.parse(r.content)
    if not parsed.entries:
        return {"ok": False, "why": "no entries", "hint": "got a page, not a feed"}

    dates = [d for d in (_parse_date(e) for e in parsed.entries) if d]
    return {
        "ok": True,
        "entries": len(parsed.entries),
        "newest": max(dates) if dates else None,
        "dated": len(dates),
    }


def main() -> None:
    save = "--save" in sys.argv
    today = datetime.now(timezone.utc).date()
    week_ago = (today - timedelta(days=7)).isoformat()

    print(f"Checking {len(sources.CANDIDATE_FEEDS)} publications. Today is {today}.\n")

    winners, blocked, missing = [], [], []

    for feed in sources.CANDIDATE_FEEDS:
        publisher = feed["publisher"]
        print(publisher)
        found = False

        for url in feed["urls"]:
            result = probe(url)
            if result["ok"]:
                newest = result["newest"] or "no dates"
                flag = ""
                if result["newest"] and result["newest"] < week_ago:
                    flag = "   <-- nothing in the last 7 days (low volume)"
                print(f"   WORKS  {url}")
                print(f"          {result['entries']} entries, {result['dated']} dated, "
                      f"newest {newest}{flag}")
                entry = {
                    "publisher": publisher,
                    "source_type": feed["source_type"],
                    "url": url,
                }
                if feed.get("topic"):
                    entry["topic"] = feed["topic"]
                winners.append(entry)
                found = True
                break
            hint = f"  ({result['hint']})" if result["hint"] else ""
            print(f"   fail   {url}  [{result['why']}]{hint}")

        if not found:
            last = probe(feed["urls"][-1])
            (blocked if last.get("why") == "HTTP 403" else missing).append(publisher)
            print(f"   -> no working feed for {publisher}")
        print()

    print("=" * 72)
    print(f"  {len(winners)} of {len(sources.CANDIDATE_FEEDS)} publications have a live feed")
    if blocked:
        print(f"  blocked by bot filters (feed likely exists): {', '.join(blocked)}")
    if missing:
        print(f"  no feed found: {', '.join(missing)}")
    print("=" * 72)

    if save:
        with open(OUT_PATH, "w", encoding="utf-8") as fh:
            json.dump(winners, fh, indent=2)
        print(f"\nWrote {len(winners)} feeds to feeds_verified.json")
        print("sources.py will load it automatically from now on.")
    else:
        print("\nRun again with --save to write feeds_verified.json")
        print("(then collect.py uses it automatically - no pasting)")


if __name__ == "__main__":
    main()
