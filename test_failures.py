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
print("\n8. The case-study engine meets bad pages and a lying model (Phase 2)")
# ----------------------------------------------------------------------
import casestudy
import library

PAGE = ("GYSEV, the Hungarian-Austrian railway, worked with NTT DATA on track inspection. "
        "Video and LiDAR data from the inspection train were analysed with AI. "
        "The project delivered 20% lower total cost of ownership for track maintenance. "
        "Maintenance time fell by 20% compared with manual inspection. "
        "Published 10 March 2026. ") * 2


def fake_writer(answer):
    return lambda prompt, label: (answer, "fake-model")


good = {"kind": "case_study", "organisation": "GYSEV", "country": "Hungary",
        "title": "GYSEV uses AI to plan track maintenance", "standfirst": "s",
        "results": [
            {"value": "20%", "label": "lower total cost of ownership",
             "quote": "The project delivered 20% lower total cost of ownership for track maintenance."},
            {"value": "35%", "label": "fewer delays", "quote": "Delays fell by 35%."},
            {"value": "20%", "label": "less maintenance time",
             "quote": "Maintenance time went down 20 percent versus manual inspection."}],
        "published_date": "2026-03-10", "published_date_quote": "Published 10 March 2026.",
        "publisher_type": "vendor"}
rec = {"url": "https://uk.nttdata.com/insights/case-studies/gysev", "title": "GYSEV case",
       "publisher": "NTT DATA", "evidence": "vendor", "raw_content": PAGE,
       "retrieved_at": "2026-12-12T10:00:00+00:00"}

item, outcome = casestudy.build_item(rec, good, "fake")
vals = [r["value"] for r in item["results"]] if item else []
check(item and "35%" not in vals, "invented result (35% fewer delays) removed: not on the page")
check(item and len(vals) == 2
      and all(casestudy._norm(r["quote"]) in casestudy._norm(PAGE) for r in item["results"]),
      "paraphrased quote replaced by the page's own sentence")
check(item and item["country"] == "HU" and item["region"] == "europe" and item["year"] == 2026,
      "country from operator list, region Europe, year from the stated date")

liar = dict(good, organisation="Network Rail")
check(casestudy.build_item(rec, liar, "fake")[0] is None,
      "organisation not on the page: rejected")

noresult = dict(good, results=[{"value": "50%", "label": "x", "quote": "y"}], outcome_quote=None)
it2, out2 = casestudy.build_item(rec, noresult, "fake")
check(it2 and it2["type"] == "news" and out2 == "project_update",
      "no verifiable outcome: kept as a project update, not a case study")

abroad = dict(good, organisation="NTT DATA", country="Morocco")
it3, _ = casestudy.build_item(rec, abroad, "fake")
check(it3 and it3["region"] == "other" and it3["country"] is None,
      "country outside Europe: kept out of the Europe filter")

check(casestudy.parse_json("```json\n{\"kind\": \"review\",}\n```") == {"kind": "review"}
      and casestudy.parse_json("I cannot help with that") is None,
      "model wraps JSON in fences or answers in prose: parsed or safely None")

check(casestudy.screen({"url": "https://www.instagram.com/p/x", "title": "Rail", "raw_content": PAGE})
      and casestudy.screen({"url": "https://x.org/a", "title": "A systematic literature review of rail",
                            "raw_content": PAGE})
      and casestudy.screen({"url": "https://x.org/a", "title": "Soil remediation reaches targets",
                            "raw_content": "We reduced contamination by 40% in the track record of our "
                                           "results at many points. " * 20}),
      "rules drop social media, literature reviews, and pages not about railways")

check(casestudy.date_from_html('<meta property="article:published_time" content="2026-04-02T08:00:00Z">')
      == "2026-04-02" and casestudy.date_from_html("<html>no date</html>") is None,
      "publication date read from page metadata; none invented when absent")

tmp = tempfile.mkdtemp()
casestudy.EXTRACT_CACHE_PATH = os.path.join(tmp, "cache.json")
library.LIBRARY_PATH = os.path.join(tmp, "library.json")
_slept = casestudy.time.sleep
casestudy.time.sleep = lambda s: None
calls = []


def counting_writer(prompt, label):
    calls.append(1)
    return json.dumps(good), "fake"


out = casestudy.run(writer=counting_writer, candidates=[dict(rec), dict(rec, url=rec["url"] + "-2")])
casestudy.fetch_html = lambda url: ""
out_again = casestudy.run(writer=counting_writer, candidates=[dict(rec), dict(rec, url=rec["url"] + "-2")])
check(len(calls) == 2 and len(out_again) == 2,
      "second run uses the cache: no extra AI calls")
check(len({i["slug"] for i in out}) == 2, "two items get two different page addresses")


def down_writer(prompt, label):
    raise RuntimeError("No provider could write the extraction.")


before = library.load_library()
casestudy.EXTRACT_CACHE_PATH = os.path.join(tmp, "cache2.json")
check(casestudy.run(writer=down_writer, candidates=[dict(rec, url="https://n.example/z")]) == []
      and library.load_library() == before,
      "every AI provider down: nothing published, library left untouched")
casestudy.time.sleep = _slept
shutil.rmtree(tmp)


# ----------------------------------------------------------------------
print("\n9. Images are missing, broken or logos (Phase 2)")
# ----------------------------------------------------------------------
import images

html = ('<head><meta property="og:image" content="/media/track-inspection.jpg">'
        '<meta property="og:image:width" content="1200"></head>')
url, width = images.og_image(html, "https://www.railwaygazette.com/news/a")
check(url == "https://www.railwaygazette.com/media/track-inspection.jpg" and width == 1200,
      "relative preview image turned into a full address")
check(images.is_bad_image("https://x.com/assets/logo-2024.png")
      and images.is_bad_image("https://x.com/a.jpg", width=300)
      and not images.is_bad_image("https://x.com/photo.jpg", width=1200),
      "logos and small images rejected, real photos kept")

item = {"type": "case_study", "url": "https://x.example/cs", "title": "T",
        "publisher": "X", "industry": "railways", "asset": "Track", "topics": []}
no_page = lambda u: ""
no_stock = lambda q: []
img = images.find_image(item, fetch=no_page, stock=no_stock)
check(img["source"] == "placeholder", "no page image and no stock: designed placeholder, never empty")

stock = lambda q: [{"url": "https://images.pexels.com/1.jpg", "source": "stock",
                    "credit": "Photo by A on Pexels", "credit_url": "https://pexels.com/1", "alt": q},
                   {"url": "https://images.pexels.com/2.jpg", "source": "stock",
                    "credit": "Photo by B on Pexels", "credit_url": "https://pexels.com/2", "alt": q}]
img = images.find_image(item, fetch=lambda u: '<meta property="og:image" content="https://x.example/logo.png">',
                        stock=stock)
check(img["source"] == "stock" and img["credit"].startswith("Photo by") and len(img["alternatives"]) == 1,
      "page image is a logo: stock photo used, credited, alternatives kept for the editor")

_get = images.requests.get
images.requests.get = lambda *a, **k: (_ for _ in ()).throw(requests.ConnectionError("x"))
check(images.openverse_search("railway track") == [],
      "stock library unreachable or over its limit: returns empty, placeholder follows")
images.requests.get = _get

images.STOCK_CACHE_PATH = os.path.join(tempfile.mkdtemp(), "stock.json")
_calls = []
images.openverse_search = lambda q, n=20: (_calls.append(q) or
                                           [{"url": f"https://p.example/{i}.jpg", "source": "stock",
                                             "credit": "Photo: A, CC BY 2.0", "credit_url": "u",
                                             "alt": q} for i in range(5)])
images.stock_search("railway track"); images.stock_search("railway track")
check(len(_calls) == 1, "each photo theme searched once, then served from the saved file")
check(images.stock_query({"title": "Monitoring railway bridges as trains pass"}) == "railway bridge"
      and images.stock_query({"title": "Something else"}) == "train railway",
      "photo theme chosen from the item's subject")

ai_item = dict(item, type="ai_article")
img = images.find_image(ai_item, fetch=lambda u: '<meta property="og:image" content="https://x.example/p.jpg">',
                        stock=stock)
check(img["source"] == "stock", "AI articles never borrow a source site's image")

_key = os.environ.pop("PEXELS_API_KEY", None)
check(images.pexels_search("railway") == [], "no Pexels key: returns empty, no crash")
if _key:
    os.environ["PEXELS_API_KEY"] = _key

tmp = tempfile.mkdtemp()
library.LIBRARY_PATH = os.path.join(tmp, "library.json")
library.save_library([dict(item), dict(item, url="https://x.example/2", title="U")])
out = images.run(fetch=no_page, stock=no_stock)
check(len(out) == 2 and all(i.get("image") for i in library.load_library()),
      "every library item ends up with an image")
shutil.rmtree(tmp)


# ----------------------------------------------------------------------
print("\n10. The article writer and the online save misbehave (Phase 2)")
# ----------------------------------------------------------------------
import generate

case_item = {"slug": "cs-x", "title": "ProRail inspects all NS90 sleepers in 11 days",
             "organisation": "ProRail", "country": "NL", "published_at": "2026-03-10",
             "publisher": "RailTech", "evidence": "press", "url": "https://railtech.com/x",
             "results": [{"value": "11 days", "label": "to inspect every sleeper",
                          "quote": "Within 11 days, all NS90 sleepers were inspected."}],
             "sources": [{"accessed_at": "2026-12-12"}]}
ev = generate.evidence_block([case_item])
check("http" not in ev and "[1]" in ev, "evidence sent to the AI is numbered and has no web addresses")

good_answer = ("TITLE: ProRail checks every sleeper in 11 days\nSTANDFIRST: A fast inspection.\n"
               "IMAGE KEYWORDS: railway track\nBODY:\nProRail inspected all NS90 sleepers within 11 days [1]. "
               "The work used cameras on a measuring train to find cracks quickly [1].")
lying_answer = good_answer.replace("within 11 days [1]", "within 9 days [3]")
draft, msg = generate.generate("digest", [case_item], writer=lambda p, l: (good_answer, "fake"),
                               image_finder=lambda i: {"url": None, "source": "placeholder"})
check(draft and draft["status"] == "draft" and draft["checks"]["ok"],
      "good draft: status 'draft' (never published by the writer), all checks pass")
bad, _ = generate.generate("digest", [case_item], writer=lambda p, l: (lying_answer, "fake"),
                           image_finder=lambda i: {"url": None, "source": "placeholder"})
check(bad and bad["checks"]["invalid_refs"] == [3] and "9" in bad["checks"]["unknown_numbers"],
      "invented number and a citation to a source that does not exist: both flagged")
check(generate.generate("digest", [case_item], writer=lambda p, l: ("I cannot do that", "fake"))[0] is None,
      "answer in the wrong layout: no draft, clear message")
check(generate.generate("trend", [case_item], writer=lambda p, l: (good_answer, "fake"))[0] is None,
      "too few case studies for the chosen format: refused before any AI call")

def _down(p, l):
    raise RuntimeError("No provider could write this")
check(generate.generate("digest", [case_item], writer=_down)[0] is None,
      "every AI provider down: no draft, no crash")

_tok = os.environ.pop("GITHUB_TOKEN", None)
tmp = tempfile.mkdtemp()
ok, note = library.save_articles([draft], "test", path=os.path.join(tmp, "a.json"))
check(ok and "not online" in note, "no GitHub token: saved on this computer, says so")
check(library.push_remote("library.json", [], "x")[0] is False, "no GitHub token: online write refused politely")
os.environ["GITHUB_TOKEN"] = "fake-token"
_put = library.requests.put
_get2 = library.requests.get
library.requests.get = lambda *a, **k: (_ for _ in ()).throw(requests.ConnectionError("down"))
okr, msgr = library.push_remote("articles.json", [draft], "x")
check(okr is False and "Could not reach GitHub" in msgr, "GitHub unreachable: write fails with a clear message, no crash")
check(library.fetch_remote("library.json") is None, "GitHub unreachable: reading online library returns nothing, no crash")
class _R:
    def __init__(self, code): self.status_code = code
    def json(self): return {}
    def raise_for_status(self):
        e = requests.HTTPError("x"); e.response = self; raise e
library.requests.get = lambda *a, **k: _R(404)
okr, msgr = library.push_remote("articles.json", [draft], "x")
check(okr is False and "404" in msgr and "Repository access" in msgr,
      "token cannot see the repo (404): message says exactly which token setting to fix")
library.requests.get = _get2
library.requests.put = _put
os.environ.pop("GITHUB_TOKEN", None)
if _tok:
    os.environ["GITHUB_TOKEN"] = _tok
shutil.rmtree(tmp)


# ----------------------------------------------------------------------
print("\n11. The daily job and the brief misbehave (Phase 2)")
# ----------------------------------------------------------------------
import build_library
from ui import components as _c

ok_, why_ = build_library.safe_to_publish([], [{"type": "case_study"}] * 20)
check(not ok_, "new library with no case studies: not published")
ok_, why_ = build_library.safe_to_publish([{"type": "case_study"}] * 5, [{"type": "case_study"}] * 30)
check(not ok_ and "bad run" in why_, "library shrank from 30 to 5: not published, yesterday's stays up")
ok_, _ = build_library.safe_to_publish([{"type": "case_study"}] * 28, [{"type": "case_study"}] * 30)
check(ok_, "normal day (28 vs 30): published")

def _boom():
    raise RuntimeError("search quota used up")
_saved = (build_library.search, build_library.case_studies, build_library.pictures, build_library.brief)
build_library.search = build_library.case_studies = build_library.pictures = _boom
build_library.brief = lambda: _boom()
import io, contextlib
_buf = io.StringIO()
with contextlib.redirect_stdout(_buf), contextlib.redirect_stderr(io.StringIO()):
    code = build_library.main(["--no-push"])
out = _buf.getvalue()
check(code == 0 and out.count("FAILED") == 4 and "Summary" in out,
      "every step fails: each failure reported, the run still finishes with a summary")
build_library.search, build_library.case_studies, build_library.pictures, build_library.brief = _saved

tmp = tempfile.mkdtemp()
_ff = library.fetch_file
_tok = os.environ.get("GITHUB_TOKEN")
library.fetch_file = lambda name: b"{not json" if "seen" in name else (b'{"a": 1}' if "stock" in name else None)
got = library.pull_caches(tmp)
check(got == ["stock_cache.json"] and not os.path.exists(os.path.join(tmp, "seen.json")),
      "damaged cache file online: not installed; good one is")
with open(os.path.join(tmp, "candidates.json"), "w") as fh:
    fh.write("[]")
library.fetch_file = lambda name: b'["online"]'
library.pull_caches(tmp)
check(open(os.path.join(tmp, "candidates.json")).read() == "[]",
      "local cache file present: never overwritten by the online copy")
library.fetch_file = _ff

_fr = library.fetch_remote
library.fetch_remote = lambda name: None
check(library.load_brief(os.path.join(tmp, "missing.json")) is None, "no brief anywhere: None, page shows 'No brief yet'")
with open(os.path.join(tmp, "b.json"), "w") as fh:
    fh.write("{broken")
library.fetch_remote = lambda name: [{"markdown": "## Online brief"}]
check((library.load_brief(os.path.join(tmp, "b.json")) or {}).get("markdown") == "## Online brief",
      "local brief damaged: online brief shown instead")
library.fetch_remote = _fr
shutil.rmtree(tmp)

library.fetch_remote = lambda name: [{"markdown": "online", "built_at": "2026-12-15T00:30:00+00:00"}]
_tmpb = tempfile.mkdtemp()
library.save_brief({"markdown": "laptop", "built_at": "2026-12-14T16:00:00+00:00"}, os.path.join(_tmpb, "b.json"))
check(library.load_brief(os.path.join(_tmpb, "b.json"))["markdown"] == "online",
      "laptop copy older than the morning job's: the newer online brief is shown")
library.save_brief({"markdown": "laptop", "built_at": "2026-12-16T09:00:00+00:00"}, os.path.join(_tmpb, "b.json"))
check(library.load_brief(os.path.join(_tmpb, "b.json"))["markdown"] == "laptop",
      "laptop copy newer (you just rebuilt): the laptop's brief is shown")
library.fetch_remote = _fr
shutil.rmtree(_tmpb)


html_ = _c.md_to_html("<script>x</script> [ok](https://a.org/x?a=1&b=2) [bad](javascript:alert(1))")
check("<script>" not in html_ and 'href="https://a.org' in html_ and 'href="javascript' not in html_,
      "brief text: HTML escaped, web links clickable, javascript links not")

opts = generate._with_source_photos(
    {"url": "https://stock/b.jpg", "source": "stock", "alternatives": [{"url": "https://stock/c.jpg"}]},
    [{"image": {"url": "https://site/og.jpg", "source": "og"}},
     {"image": {"url": "https://stock/a.jpg", "source": "stock"}}])
check(opts["url"] == "https://stock/a.jpg" and "https://site/og.jpg" not in str(opts),
      "article pictures: case study's licensed photo first, source site's own image never reused")


from ui.pages import brief as _brief_page
_md = ("# IMA Daily Intelligence Brief\n**14 Dec**\n\n## At a glance\nSummary.\n\n## Facilities Management\n"
       "**Story A**\nPub | 1 Dec\n\nText.\n\n[Read the original](https://a.org/1)\n\n**Story B**\nPub | 2 Dec\n\n"
       "Text.\n\n[Read the original](https://a.org/2)\n\n## Themes\nNo pattern.")
_secs = _brief_page.split_sections(_md)
check(list(_secs) == ["At a glance", "Facilities Management", "Themes"]
      and len(_brief_page.split_stories(_secs["Facilities Management"])) == 2,
      "brief split into sections and stories; title line dropped")
check(_brief_page.split_sections("A brief in an unexpected layout, no headings") == {},
      "brief in an unexpected layout: no sections found, page shows it whole instead of nothing")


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
