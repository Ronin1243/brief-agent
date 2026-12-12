"""
test_failures.py - prove the thing fails gracefully.

Run:  python test_failures.py

Every error path in this project is written but, until now, never
exercised. Code that handles an error you have never triggered is a
guess. This triggers them.

Nothing here touches the network or spends API credits.
"""

from __future__ import annotations

import json
import os
import shutil
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

PASS, FAIL = "  PASS", "  FAIL"
results: list[tuple[bool, str]] = []


def check(ok: bool, label: str, detail: str = "") -> None:
    results.append((ok, label))
    print(f"{PASS if ok else FAIL}  {label}")
    if detail and not ok:
        print(f"          {detail}")


# ----------------------------------------------------------------------
print("\n1. A feed is dead or slow")
# ----------------------------------------------------------------------
import collect
import requests

_real_get = requests.get

for name, err in [
    ("connection refused", requests.ConnectionError("refused")),
    ("timeout", requests.Timeout("timed out")),
    ("DNS failure", requests.ConnectionError("Name or service not known")),
]:
    requests.get = lambda *a, **k: (_ for _ in ()).throw(err)
    try:
        out = collect.fetch_feed("http://dead.example", "Dead Pub", "industry_pub")
        check(out == [], f"{name}: returns empty, run continues")
    except Exception as e:
        check(False, f"{name}: returns empty, run continues", f"raised {e!r}")

requests.get = lambda *a, **k: type("R", (), {
    "status_code": 500, "content": b"", "raise_for_status":
    lambda s: (_ for _ in ()).throw(requests.HTTPError("500"))})()
check(collect.fetch_feed("http://x", "P", "industry_pub") == [],
      "HTTP 500: returns empty, run continues")

requests.get = lambda *a, **k: type("R", (), {
    "status_code": 200, "content": b"<html>not a feed</html>",
    "raise_for_status": lambda s: None})()
check(collect.fetch_feed("http://x", "P", "industry_pub") == [],
      "HTML instead of a feed: returns empty")

requests.get = _real_get


# ----------------------------------------------------------------------
print("\n2. Tavily fails")
# ----------------------------------------------------------------------
class BoomClient:
    def search(self, **kw):
        raise RuntimeError("401 Unauthorized")


class EmptyClient:
    def search(self, **kw):
        return {"results": []}


class MalformedClient:
    def search(self, **kw):
        return {"results": [{"title": None, "url": None},
                            {"url": "https://ok.example/a", "title": "Fine"}]}


check(collect._tavily_records(BoomClient(), "q", "T", 7) == [],
      "API error: returns empty, run continues")
check(collect._tavily_records(EmptyClient(), "q", "T", 7) == [],
      "no results: returns empty")
out = collect._tavily_records(MalformedClient(), "q", "T", 7)
check(len(out) == 1, "malformed result skipped, good one kept")


# ----------------------------------------------------------------------
print("\n3. The store is damaged or missing")
# ----------------------------------------------------------------------
import store

tmp = tempfile.mkdtemp()
store.DATA_DIR, store.SEEN_PATH = tmp, os.path.join(tmp, "seen.json")

check(store.load_seen() == {}, "missing file: starts empty, no crash")

with open(store.SEEN_PATH, "w") as fh:
    fh.write("{ this is not json")
check(store.load_seen() == {}, "corrupt JSON: warns, starts empty, no crash")

with open(store.SEEN_PATH, "w") as fh:
    json.dump({"urls": ["a list", "not a dict"]}, fh)
check(store.load_seen() == {}, "wrong shape: ignored safely")

seen = {}
store.save_seen(seen, ["https://a.example/1"])
check(os.path.exists(store.SEEN_PATH), "writes the store")
check(not os.path.exists(store.SEEN_PATH + ".tmp"),
      "no temp file left behind (atomic write)")
store.save_seen(store.load_seen(), [])
check(len(store.load_seen()) == 1, "empty run does not wipe memory")
shutil.rmtree(tmp)


# ----------------------------------------------------------------------
print("\n4. Nothing survives filtering")
# ----------------------------------------------------------------------
import process

sel, stats = process.filter_and_rank([], window_days=7)
check(sel == [], "no records in: no crash, empty out")

junk = [{"title": "Latest News | Somewhere", "url": "https://x.example/",
         "publisher": "X", "source_type": "aggregator", "summary": "",
         "published_at": None, "origin": "rss"}]
sel, stats = process.filter_and_rank(junk, window_days=7)
check(sel == [] and stats["dropped"], "all junk: empty out, reasons recorded")

weird = [{"title": "A reasonable article about boiler maintenance",
          "url": "", "publisher": None, "source_type": None,
          "summary": None, "published_at": "not-a-date", "origin": "rss"}]
try:
    sel, _ = process.filter_and_rank(weird, window_days=7)
    check(True, "missing/garbage fields: handled without crashing")
except Exception as e:
    check(False, "missing/garbage fields: handled without crashing", repr(e))


# ----------------------------------------------------------------------
print("\n5. Every AI provider is down")
# ----------------------------------------------------------------------
import analyse

analyse._gemini_write = lambda p, m=None: None
analyse._groq_write = lambda p: None
recs = [{"topic": "X", "title": "t", "publisher": "p", "url": "https://a/1",
         "published_at": "2026-12-08", "source_type": "industry_pub",
         "summary": "s"}]
try:
    analyse.generate_brief(recs)
    check(False, "all providers down: raises a clear error")
except RuntimeError as e:
    msg = str(e)
    check("GROQ_API_KEY" in msg or "provider" in msg.lower(),
          "all providers down: raises a clear, actionable error")
except Exception as e:
    check(False, "all providers down: raises a clear error", repr(e))

check(analyse.generate_brief([])[0].startswith("No articles"),
      "no articles to write about: friendly message, no API call")


# ----------------------------------------------------------------------
print("\n6. The model misbehaves")
# ----------------------------------------------------------------------
recs2 = [{"url": "https://real.example/1", "publisher": "Real Pub"}]

out, probs = analyse.inject_sources("Claim. SOURCE: 99", recs2)
check(bool(probs) and "invalid" in out.lower(),
      "cites an item that does not exist: flagged, not silently wrong")

no_url = [{"url": "", "publisher": "Plant Services"}]
out, _ = analyse.inject_sources("SOURCE: 1", no_url)
check("no link available" in out,
      "no URL, standalone marker: says so rather than a broken link")
out, _ = analyse.inject_sources("A claim (SOURCE: 1).", no_url)
check(out == "A claim (Plant Services).",
      "no URL, inline marker: falls back to the publisher name")

bad = "Read it at [here](https://invented-by-the-model.example/x)"
check(not analyse.verify_citations(bad, recs2)["ok"],
      "model writes its own URL anyway: citation check catches it")

check(analyse._looks_truncated("Cut off half way thr"),
      "truncated output: detected")


# ----------------------------------------------------------------------
print("\n7. Case-study search fails or returns junk (Phase 2)")
# ----------------------------------------------------------------------
check(collect._search_case_studies(BoomClient(), "x", "q", None, 2025, 5) == [],
      "API error on both attempts: returns empty, run continues")


class DateRefusingClient:
    """Refuses the exact date range, accepts 'last 12 months'."""
    def __init__(self):
        self.calls = []

    def search(self, **kw):
        self.calls.append(kw)
        if "start_date" in kw:
            raise TypeError("unexpected keyword argument 'start_date'")
        return {"results": [{"url": "https://www.railwaygazette.com/2026/04/10/a",
                             "title": "Track case study", "content": "c",
                             "raw_content": "full text"}]}


c = DateRefusingClient()
out = collect._search_case_studies(c, "x", "q", None, 2025, 5)
check(len(out) == 1 and len(c.calls) == 2 and "time_range" in c.calls[1],
      "date range refused: retries with last 12 months and keeps results")
check(out and out[0]["published_at"] == "2026-04-10" and out[0]["evidence"] == "press",
      "date read from URL, evidence read from domain")


class JunkClient:
    def search(self, **kw):
        return {"results": ["not a dict", {"url": None, "title": "x"},
                            {"url": "https://a.example/p", "title": "Ok",
                             "raw_content": {"weird": "type"}}]}


out = collect._search_case_studies(JunkClient(), "x", "q", None, 2025, 5)
check(len(out) == 1 and out[0]["raw_content"] == "",
      "junk results skipped; non-text page content becomes empty string")

check(collect._case_source("https://notsiemens.com/x")[1] is None
      and collect._case_source("https://mobility.siemens.com/x")[1] == "vendor",
      "domain match respects boundaries (notsiemens.com is not Siemens)")

check(collect._date_from_url("https://x.example/2025/news/a") == (None, 2025)
      and collect._date_from_url("https://x.example/2099/01/01/a") == (None, None),
      "year-only URL is a hint, not a date; future years ignored")


class DupClient:
    def search(self, **kw):
        return {"results": [
            {"url": "https://www.example.org/cs?utm=1", "title": "A", "raw_content": "short"},
            {"url": "https://example.org/cs/", "title": "A", "raw_content": "much longer text"},
        ]}


tmp = tempfile.mkdtemp()
collect.CANDIDATES_PATH = os.path.join(tmp, "candidates.json")
out = collect.collect_case_studies(client=DupClient(), max_results=2)
check(len(out) == 1 and out[0]["raw_content"] == "much longer text",
      "same page from two searches: merged, copy with more text kept")
check(len(collect.load_candidates()) == 1 and not os.path.exists(collect.CANDIDATES_PATH + ".tmp"),
      "candidates saved atomically and load back")
with open(collect.CANDIDATES_PATH, "w") as fh:
    fh.write("{ broken")
check(collect.load_candidates() == [], "corrupt candidates file: empty, no crash")
_before = open(collect.CANDIDATES_PATH).read()
check(collect.collect_case_studies(client=EmptyClient()) == []
      and open(collect.CANDIDATES_PATH).read() == _before,
      "nothing found: returns empty and leaves the saved file untouched")
shutil.rmtree(tmp)


# ----------------------------------------------------------------------
print("\n" + "=" * 62)
passed = sum(1 for ok, _ in results if ok)
print(f"  {passed}/{len(results)} failure paths handled")
print("=" * 62)
if passed < len(results):
    print("\nFailed:")
    for ok, label in results:
        if not ok:
            print(f"  - {label}")
    sys.exit(1)
print("\nEvery failure path above was triggered deliberately and handled.")
