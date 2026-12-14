"""
images.py - give every library item a picture (S14).

The rule from the spec: no item is published without an image, and every
image shows a credit. Four steps, first one that works wins:

  1. og      the source page's own preview image (og:image / twitter:image)
  2. rss     the image attached to a feed entry (news items, later)
  3. stock   an openly licensed photo from Openverse (WordPress's free image
             library, no key needed), or Pexels if a PEXELS_API_KEY exists
  4. placeholder   a designed tile; the site draws it, nothing to fetch

Runs once per item when the item enters the library. The chosen URL and
credit are stored, so pages never look for images while a visitor waits.

Run:
  python images.py            fill in images for items that have none
  python images.py --force    redo every item
"""

from __future__ import annotations

import hashlib
import json
import os
import re
from collections import Counter
from urllib.parse import urljoin, urlparse

import requests

import library

PEXELS_URL = "https://api.pexels.com/v1/search"
OPENVERSE_URL = "https://api.openverse.org/v1/images/"
_HERE = os.path.dirname(os.path.abspath(__file__))
STOCK_CACHE_PATH = os.path.join(_HERE, "data", "stock_cache.json")
TIMEOUT = 12
MIN_WIDTH = 600   # narrower than this looks blurry on a card

# Sites whose preview "image" is a generated card with the title printed on
# it. On our page that reads as the headline written twice, so their
# preview images are never used.
TEXT_CARD_HOSTS = ("case-studies.ai",)


def _text_card_site(url: str | None) -> bool:
    host = urlparse(url or "").netloc.lower().removeprefix("www.")
    return any(host == h or host.endswith("." + h) for h in TEXT_CARD_HOSTS)

# URLs that are almost always logos, icons or tracking pixels.
BAD_IMAGE_RE = re.compile(
    r"logo|icon|favicon|sprite|avatar|placeholder|default[-_]?image|blank|pixel|"
    r"badge|\.svg(\?|$)|\.gif(\?|$)", re.I)

_META_RE = {
    "image": [
        re.compile(r'<meta[^>]+(?:property|name)=["\'](?:og:image(?::url)?|twitter:image(?::src)?)["\']'
                   r'[^>]*content=["\']([^"\']+)["\']', re.I),
        re.compile(r'<meta[^>]+content=["\']([^"\']+)["\'][^>]*(?:property|name)=["\']'
                   r'(?:og:image(?::url)?|twitter:image(?::src)?)["\']', re.I),
    ],
    "width": [
        re.compile(r'<meta[^>]+property=["\']og:image:width["\'][^>]*content=["\'](\d+)', re.I),
        re.compile(r'<meta[^>]+content=["\'](\d+)["\'][^>]*property=["\']og:image:width["\']', re.I),
    ],
}


def og_image(html: str, page_url: str) -> tuple[str | None, int | None]:
    """(absolute image URL, declared width or None) from a page's metadata."""
    url = width = None
    for rx in _META_RE["image"]:
        m = rx.search(html or "")
        if m:
            url = urljoin(page_url, m.group(1).strip().replace("&amp;", "&"))
            break
    for rx in _META_RE["width"]:
        m = rx.search(html or "")
        if m:
            width = int(m.group(1))
            break
    return url, width


def is_bad_image(url: str | None, width: int | None = None) -> bool:
    if not url or not url.startswith("http"):
        return True
    if BAD_IMAGE_RE.search(urlparse(url).path):
        return True
    return width is not None and width < MIN_WIDTH


# A FEW broad photo themes, not one search per item. Openverse's free tier
# allows very few requests, so each theme is searched once, saved, and its
# photos shared out across items.
STOCK_THEMES = [
    ("bridge", "railway bridge"),
    ("tunnel", "railway tunnel"),
    ("pantograph", "electric train overhead line"),
    ("overhead", "electric train overhead line"),
    ("catenary", "electric train overhead line"),
    ("signal", "railway signal"),
    ("depot", "train depot maintenance"),
    ("rolling stock", "train depot maintenance"),
    ("bogie", "train depot maintenance"),
    ("wheel", "train wheels"),
    ("track", "railway track"),
    ("rail", "railway track"),
    ("sleeper", "railway track"),
    ("station", "railway station"),
]
DEFAULT_THEME = "train railway"


def stock_query(item: dict) -> str:
    """The broad photo theme that fits the item best."""
    text = " ".join(str(x) for x in [item.get("asset"), item.get("title"),
                                       *(item.get("technologies") or [])] if x).lower()
    for word, theme in STOCK_THEMES:
        if word in text:
            return theme
    return DEFAULT_THEME


def _load_stock_cache() -> dict:
    try:
        with open(STOCK_CACHE_PATH, encoding="utf-8") as fh:
            data = json.load(fh)
        return data if isinstance(data, dict) else {}
    except (OSError, json.JSONDecodeError):
        return {}


def _save_stock_cache(cache: dict) -> None:
    os.makedirs(os.path.dirname(STOCK_CACHE_PATH), exist_ok=True)
    tmp = STOCK_CACHE_PATH + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(cache, fh, ensure_ascii=False, indent=1)
    os.replace(tmp, STOCK_CACHE_PATH)


def openverse_search(query: str, n: int = 20) -> list[dict]:
    """Openly licensed photos allowed for commercial use, credited. [] on failure."""
    try:
        r = requests.get(OPENVERSE_URL, params={
            "q": query, "license_type": "commercial", "aspect_ratio": "wide",
            "size": "large", "page_size": n, "mature": "false"},
            headers={"User-Agent": "brief-agent/1.0 (industry news prototype)"},
            timeout=TIMEOUT)
        r.raise_for_status()
        results = r.json().get("results", [])
    except Exception as e:
        print(f"   [openverse] {type(e).__name__} - using the next fallback")
        return []
    out = []
    for p in results:
        url = p.get("url")
        if not url or is_bad_image(url, p.get("width")):
            continue
        lic = f"CC {str(p.get('license') or '').upper()} {p.get('license_version') or ''}".strip()
        if (p.get("license") or "").lower() in ("cc0", "pdm"):
            lic = "Public domain"
        creator = p.get("creator") or "unknown"
        out.append({
            "url": url,
            "source": "stock",
            "credit": f"Photo: {creator}, {lic}",
            "credit_url": p.get("foreign_landing_url") or url,
            "license_url": p.get("license_url"),
            "alt": p.get("title") or query,
        })
    return out


def stock_search(query: str) -> list[dict]:
    """Cached: each theme is searched once ever, then served from the file."""
    cache = _load_stock_cache()
    if cache.get(query):
        return cache[query]
    photos = pexels_search(query, n=15) if os.getenv("PEXELS_API_KEY") else []
    photos = photos or openverse_search(query)
    if photos:
        cache[query] = photos
        _save_stock_cache(cache)
    return photos


def _pick(photos: list[dict], key: str) -> list[dict]:
    """Same item -> same photo every run; different items -> spread out."""
    start = int(hashlib.md5(key.encode()).hexdigest(), 16) % len(photos)
    return photos[start:] + photos[:start]


def pexels_search(query: str, n: int = 3) -> list[dict]:
    """Up to n landscape photos as image dicts, or [] on any failure."""
    key = os.getenv("PEXELS_API_KEY")
    if not key:
        return []
    try:
        r = requests.get(PEXELS_URL, headers={"Authorization": key},
                         params={"query": query, "per_page": n, "orientation": "landscape"},
                         timeout=TIMEOUT)
        r.raise_for_status()
        photos = r.json().get("photos", [])
    except Exception as e:
        print(f"   [pexels] {type(e).__name__} - using the next fallback")
        return []
    out = []
    for p in photos:
        src = (p.get("src") or {})
        url = src.get("landscape") or src.get("large") or src.get("original")
        if not url:
            continue
        out.append({
            "url": url,
            "source": "stock",
            "credit": f"Photo by {p.get('photographer') or 'unknown'} on Pexels",
            "credit_url": p.get("url") or "https://www.pexels.com",
            "alt": p.get("alt") or query,
        })
    return out


def placeholder(item: dict) -> dict:
    return {"url": None, "source": "placeholder", "credit": None, "credit_url": None,
            "alt": item.get("title") or "", "label": (item.get("topics") or ["Railways"])[0]}


def find_image(item: dict, fetch=None, stock=None) -> dict:
    """The best image for one item. Always returns an image dict.

    fetch(url) -> html and stock(query) -> list are injectable for tests.
    """
    if fetch is None:
        from casestudy import fetch_html as fetch
    stock = stock or stock_search

    # 1. The source page's own preview image (not for AI-written pieces,
    #    which IMA publishes as its own and illustrates with licensed photos).
    if (item.get("type") not in ("ai_article", "blog", "newsletter") and item.get("url")
            and not _text_card_site(item["url"])):
        url, width = og_image(fetch(item["url"]), item["url"])
        if not is_bad_image(url, width):
            publisher = item.get("publisher") or urlparse(item["url"]).netloc
            return {"url": url, "source": "og", "credit": f"Image: {publisher}",
                    "credit_url": item["url"], "alt": item.get("title") or ""}

    # 2. A feed image already on the record (news items from RSS).
    rss = item.get("rss_image")
    if rss and not is_bad_image(rss):
        return {"url": rss, "source": "rss", "credit": f"Image: {item.get('publisher')}",
                "credit_url": item.get("url"), "alt": item.get("title") or ""}

    # 3. Stock photo.
    photos = stock(stock_query(item))
    if photos:
        ordered = _pick(photos, item.get("url") or item.get("title") or "x")
        chosen = dict(ordered[0])
        chosen["alternatives"] = ordered[1:3]    # the editor can swap (S17)
        return chosen

    # 4. Designed tile.
    return placeholder(item)


def run(force: bool = False, fetch=None, stock=None) -> list[dict]:
    items = library.load_library()
    if not items:
        print("Library is empty. Run: python casestudy.py")
        return []
    todo = [i for i in items if force or not (i.get("image") or {}).get("source")
            or ((i.get("image") or {}).get("source") == "og" and _text_card_site(i.get("url")))]
    print(f"Finding images for {len(todo)} of {len(items)} items...")
    for n, item in enumerate(todo, 1):
        item["image"] = find_image(item, fetch=fetch, stock=stock)
        print(f"   {n:>3}. [{item['image']['source']:<11}] {(item.get('title') or '')[:60]}",
              flush=True)
    library.save_library(items)
    counts = Counter((i.get("image") or {}).get("source", "none") for i in items)
    print("\nImages by source:", dict(counts))
    missing = sum(1 for i in items if not i.get("image"))
    print(f"Items without any image: {missing} (must be 0)")
    return items


if __name__ == "__main__":
    import sys

    from dotenv import load_dotenv
    load_dotenv()
    if not os.getenv("PEXELS_API_KEY"):
        print("Stock photos: Openverse (free, no key).\n")
    run(force="--force" in sys.argv)
