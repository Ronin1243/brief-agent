"""
build_library.py - the daily job (S18).

Runs every morning on GitHub (.github/workflows/daily.yml) or by hand:

    python build_library.py                 full run
    python build_library.py --skip-search   reuse saved search results (no Tavily credits)
    python build_library.py --no-brief      library only
    python build_library.py --no-push       build on this computer, publish nothing

Steps, each one allowed to fail without stopping the others:

    0. pull caches     fetch yesterday's working files from the data branch
    1. search          Tavily case-study searches, merged into saved candidates
    2. case studies    screen, extract, verify, score (cached pages cost nothing)
    3. images          one image for every item
    4. brief           Phase 1 pipeline: feeds + search -> today's brief
    5. publish         library.json, brief.json and the caches to the data branch

The site never runs any of this. Visitors only read what this job published,
so a slow or failed run can never make the site slow or empty: yesterday's
library simply stays up.
"""

from __future__ import annotations

import os
import sys
import time
import traceback
from datetime import datetime, timezone

from dotenv import load_dotenv

load_dotenv()

import library  # noqa: E402

# A run that finds far fewer case studies than are already online is
# treated as a bad run (search outage, quota) and is not published.
SHRINK_GUARD = 0.5


def _step(name: str, fn, log: list) -> object:
    t0 = time.time()
    print(f"\n{'=' * 70}\n  {name}\n{'=' * 70}")
    try:
        out = fn()
        log.append((name, "ok", f"{time.time() - t0:.0f}s"))
        return out
    except SystemExit:
        log.append((name, "FAILED", "stopped early"))
    except Exception as e:
        traceback.print_exc()
        log.append((name, "FAILED", f"{type(e).__name__}: {str(e)[:120]}"))
    return None


def search() -> int:
    import collect
    found = collect.collect_case_studies(merge=True)
    return len(found)


def case_studies() -> list[dict]:
    import casestudy
    return casestudy.run()


def pictures() -> list[dict]:
    import images
    return images.run()


def brief(window_days: int = 7) -> dict | None:
    """Phase 1, unchanged: collect -> dedupe -> rank -> write -> link -> check."""
    import analyse
    import collect
    import process
    import store

    raw = collect.collect_all(window_days=window_days)
    seen = store.load_seen()
    fresh, _ = process.process(raw, seen)
    selected, _ = process.filter_and_rank(fresh, window_days=window_days)
    if not selected:
        print("Nothing new since the last brief - yesterday's brief stays up.")
        return None
    text, model = analyse.generate_brief(selected)
    text, problems = analyse.inject_sources(text, selected)
    check = analyse.verify_citations(text, selected)
    record = {
        "type": "brief",
        "title": "Today's brief",
        "published_at": datetime.now(timezone.utc).date().isoformat(),
        "built_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "markdown": text,
        "model": model,
        "citations_ok": bool(check.get("ok")) and not problems,
        "sources": [{"n": n, "title": r.get("title"), "publisher": r.get("publisher"),
                     "url": r.get("url"), "published_at": r.get("published_at")}
                    for n, r in enumerate(selected, 1)],
    }
    library.save_brief(record)
    store.save_seen(seen, [r["url_canonical"] for r in selected])
    return record


def safe_to_publish(new: list[dict], online: list[dict] | None) -> tuple[bool, str]:
    """Refuse to replace a good library with a much smaller one."""
    n_new = sum(1 for i in new if i.get("type") == "case_study")
    n_old = sum(1 for i in (online or []) if i.get("type") == "case_study")
    if n_new == 0:
        return False, "the new library has no case studies"
    if n_old and n_new < SHRINK_GUARD * n_old:
        return False, f"only {n_new} case studies against {n_old} online - looks like a bad run"
    return True, f"{n_new} case studies (online now: {n_old})"


def publish(do_brief: bool) -> list[str]:
    done = []
    lib = library.load_library()
    ok, why = safe_to_publish(lib, library.fetch_remote("library.json"))
    if ok:
        ok, msg = library.push_remote("library.json", lib, f"daily: {why}")
        print(("published library.json - " + why) if ok else "library.json NOT published: " + msg)
        if ok:
            done.append("library.json")
    else:
        print("library.json NOT published: " + why)
    if do_brief:
        b = library.load_brief()
        if b:
            ok, msg = library.push_remote("brief.json", [b], "daily: brief")
            print("published brief.json" if ok else "brief.json NOT published: " + msg)
            if ok:
                done.append("brief.json")
    cached = library.push_caches()
    print("caches saved online:", ", ".join(cached) or "none")
    return done


def main(argv: list[str]) -> int:
    log: list = []
    push = "--no-push" not in argv
    do_brief = "--no-brief" not in argv

    if push and os.getenv("GITHUB_TOKEN"):
        got = _step("0. Pull caches from the data branch", library.pull_caches, log)
        print("fetched:", ", ".join(got or []) or "nothing (local copies already present)")
    if "--skip-search" not in argv:
        _step("1. Search for case studies", search, log)
    _step("2. Case studies", case_studies, log)
    _step("3. Images", pictures, log)
    if do_brief:
        _step("4. Today's brief", brief, log)
    published = []
    if push:
        published = _step("5. Publish to the data branch", lambda: publish(do_brief), log) or []

    print(f"\n{'=' * 70}\n  Summary\n{'=' * 70}")
    for name, status, note in log:
        print(f"  {status:7} {name}  ({note})")
    if push:
        print(f"  published: {', '.join(published) or 'nothing'}")
    # The run "fails" (red on GitHub) only if nothing could be published.
    return 0 if (published or not push) else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
