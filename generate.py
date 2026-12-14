"""
generate.py - write an article, blog post, newsletter or post from library
items, with numbered citations (S17).

The AI only ever sees the evidence below, numbered [1], [2]... with no web
addresses. It must cite a number after every fact. Then Python checks the
draft before any editor sees it:

  - every [n] must point at a real source        (else: flagged)
  - every number in the text must appear in the evidence  (else: flagged)
  - every paragraph should carry at least one citation    (else: flagged)

Nothing generated here is public. A draft goes to the editor's queue; only
the editor's Approve publishes it (see ui/pages/review.py).
"""

from __future__ import annotations

import re
from datetime import date, datetime, timezone

import sources

FORMATS = {
    "article": {"label": "Article", "type": "ai_article", "words": "800-1000", "min": 1, "max": 5,
                "shape": "Headline, a standfirst, 3-5 short sections with ## subheadings, and a closing "
                         "section '## What this means for maintenance teams'."},
    "blog": {"label": "Blog post", "type": "blog", "words": "500-700", "min": 1, "max": 3,
             "shape": "Conversational, first person plural ('we'), one main idea, short paragraphs, "
                      "ending with '## What this means for maintenance teams'."},
    "digest": {"label": "Case-study digest", "type": "ai_article", "words": "300-400", "min": 1, "max": 1,
               "shape": "Three sections: '## The situation', '## What they did', '## The result'."},
    "trend": {"label": "Trend piece (3 case studies, 1 lesson)", "type": "ai_article", "words": "700-900",
              "min": 3, "max": 5,
              "shape": "Open with the shared lesson, one ## section per case study, then '## The lesson'."},
    "newsletter": {"label": "Newsletter issue", "type": "newsletter", "words": "400-600", "min": 3, "max": 6,
                   "shape": "A two-sentence welcome, then one ## heading per item with two sentences each, "
                            "then a one-line sign-off from 'The IMA editorial team'."},
    "linkedin": {"label": "LinkedIn post", "type": "blog", "words": "120-200", "min": 1, "max": 1,
                 "shape": "A one-line hook, the result, why it matters, and a closing question. No headings."},
}

PROMPT = """You write for a professional association of maintenance and asset-management professionals.
Write a {label} of {words} words from the EVIDENCE below.

RULES - every one matters
1. Use ONLY facts in the evidence. No outside facts, names, numbers, dates or examples.
2. After every sentence that states a fact, cite its source number in square brackets, like [1] or [2].
3. Copy every number exactly as the evidence writes it. Never calculate, round or convert.
4. Never write a web address.
5. If a source is labelled Vendor-reported, say the result is reported by the supplier.
6. Plain, confident British English. No hype words ("revolutionary", "game-changing").
7. Shape: {shape}

Return exactly this layout and nothing else:
TITLE: <headline, max 12 words>
STANDFIRST: <one or two sentences>
IMAGE KEYWORDS: <2-3 words for a photo, e.g. railway track inspection>
BODY:
<the text, in Markdown>

EVIDENCE
{evidence}
"""


def evidence_block(items: list[dict]) -> str:
    """Numbered evidence for the AI. No URLs, ever."""
    blocks = []
    for n, it in enumerate(items, 1):
        ev = sources.EVIDENCE_LABELS.get(it.get("evidence") or "other", ("Other source",))[0]
        lines = [f"[{n}] {it.get('title') or ''}",
                 f"organisation: {it.get('organisation') or 'not stated'}",
                 f"country: {sources.EUROPE_COUNTRIES.get(it.get('country') or '', 'not stated')}",
                 f"published: {it.get('published_at') or 'date not stated'}",
                 f"source: {it.get('publisher') or ''} ({ev})"]
        for key in ("standfirst", "context", "challenge", "approach", "lessons"):
            if it.get(key):
                lines.append(f"{key}: {it[key]}")
        for r in it.get("results") or []:
            lines.append(f"result: {r.get('value')} {r.get('label')} - quote: \"{r.get('quote')}\"")
        if it.get("outcome_quote"):
            lines.append(f"outcome quote: \"{it['outcome_quote']}\"")
        blocks.append("\n".join(lines))
    return "\n\n".join(blocks)


def parse_draft(text: str | None) -> dict | None:
    """TITLE / STANDFIRST / IMAGE KEYWORDS / BODY -> dict, or None."""
    if not text:
        return None
    m = re.search(r"TITLE:\s*(.+?)\s*\n\s*STANDFIRST:\s*(.+?)\s*\n\s*IMAGE KEYWORDS:\s*(.+?)\s*\n\s*BODY:\s*\n(.*)",
                  text, re.S | re.I)
    if not m:
        return None
    body = m.group(4).strip()
    if len(body) < 80:
        return None
    return {"title": m.group(1).strip().strip("*#").strip(),
            "standfirst": re.sub(r"\s*\[\d+\]", "", m.group(2)).strip(),
            "image_query": m.group(3).strip(),
            "body": body}


_NUM_RE = re.compile(r"\d+(?:[.,]\d+)*")


def check_draft(body: str, title: str, n_sources: int, evidence: str) -> dict:
    """What the editor must look at before approving."""
    refs = [int(x) for x in re.findall(r"\[(\d+)\]", body)]
    invalid = sorted({r for r in refs if r < 1 or r > n_sources})
    plain = re.sub(r"\[\d+\]", "", f"{title}\n{body}")
    ev_nums = set(_NUM_RE.findall(evidence))
    unknown = sorted({x for x in _NUM_RE.findall(plain) if x not in ev_nums})
    paras = [p for p in re.split(r"\n\s*\n", body)
             if p.strip() and not p.strip().startswith("#") and len(p.split()) > 12]
    uncited = sum(1 for p in paras if not re.search(r"\[\d+\]", p))
    return {"invalid_refs": invalid, "unknown_numbers": unknown[:10],
            "uncited_paragraphs": uncited, "citations": len(refs),
            "ok": not invalid and not unknown and uncited == 0}


def _slugify(text: str) -> str:
    t = re.sub(r"[^a-zA-Z0-9]+", "-", text or "").strip("-").lower()
    return t[:60].rstrip("-") or "draft"


def _with_source_photos(found: dict | None, items: list[dict]) -> dict | None:
    """Picture options for the editor, best first.

    The case studies' own stock photos were already chosen for that subject,
    so they lead. Only licensed stock photos are reused: a source site's own
    image (og) belongs to that site, and IMA's articles are IMA's own.
    """
    options = []
    for it in items:
        img = it.get("image") or {}
        if img.get("source") in ("stock", "openverse", "pexels") and img.get("url"):
            options.append({k: v for k, v in img.items() if k != "alternatives"})
    if found and found.get("url"):
        options.append({k: v for k, v in found.items() if k != "alternatives"})
        options += list(found.get("alternatives") or [])
    seen, unique = set(), []
    for o in options:
        if o.get("url") and o["url"] not in seen:
            seen.add(o["url"]); unique.append(o)
    if not unique:
        return found
    first = dict(unique[0]); first["alternatives"] = unique[1:4]
    return first


def generate(fmt: str, items: list[dict], writer=None, image_finder=None) -> tuple[dict | None, str]:
    """(draft record, message). Never raises; never publishes."""
    spec = FORMATS.get(fmt)
    if not spec:
        return None, f"Unknown format: {fmt}"
    if not (spec["min"] <= len(items) <= spec["max"]):
        return None, f"A {spec['label']} needs {spec['min']}-{spec['max']} items; you chose {len(items)}."
    evidence = evidence_block(items)
    prompt = PROMPT.format(label=spec["label"], words=spec["words"], shape=spec["shape"], evidence=evidence)
    if writer is None:
        import analyse
        writer = analyse._write
    try:
        text, model = writer(prompt, fmt)
    except Exception as e:
        return None, f"No AI provider could write this right now: {e}"
    parsed = parse_draft(text)
    if not parsed:
        return None, "The AI's answer was not in the expected layout. Try again."

    checks = check_draft(parsed["body"], parsed["title"], len(items), evidence)
    now = datetime.now(timezone.utc)
    draft = {
        "id": None,
        "slug": f"{_slugify(parsed['title'])}-{now.strftime('%Y%m%d%H%M')}",
        "type": spec["type"],
        "format": fmt,
        "title": parsed["title"],
        "standfirst": parsed["standfirst"],
        "body": parsed["body"],
        "industry": "railways",
        "region": "europe",
        "country": items[0].get("country") if len(items) == 1 else None,
        "year": date.today().year,
        "published_at": None,
        "topics": sorted({t for it in items for t in (it.get("topics") or [])}),
        "status": "draft",
        "evidence": None,
        "publisher": "IMA Editorial",
        "sources": [{"n": n, "title": it.get("title"), "publisher": it.get("publisher"),
                     "url": it.get("url"), "published_at": it.get("published_at"),
                     "accessed_at": (it.get("sources") or [{}])[0].get("accessed_at"),
                     "evidence": it.get("evidence"), "slug": it.get("slug")}
                    for n, it in enumerate(items, 1)],
        "checks": checks,
        "model": model,
        "created_at": now.isoformat(timespec="seconds"),
        "image_query": parsed["image_query"],
        "image": None,
    }
    draft["id"] = draft["slug"]
    if image_finder is None:
        import images
        image_finder = images.find_image
    try:
        draft["image"] = image_finder({"type": spec["type"], "title": parsed["image_query"],
                                       "industry": "railways", "topics": draft["topics"]})
    except Exception:
        import images
        draft["image"] = images.placeholder(draft)
    draft["image"] = _with_source_photos(draft["image"], items)
    return draft, ("Draft ready. All checks passed." if checks["ok"]
                   else "Draft ready. Some checks need the editor's attention.")
