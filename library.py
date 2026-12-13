"""
library.py - the site's content library: one file, every item.

Phase 2, S13 version: local file only (data/library.json).
S17 adds reading and writing the same file on the GitHub "data" branch,
so the deployed site and the editor share one library.

Every item, whatever its type, has the same core fields (see the spec,
section 5). Writers replace items by type, so the case-study builder can
rewrite all case studies without touching news or approved articles.
"""

from __future__ import annotations

import json
import os
from datetime import datetime, timezone

_HERE = os.path.dirname(os.path.abspath(__file__))
LIBRARY_PATH = os.path.join(_HERE, "data", "library.json")


def load_library(path: str | None = None) -> list[dict]:
    """All items, or [] if there is no library yet or it is damaged."""
    path = path or LIBRARY_PATH
    try:
        with open(path, encoding="utf-8") as fh:
            data = json.load(fh)
    except (OSError, json.JSONDecodeError):
        return []
    items = data.get("items", []) if isinstance(data, dict) else []
    return [i for i in items if isinstance(i, dict)]


def save_library(items: list[dict], path: str | None = None) -> None:
    """Atomic write: a temp file, then a rename. Never half a library."""
    path = path or LIBRARY_PATH
    os.makedirs(os.path.dirname(path), exist_ok=True)
    counts: dict[str, int] = {}
    for item in items:
        counts[item.get("type", "?")] = counts.get(item.get("type", "?"), 0) + 1
    payload = {
        "built_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "counts": counts,
        "items": items,
    }
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(payload, fh, ensure_ascii=False, indent=1)
    os.replace(tmp, path)


def replace_type(new_items: list[dict], item_type: str,
                 path: str | None = None) -> list[dict]:
    """Swap every item of one type for new_items; keep all other types.

    An empty new_items list never wipes a type: a failed run must not
    empty the site.
    """
    current = load_library(path)
    if not new_items:
        return current
    kept = [i for i in current if i.get("type") != item_type]
    merged = kept + new_items
    save_library(merged, path)
    return merged


def filter_items(items: list[dict], *, type: str | None = None,
                 year: int | None = None, industry: str | None = None,
                 region: str | None = None, country: str | None = None,
                 status: str = "published") -> list[dict]:
    """One value per filter, as Fahad asked. None means 'any'."""
    out = []
    for i in items:
        if status and i.get("status") != status:
            continue
        if type and i.get("type") != type:
            continue
        if year and i.get("year") != year:
            continue
        if industry and i.get("industry") != industry:
            continue
        if region and i.get("region") != region:
            continue
        if country and i.get("country") != country:
            continue
        out.append(i)
    return out
