"""
casestudy.py - turn candidate web pages into verified case studies (S13).

Input:  data/candidates.json   (written by collect.py --case-studies)
Output: data/library.json      (case studies + project updates)

Five steps, and who does each:

  1. SCREEN   Python rules     cheap; drops social media, reviews, pages
                               not about railways, pages with no result
  2. EXTRACT  AI, one call     reads ONE page, decides if it is a case
              per page         study, fills the template from that page only
  3. VERIFY   Python           every number and quote must be on the page,
                               the organisation must be on the page,
                               the country must be a real European country
  4. GRADE    Python           evidence label from who published the page
  5. SCORE    Python           evidence 40% + results 25% + freshness 20%
                               + topic 15%

The AI never decides alone. It proposes; Python checks against the page
text and throws away anything it cannot find there.

Run:
  python casestudy.py --screen-only   rules only, no AI calls, shows reasons
  python casestudy.py --limit 10      try the AI on 10 pages first
  python casestudy.py                 full run (cached: re-runs are free)
  python casestudy.py --report        print the library, no AI calls
"""

from __future__ import annotations

import json
import os
import re
import time
import unicodedata
from collections import Counter
from datetime import date, datetime, timezone
from urllib.parse import urlparse

import requests

import collect
import library
import process
import sources

_HERE = os.path.dirname(os.path.abspath(__file__))
EXTRACT_CACHE_PATH = os.path.join(_HERE, "data", "extract_cache.json")

PAGE_TEXT_LIMIT = 7_000   # characters sent to the AI per page (~2k tokens)
MAX_AI_CALLS = 70         # per run; a re-run continues where this stopped
CALL_PAUSE = 4            # seconds between AI calls, to stay under rate limits
FETCH_TIMEOUT = 12


# ======================================================================
#  Text helpers
# ======================================================================

def _norm(text: str | None) -> str:
    """Lower case, one kind of quote and dash, single spaces.

    Pages and models write the same sentence with different apostrophes,
    dashes and spaces. Comparing normalised text stops a real quote from
    failing on a curly quote.
    """
    if not text:
        return ""
    t = unicodedata.normalize("NFKC", text)
    t = (t.replace("’", "'").replace("‘", "'")
          .replace("“", '"').replace("”", '"')
          .replace("–", "-").replace("—", "-").replace("‑", "-")
          .replace("­", "").replace(" ", " "))
    return re.sub(r"\s+", " ", t).strip().lower()


def _sentences(text: str) -> list[str]:
    """Sentences, also cut at line breaks so list items stay separate."""
    out = []
    for line in (text or "").splitlines():
        flat = re.sub(r"\s+", " ", line).strip()
        out.extend(s.strip() for s in re.split(r"(?<=[.!?])\s+", flat) if s.strip())
    return out


_WORD_RE = re.compile(r"[a-z0-9]+")


def _words(text: str) -> set[str]:
    return {w for w in _WORD_RE.findall(_norm(text)) if len(w) > 2 or w.isdigit()}


def slugify(text: str, max_len: int = 60) -> str:
    t = unicodedata.normalize("NFKD", text or "").encode("ascii", "ignore").decode()
    t = re.sub(r"[^a-zA-Z0-9]+", "-", t).strip("-").lower()
    return t[:max_len].rstrip("-") or "item"


# ======================================================================
#  Step 1 - SCREEN (rules, no AI)
# ======================================================================

SKIP_HOSTS = ("instagram.com", "facebook.com", "linkedin.com", "x.com",
              "twitter.com", "youtube.com", "reddit.com", "pinterest.com",
              "tiktok.com", "wikipedia.org")

# Titles that announce something other than a case study.
NOT_CASE_TITLE = re.compile(
    r"\b(systematic|literature) review\b|\breview of\b|\ba review\b|\bsurvey of\b"
    r"|\ba survey\b|\bstate of the art\b|\boverview of\b|\bguides?\b|\bresources\b"
    r"|\bwebinar\b|\bpodcast\b|\bcareers?\b|\bjobs?\b|\bvacanc|\btender\b"
    r"|\bcall for (papers|proposals)\b|\bagenda\b|\bregistration\b"
    # annual reports, plans, FAQs, portals: long, and rarely one project
    r"|\b(integrated|interim|annual) report\b|\bdelivery plan\b|\bfaq\b"
    r"|\bfrequently asked\b|\bportal\b|\bdeliverables\b|\s-\s\w+ news\b"
    # opinion pieces: "five ways", "four lessons", "how operators can"
    r"|\b\d+ ways\b|\b(four|five|six|seven|three) (ways|lessons)\b|\bhow (rail|operators|to)\b"
    r"|\bwhy\b|\bthe future of\b|\bthe route to\b",
    re.I,
)

# Academic method papers: they test an algorithm, not an organisation's
# project. The AI dropped every one of these in the first trial, so
# screening them out saves calls. A title that says "case study" stays in.
ACADEMIC_METHOD_TITLE = re.compile(
    r"\b(problem|algorithm|optimi[sz](ation|ed|ing)|scheduling|stochastic|"
    r"simulated annealing|framework|approach|model(l)?ing|formulation|"
    r"tutorial|heuristic|neural|deep learning|machine learning-based)\b", re.I)

# Words that suggest the page reports what happened.
RESULT_SIGNALS = ("case study", "case-study", "pilot", "trial", "deployed",
                  "deployment", "implemented", "rolled out", "results",
                  "reduced", "reduction", "saving", "savings", "improved",
                  "increase", "decrease", "%", "achieved", "lower", "fewer")


_MD_LINK = re.compile(r"!?\[([^\]]*)\]\([^)]*\)")
_MD_BARE_URL = re.compile(r"\(https?://[^)]*\)|https?://\S+")


def clean_markdown(text: str) -> str:
    """Plain text from pages that arrive as Markdown.

    Some sites (case-studies.ai among them) send their text with **stars**,
    [links](https://...) and ### headings. Left in, those end up inside the
    quotes we show. Line breaks are kept: they separate list items, which
    must not run together into one giant "sentence".
    """
    # [text](url) -> " text "; footnote links like [1](#source-1) vanish.
    t = _MD_LINK.sub(lambda m: "" if m.group(1).strip().isdigit() else f" {m.group(1)} ", text or "")
    t = _MD_BARE_URL.sub("", t)
    t = re.sub(r"[*_`]{1,3}", "", t)
    t = re.sub(r"(?m)^\s{0,3}(#{1,6}|>|[-+•]|\d+[.)])\s+", "", t)
    t = re.sub(r"[ \t]+", " ", t)
    return t


def _page_text(rec: dict) -> str:
    return clean_markdown(rec.get("raw_content") or rec.get("summary") or "")


_STRONG_RAIL = ("railway", "rail ", "rail-", "railroad", "train", "rolling stock",
                "locomotive", "metro", "tram", "infrastructure manager")


def rail_hits(text: str) -> int:
    """How many railway words appear. 0 unless at least one is unmistakably
    railway: "track" or "points" alone also mean "track record" and "points"."""
    t = f" {_norm(text)} "
    if not any(k in t for k in _STRONG_RAIL):
        return 0
    return sum(1 for k in sources.RAIL_KEYWORDS if k in t)


def screen(rec: dict) -> str | None:
    """None if the page may be a railway case study; else the reason to drop."""
    url = rec.get("url") or ""
    host = urlparse(url).netloc.lower().removeprefix("www.")
    if any(host == h or host.endswith("." + h) for h in SKIP_HOSTS):
        return "social media or encyclopedia"
    title = rec.get("title") or ""
    if NOT_CASE_TITLE.search(title):
        return "review, guide, event or job page"
    if (rec.get("evidence") == "peer_reviewed" or ".edu" in host or "pmc.ncbi" in host) \
            and ACADEMIC_METHOD_TITLE.search(title) and "case study" not in title.lower():
        return "academic method paper"
    text = _page_text(rec)
    if len(text) < 300:
        return "no page text"
    # Pages that are mostly menus: few real sentences.
    real = [x for x in _sentences(text[:8000]) if len(x.split()) >= 8]
    if len(real) < 5:
        return "page text is mostly menus"
    if rail_hits(f"{title} {text[:6000]}") < 2:
        return "not about railways"
    low = _norm(text)
    if sum(1 for s in RESULT_SIGNALS if s in low) < 2:
        return "no sign of a result"
    return None


# ======================================================================
#  Fetching a page directly (for pages Tavily returned without text)
# ======================================================================

_SCRIPT_RE = re.compile(r"<(script|style|noscript|svg)[^>]*>.*?</\1>", re.S | re.I)


def fetch_html(url: str) -> str:
    """Raw HTML, or "" on any failure. Never raises."""
    try:
        headers = dict(collect.HEADERS, Accept="text/html,application/xhtml+xml,*/*;q=0.8")
        r = requests.get(url, headers=headers, timeout=FETCH_TIMEOUT)
        r.raise_for_status()
        if "html" not in r.headers.get("Content-Type", "html"):
            return ""
        return r.text
    except Exception:
        return ""


def html_to_text(html: str) -> str:
    return collect.strip_html(_SCRIPT_RE.sub(" ", html or ""))


_META_DATE_RE = [
    re.compile(r'<meta[^>]+(?:property|name|itemprop)=["\'](?:article:published_time|'
               r'og:published_time|datePublished|date|dc\.date|pubdate|publish-date)["\']'
               r'[^>]*content=["\']([^"\']+)["\']', re.I),
    re.compile(r'<meta[^>]+content=["\']([^"\']+)["\'][^>]*(?:property|name|itemprop)=["\']'
               r'(?:article:published_time|datePublished|date|pubdate)["\']', re.I),
    re.compile(r'"datePublished"\s*:\s*"([^"]+)"', re.I),
    re.compile(r'<time[^>]+datetime=["\']([^"\']+)["\']', re.I),
]


def date_from_html(html: str) -> str | None:
    """Publication date from the page's own metadata, or None."""
    for rx in _META_DATE_RE:
        m = rx.search(html or "")
        if m:
            m2 = re.match(r"(\d{4})-(\d{2})-(\d{2})", m.group(1).strip())
            if m2:
                try:
                    d = date(int(m2.group(1)), int(m2.group(2)), int(m2.group(3)))
                    if 2000 <= d.year <= date.today().year:
                        return d.isoformat()
                except ValueError:
                    continue
    return None


# ======================================================================
#  Step 2 - EXTRACT (AI, one call per page)
# ======================================================================

EXTRACT_PROMPT = """You read ONE web page and decide whether it is a CASE STUDY. Then you fill a template using ONLY the page text.

A case study must have all four:
1. a named organisation that did the work (a railway operator, infrastructure manager or company)
2. a problem or starting point
3. what was done
4. an outcome: a measured result, or a clearly stated outcome

RULES
- Use only the page text below. Never add facts, numbers, names or dates from anywhere else.
- Copy numbers exactly as written on the page.
- Every result needs "quote": the exact sentence from the page that states it, copied word for word.
- If something is not on the page, use null (or [] for lists). Do not guess.
- Literature reviews, surveys, product pages, adverts, event pages, job ads and policy papers are NOT case studies.
- title (max 12 words), standfirst, context, challenge, approach: your own plain English, 1-2 sentences each, only from the page.
- lessons: only a lesson the page itself states, otherwise null.
- published_date: only if the page states when it was published or posted (YYYY-MM-DD); copy that line into published_date_quote.
- publisher_type: who published THIS page - vendor (sells the solution), operator (railway or infrastructure manager), consultant, press (journalist), eu_research, peer_reviewed (journal paper), association, other.
- kind: case_study, project_update (organisation and work but no outcome yet), review, news, product_page or other.

Return JSON only - no markdown fences, no commentary - in exactly this shape:
{"kind": "", "reason": "", "organisation": null, "partners": [], "country": null, "asset": null, "technologies": [], "title": null, "standfirst": null, "context": null, "challenge": null, "approach": null, "lessons": null, "outcome_quote": null, "results": [{"value": "", "label": "", "quote": ""}], "published_date": null, "published_date_quote": null, "project_year": null, "publisher_type": "other"}

PAGE URL: <<URL>>
PUBLISHER (from the web address): <<PUBLISHER>>
PAGE TITLE: <<TITLE>>
PAGE TEXT:
<<TEXT>>
"""


def build_prompt(rec: dict) -> str:
    return (EXTRACT_PROMPT
            .replace("<<URL>>", rec.get("url") or "")
            .replace("<<PUBLISHER>>", rec.get("publisher") or "unknown")
            .replace("<<TITLE>>", rec.get("title") or "")
            .replace("<<TEXT>>", _page_text(rec)[:PAGE_TEXT_LIMIT]))


def parse_json(text: str | None) -> dict | None:
    """The model's JSON, even wrapped in fences or with a trailing comma.
    None if there is no usable object. Never raises."""
    if not text:
        return None
    start, end = text.find("{"), text.rfind("}")
    if start < 0 or end <= start:
        return None
    blob = text[start:end + 1]
    for attempt in (blob, re.sub(r",\s*([}\]])", r"\1", blob)):
        try:
            data = json.loads(attempt)
            return data if isinstance(data, dict) else None
        except json.JSONDecodeError:
            continue
    return None


def _load_cache() -> dict:
    try:
        with open(EXTRACT_CACHE_PATH, encoding="utf-8") as fh:
            data = json.load(fh)
        return data if isinstance(data, dict) else {}
    except (OSError, json.JSONDecodeError):
        return {}


def _save_cache(cache: dict) -> None:
    os.makedirs(os.path.dirname(EXTRACT_CACHE_PATH), exist_ok=True)
    tmp = EXTRACT_CACHE_PATH + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(cache, fh, ensure_ascii=False, indent=1)
    os.replace(tmp, EXTRACT_CACHE_PATH)


def extract(rec: dict, writer=None) -> tuple[dict | None, str | None]:
    """(parsed template, model) for one page, or (None, None).

    writer(prompt, label) -> (text, model) is analyse._write by default;
    tests pass a fake. Never raises.
    """
    if writer is None:
        import analyse
        writer = analyse._write
    try:
        text, model = writer(build_prompt(rec), "extraction")
    except Exception as e:
        print(f"      AI unavailable: {e}")
        return None, None
    return parse_json(text), model


# ======================================================================
#  Step 3 - VERIFY (Python checks the AI against the page)
# ======================================================================

_NUM_RE = re.compile(r"\d+(?:[.,]\d+)*")


def _value_on_page(value: str, page_norm: str) -> bool:
    nums = _NUM_RE.findall(value or "")
    if not nums:
        v = _norm(value)
        return bool(v) and v in page_norm
    return all(re.search(r"(?<![\d.,])" + re.escape(n) + r"(?![\d])", page_norm)
               for n in nums)


def verify_results(results, page_text: str) -> list[dict]:
    """Keep only results whose number AND sentence are really on the page.

    If the model paraphrased the sentence, we look for the page sentence
    that holds the same number and most of the same words, and show THAT
    sentence instead. The quote on the site is always the page's own words.
    """
    page_norm = _norm(page_text)
    sentences = _sentences(page_text)
    kept = []
    for r in results or []:
        if not isinstance(r, dict):
            continue
        value = str(r.get("value") or "").strip()
        label = str(r.get("label") or "").strip()
        quote = str(r.get("quote") or "").strip()
        if not value or not label or not _value_on_page(value, page_norm):
            continue
        if quote and _norm(quote) in page_norm:
            real = quote
        else:
            # Match on the model's quote OR its label, whichever fits better:
            # a paraphrase often keeps the label's key words.
            wants = [w for w in (_words(quote), _words(label)) if w]
            real, best = None, 0.0
            for s in sentences:
                if not _value_on_page(value, _norm(s)):
                    continue
                sw = _words(s)
                overlap = max((len(w & sw) / len(w) for w in wants), default=0.0)
                if overlap > best:
                    real, best = s, overlap
            if real is None or best < 0.5:
                continue
        kept.append({"value": value, "label": label, "quote": real[:400], "source_n": 1})
    return kept[:6]


def verify_quote(quote: str | None, page_text: str) -> str | None:
    if quote and len(quote) > 15 and _norm(quote) in _norm(page_text):
        return quote.strip()[:400]
    return None


def verify_organisation(org: str | None, page_text: str) -> str | None:
    """The organisation must be named on the page (or its first long word)."""
    if not org or not isinstance(org, str):
        return None
    page_norm = _norm(page_text)
    if _norm(org) in page_norm:
        return org.strip()
    core = [w for w in re.findall(r"[A-Za-zÀ-ž]{4,}", org)]
    if core and _norm(core[0]) in page_norm:
        return org.strip()
    return None


def resolve_country(org: str | None, country: str | None, page_text: str) -> str | None:
    """ISO code of a European country, or None.

    The operator wins: "ProRail" means the Netherlands whatever else the
    page mentions. Then the country the AI named, if it is European.
    """
    for name in (org or "",):
        n = _norm(name)
        for op, iso in sources.OPERATOR_COUNTRY.items():
            if op and re.search(r"(?<![a-z])" + re.escape(op) + r"(?![a-z])", n):
                return iso
    # "metro operator of Porto, Portugal": the country is in the name itself.
    on = f" {_norm(org)} "
    for iso, name in sources.EUROPE_COUNTRIES.items():
        if re.search(r"(?<![a-z])" + re.escape(_norm(name)) + r"(?![a-z])", on):
            return iso
    c = _norm(country)
    if c:
        for iso, name in sources.EUROPE_COUNTRIES.items():
            if c == _norm(name) or c == iso.lower():
                return iso
        if c in sources.COUNTRY_ALIASES:
            return sources.COUNTRY_ALIASES[c]
        return "NON_EUROPE"
    # No country named: try operators mentioned on the page itself.
    page = f" {_norm(page_text[:6000])} "
    for op, iso in sources.OPERATOR_COUNTRY.items():
        if len(op) > 3 and re.search(r"(?<![a-z])" + re.escape(op) + r"(?![a-z])", page):
            return iso
    return None


def verify_date(published: str | None, quote: str | None, page_text: str) -> str | None:
    """A date the AI read off the page, only if that line is on the page."""
    if not published or not isinstance(published, str):
        return None
    m = re.match(r"(\d{4})-(\d{2})-(\d{2})", published)
    if not m or not verify_quote(quote, page_text):
        return None
    try:
        d = date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
    except ValueError:
        return None
    return d.isoformat() if 2000 <= d.year <= date.today().year else None


# ======================================================================
#  Steps 4 and 5 - GRADE and SCORE
# ======================================================================

def evidence_for(rec: dict, ai_publisher_type: str | None) -> str:
    """Known domain wins. Unknown domain: the AI's reading of who published it."""
    if rec.get("evidence"):
        return rec["evidence"]
    if ai_publisher_type in sources.EVIDENCE_LABELS:
        return ai_publisher_type
    return "other"


def score_case_study(item: dict) -> tuple[float, str]:
    label, rank = sources.EVIDENCE_LABELS.get(item["evidence"], ("Other source", 8))
    ev = (9 - rank) / 8                                   # rank 1 -> 1.0
    res = min(len(item.get("results") or []), 3) / 3
    fresh = {2026: 1.0, 2025: 0.6}.get(item.get("year"), 0.3 if not item.get("year") else 0.2)
    _, strength, words = process.assign_topic({"title": item.get("title", ""),
                                               "summary": " ".join(filter(None, [
                                                   item.get("standfirst"), item.get("approach")]))})
    score = round(0.40 * ev + 0.25 * res + 0.20 * fresh + 0.15 * strength, 3)
    reason = (f"{label} | {len(item.get('results') or [])} verified result(s) | "
              f"{item.get('year') or 'year not stated'} | topic {strength:.2f}")
    return score, reason


# ======================================================================
#  Putting it together
# ======================================================================

def build_item(rec: dict, data: dict, model: str | None) -> tuple[dict | None, str]:
    """(library item, outcome) from one candidate and its extraction.

    outcome is "case_study", "project_update", or the reason it was dropped.
    """
    page = _page_text(rec)
    kind = str(data.get("kind") or "other").lower()
    if kind not in ("case_study", "project_update"):
        return None, f"AI: {kind} - {str(data.get('reason') or '')[:80]}"

    org = verify_organisation(data.get("organisation"), page)
    if not org:
        return None, "organisation not named on the page"

    results = verify_results(data.get("results"), page)
    outcome = verify_quote(data.get("outcome_quote"), page)
    if kind == "case_study" and not results and not outcome:
        kind = "project_update"          # the outcome could not be verified

    iso = resolve_country(org, data.get("country"), page)
    region = "europe" if iso and iso != "NON_EUROPE" else ("other" if iso else None)
    if iso == "NON_EUROPE":
        iso = None

    published = (rec.get("published_at")
                 or verify_date(data.get("published_date"), data.get("published_date_quote"), page))
    year = int(published[:4]) if published else rec.get("year_hint")

    evidence = evidence_for(rec, str(data.get("publisher_type") or "").lower())
    title = (data.get("title") or rec.get("title") or "").strip()
    retrieved = (rec.get("retrieved_at") or "")[:10] or date.today().isoformat()

    item = {
        "id": None, "slug": None,
        "type": "case_study" if kind == "case_study" else "news",
        "subtype": None if kind == "case_study" else "project_update",
        "title": title,
        "standfirst": (data.get("standfirst") or "").strip(),
        "industry": "railways" if rail_hits(f"{title} {page[:6000]}") >= 2 else None,
        "region": region,
        "country": iso,
        "year": year,
        "published_at": published,
        "topics": [],
        "image": None,                                   # S14
        "status": "published",
        "organisation": org,
        "partners": [p for p in (data.get("partners") or []) if isinstance(p, str)][:5],
        "asset": data.get("asset"),
        "technologies": [t for t in (data.get("technologies") or []) if isinstance(t, str)][:6],
        "context": data.get("context"),
        "challenge": data.get("challenge"),
        "approach": data.get("approach"),
        "lessons": data.get("lessons"),
        "outcome_quote": outcome,
        "results": results,
        "evidence": evidence,
        "corroborated": False,
        "project_year": data.get("project_year") if isinstance(data.get("project_year"), int) else None,
        "url": rec.get("url"),
        "publisher": rec.get("publisher"),
        "sources": [{
            "n": 1,
            "title": rec.get("title"),
            "publisher": rec.get("publisher"),
            "url": rec.get("url"),
            "published_at": published,
            "accessed_at": retrieved,
            "evidence": evidence,
        }],
        "extracted_by": model,
    }
    topic, _, _ = process.assign_topic({"title": title, "summary": item["standfirst"]})
    item["topics"] = [topic] if topic else []
    item["score"], item["score_reason"] = score_case_study(item)
    return item, kind


def assign_ids(items: list[dict]) -> None:
    """Stable, readable, unique slugs: cs-2026-gysev-track-inspection..."""
    used: set[str] = set()
    for it in items:
        prefix = "cs" if it["type"] == "case_study" else "pu"
        base = f"{prefix}-{it.get('year') or 'nd'}-{slugify(it.get('organisation'), 20)}-{slugify(it.get('title'), 40)}"
        slug, n = base, 2
        while slug in used:
            slug, n = f"{base}-{n}", n + 1
        used.add(slug)
        it["id"] = it["slug"] = slug


def mark_corroborated(items: list[dict]) -> None:
    """Same organisation reported by two different websites -> corroborated."""
    by_org: dict[str, set[str]] = {}
    for it in items:
        host = urlparse(it.get("url") or "").netloc.lower().removeprefix("www.")
        by_org.setdefault(_norm(it.get("organisation")), set()).add(host)
    for it in items:
        it["corroborated"] = len(by_org.get(_norm(it.get("organisation")), set())) > 1


def run(limit: int | None = None, screen_only: bool = False, writer=None,
        candidates: list[dict] | None = None, save: bool = True) -> list[dict]:
    candidates = candidates if candidates is not None else collect.load_candidates()
    if not candidates:
        print("No candidates. Run: python collect.py --case-studies")
        return []

    # Pages Tavily returned without text: try fetching them ourselves -
    # ONCE. The attempt is remembered in candidates.json, so later runs
    # don't spend 12 seconds per page re-trying pages that never load.
    fetched = tried = 0
    for rec in candidates:
        if (not rec.get("raw_content") and not rec.get("fetch_tried")
                and rail_hits(f"{rec.get('title')} {rec.get('summary')}") >= 1):
            tried += 1
            rec["fetch_tried"] = True
            text = html_to_text(fetch_html(rec.get("url") or ""))
            if len(text) > 300:
                rec["raw_content"] = text[:collect.RAW_CONTENT_LIMIT]
                fetched += 1
    if tried:
        print(f"Fetched page text directly for {fetched} of {tried} pages.\n")
        if save:
            collect._save_candidates(candidates)

    drops = Counter()
    passed = []
    for rec in candidates:
        reason = screen(rec)
        if reason:
            drops[f"rules: {reason}"] += 1
        else:
            passed.append(rec)
    print(f"Rule screen: {len(passed)} of {len(candidates)} pages go to the AI")
    for reason, n in drops.most_common():
        print(f"   {n:>3}  {reason}")
    if screen_only:
        print("\nPages that passed:")
        for rec in passed:
            print(f"   - {rec.get('publisher')}: {(rec.get('title') or '')[:85]}")
        return []

    # Most promising first, so a limited run spends its calls well:
    # titles that say "case study", then known good publishers, then the rest.
    ev_rank = {k: r for k, (_, r) in sources.EVIDENCE_LABELS.items()}

    def priority(rec):
        t = (rec.get("title") or "").lower()
        return (0 if "case stud" in t else 1,
                ev_rank.get(rec.get("evidence"), 9) if rec.get("evidence") != "peer_reviewed" else 8)
    passed.sort(key=priority)

    if limit:
        passed = passed[:limit]

    cache = _load_cache()
    items, outcomes, ai_calls = [], Counter(), 0
    print(f"\nExtracting {len(passed)} pages (cached pages cost nothing):")
    for i, rec in enumerate(passed, 1):
        key = collect._norm_url(rec.get("url") or "")
        hit = cache.get(key)
        if hit and isinstance(hit.get("data"), dict):
            data, model = hit["data"], hit.get("model")
        else:
            if ai_calls >= MAX_AI_CALLS:
                outcomes["not reached this run (re-run to continue)"] += 1
                continue
            if ai_calls:
                time.sleep(CALL_PAUSE)
            data, model = extract(rec, writer)
            ai_calls += 1
            if data is None:
                outcomes["AI gave no usable answer (will retry next run)"] += 1
                print(f"   {i:>3}. [no answer] {(rec.get('title') or '')[:70]}", flush=True)
                continue
            cache[key] = {"data": data, "model": model,
                          "at": datetime.now(timezone.utc).isoformat(timespec="seconds")}
            if save:
                _save_cache(cache)
        item, outcome = build_item(rec, data, model)
        outcomes[outcome if item else f"dropped: {outcome}"] += 1
        tag = {"case_study": "CASE", "project_update": "UPDT"}.get(outcome, "drop")
        print(f"   {i:>3}. [{tag}] {(rec.get('title') or '')[:70]}", flush=True)
        if item:
            items.append(item)

    # Dates still missing: read the page's own metadata, for survivors only.
    # Looked up once per page, remembered in the extraction cache.
    date_lookups = 0
    for it in items:
        if not it["published_at"]:
            key = collect._norm_url(it["url"] or "")
            entry = cache.setdefault(key, {})
            if "html_date" not in entry:
                entry["html_date"] = date_from_html(fetch_html(it["url"] or "")) or ""
                date_lookups += 1
            found = entry["html_date"]
            if found:
                it["published_at"] = it["sources"][0]["published_at"] = found
                it["year"] = int(found[:4])
                it["score"], it["score_reason"] = score_case_study(it)

    if date_lookups and save:
        _save_cache(cache)

    mark_corroborated(items)
    assign_ids(items)
    items.sort(key=lambda x: x["score"], reverse=True)

    print(f"\nAI calls this run: {ai_calls}")
    print("Outcomes:")
    for o, n in outcomes.most_common():
        print(f"   {n:>3}  {o}")

    if save and items:
        library.replace_type([i for i in items if i["type"] == "case_study"], "case_study")
        lib = library.load_library()
        lib = [i for i in lib if i.get("subtype") != "project_update"] + \
              [i for i in items if i.get("subtype") == "project_update"]
        library.save_library(lib)
        print(f"\nSaved to {library.LIBRARY_PATH}")
    report(items)
    return items


def report(items: list[dict] | None = None) -> None:
    items = items if items is not None else library.load_library()
    cases = [i for i in items if i.get("type") == "case_study"]
    print(f"\n{'=' * 70}\n  {len(cases)} case studies"
          f" | {sum(1 for i in items if i.get('subtype') == 'project_update')} project updates\n{'=' * 70}")
    live = library.filter_items(cases, type="case_study", industry="railways", region="europe")
    print(f"\nMonday slice (railways, Europe): {len(live)}"
          f"  -> 2026: {sum(1 for i in live if i.get('year') == 2026)}"
          f", 2025: {sum(1 for i in live if i.get('year') == 2025)}"
          f", year unknown: {sum(1 for i in live if not i.get('year'))}")
    print("\nBy evidence:", dict(Counter(sources.EVIDENCE_LABELS.get(i['evidence'], ('Other source',))[0]
                                       for i in cases)))
    print("By country:", dict(Counter(i.get("country") or "?" for i in cases)))
    print("\nTop case studies:")
    for it in cases[:20]:
        head = it["results"][0] if it.get("results") else None
        headline = f"{head['value']} {head['label']}" if head else "outcome stated, no figure"
        print(f"   {it['score']:.2f} [{it.get('country') or '??'} {it.get('year') or '----'}] "
              f"{it['organisation']}: {it['title'][:55]}")
        print(f"        -> {headline[:80]}")


if __name__ == "__main__":
    import sys

    from dotenv import load_dotenv
    load_dotenv()

    if "--report" in sys.argv:
        report()
        raise SystemExit(0)
    lim = None
    if "--limit" in sys.argv:
        try:
            lim = int(sys.argv[sys.argv.index("--limit") + 1])
        except (IndexError, ValueError):
            print("Usage: python casestudy.py --limit 10")
            raise SystemExit(1)
    run(limit=lim, screen_only="--screen-only" in sys.argv)
