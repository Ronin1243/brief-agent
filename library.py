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


# ======================================================================
#  S17 - the library online: a "data" branch of the GitHub repo
# ======================================================================
# Why a separate branch: Streamlit Cloud redeploys the site whenever the
# deployed branch (main) changes. Data on "main" would restart the site on
# every editor approval. The "data" branch is read over the web instead.
#
# Two files, two owners, so they never overwrite each other:
#   library.json   written by the daily builder (case studies, news)
#   articles.json  written by the editor (AI drafts, approved articles)

import base64

import requests

GITHUB_REPO = os.getenv("GITHUB_REPO", "Ronin1243/brief-agent")
DATA_BRANCH = os.getenv("DATA_BRANCH", "data")
ARTICLES_PATH = os.path.join(_HERE, "data", "articles.json")
_API = "https://api.github.com"
_TIMEOUT = 15


def _token() -> str | None:
    return os.getenv("GITHUB_TOKEN") or None


def _headers() -> dict:
    h = {"Accept": "application/vnd.github+json", "X-GitHub-Api-Version": "2022-11-28"}
    if _token():
        h["Authorization"] = f"Bearer {_token()}"
    return h


def fetch_payload(name: str) -> dict | None:
    """The whole saved file (built_at + items) from the data branch, or None."""
    raw = fetch_file(name)
    try:
        data = json.loads(raw.decode("utf-8")) if raw else None
    except (UnicodeDecodeError, json.JSONDecodeError):
        return None
    return data if isinstance(data, dict) and isinstance(data.get("items"), list) else None


def fetch_remote(name: str) -> list[dict] | None:
    """Items from <name> on the data branch, or None if it can't be read.

    With a token it reads through the GitHub API, which also works for a
    private repo; without one it reads the public raw file.
    """
    try:
        if _token():
            r = requests.get(f"{_API}/repos/{GITHUB_REPO}/contents/{name}",
                             headers=dict(_headers(), Accept="application/vnd.github.raw+json"),
                             params={"ref": DATA_BRANCH}, timeout=_TIMEOUT)
        else:
            r = requests.get(f"https://raw.githubusercontent.com/{GITHUB_REPO}/{DATA_BRANCH}/{name}",
                             timeout=_TIMEOUT)
        if r.status_code != 200:
            return None
        data = r.json()
        items = data.get("items", []) if isinstance(data, dict) else []
        return [i for i in items if isinstance(i, dict)]
    except Exception:
        return None


_WHY = {
    401: "the token is wrong or expired. Copy it again into .env as GITHUB_TOKEN=... (no quotes, no spaces).",
    403: "the token has no write access. Edit the token: Repository permissions -> Contents -> Read and write.",
    404: "the token cannot see {repo}. Edit the token: Repository access -> Only select repositories -> "
         "add brief-agent. If the token's Resource owner is not Ronin1243, make a new token with that owner.",
    409: "the repository is empty or the branch is in a strange state.",
    422: "GitHub rejected the request (often: the data branch was half-created). Try again once.",
}


def _explain(status: int | None, where: str) -> str:
    why = _WHY.get(status, "unexpected answer from GitHub.").format(repo=GITHUB_REPO)
    return f"GitHub said {status} while {where}: {why}"


def _ensure_branch() -> None:
    """Create the data branch from main the first time. Raises on failure."""
    r = requests.get(f"{_API}/repos/{GITHUB_REPO}/git/ref/heads/{DATA_BRANCH}",
                     headers=_headers(), timeout=_TIMEOUT)
    if r.status_code == 200:
        return
    repo = requests.get(f"{_API}/repos/{GITHUB_REPO}", headers=_headers(), timeout=_TIMEOUT)
    repo.raise_for_status()
    base = repo.json().get("default_branch") or "main"
    main = requests.get(f"{_API}/repos/{GITHUB_REPO}/git/ref/heads/{base}",
                        headers=_headers(), timeout=_TIMEOUT)
    main.raise_for_status()
    sha = main.json()["object"]["sha"]
    made = requests.post(f"{_API}/repos/{GITHUB_REPO}/git/refs", headers=_headers(),
                         json={"ref": f"refs/heads/{DATA_BRANCH}", "sha": sha}, timeout=_TIMEOUT)
    made.raise_for_status()


def push_remote(name: str, items: list[dict], message: str) -> tuple[bool, str]:
    """Write items to <name> on the data branch as one commit.

    Returns (ok, message). Never raises: the caller shows the message and
    keeps the work, so nothing is lost when GitHub is unreachable.
    """
    if not _token():
        return False, "GITHUB_TOKEN is not set, so nothing could be published online."
    step = "checking the data branch"
    try:
        step = "creating the data branch"
        _ensure_branch()
        step = "writing " + name
        url = f"{_API}/repos/{GITHUB_REPO}/contents/{name}"
        current = requests.get(url, headers=_headers(), params={"ref": DATA_BRANCH}, timeout=_TIMEOUT)
        sha = current.json().get("sha") if current.status_code == 200 else None
        payload = {"built_at": datetime.now(timezone.utc).isoformat(timespec="seconds"), "items": items}
        body = {
            "message": message,
            "branch": DATA_BRANCH,
            "content": base64.b64encode(json.dumps(payload, ensure_ascii=False, indent=1)
                                        .encode("utf-8")).decode("ascii"),
        }
        if sha:
            body["sha"] = sha
        r = requests.put(url, headers=_headers(), json=body, timeout=30)
        if r.status_code in (200, 201):
            return True, "Published."
        return False, _explain(r.status_code, step)
    except requests.HTTPError as e:
        return False, _explain(getattr(e.response, "status_code", None), step)
    except Exception as e:
        return False, f"Could not reach GitHub ({type(e).__name__}) while {step}."


def push_file(name: str, path: str, message: str) -> tuple[bool, str]:
    """Upload one local file as-is to the data branch (used for caches)."""
    if not _token():
        return False, "GITHUB_TOKEN is not set."
    try:
        with open(path, "rb") as fh:
            raw = fh.read()
    except OSError as e:
        return False, f"could not read {path} ({type(e).__name__})"
    step = "writing " + name
    try:
        _ensure_branch()
        url = f"{_API}/repos/{GITHUB_REPO}/contents/{name}"
        current = requests.get(url, headers=_headers(), params={"ref": DATA_BRANCH}, timeout=_TIMEOUT)
        sha = current.json().get("sha") if current.status_code == 200 else None
        body = {"message": message, "branch": DATA_BRANCH,
                "content": base64.b64encode(raw).decode("ascii")}
        if sha:
            body["sha"] = sha
        r = requests.put(url, headers=_headers(), json=body, timeout=60)
        if r.status_code in (200, 201):
            return True, "Published."
        return False, _explain(r.status_code, step)
    except requests.HTTPError as e:
        return False, _explain(getattr(e.response, "status_code", None), step)
    except Exception as e:
        return False, f"Could not reach GitHub ({type(e).__name__}) while {step}."


def fetch_file(name: str) -> bytes | None:
    """Raw bytes of <name> on the data branch, or None."""
    try:
        if _token():
            r = requests.get(f"{_API}/repos/{GITHUB_REPO}/contents/{name}",
                             headers=dict(_headers(), Accept="application/vnd.github.raw+json"),
                             params={"ref": DATA_BRANCH}, timeout=60)
        else:
            r = requests.get(f"https://raw.githubusercontent.com/{GITHUB_REPO}/{DATA_BRANCH}/{name}",
                             timeout=60)
        return r.content if r.status_code == 200 else None
    except Exception:
        return None


# Working files the daily job needs from one run to the next. They live on
# the data branch under cache/, so the job on GitHub starts where the last
# run stopped instead of paying for every search and AI call again.
CACHE_FILES = ["candidates.json", "extract_cache.json", "stock_cache.json", "seen.json"]


def pull_caches(data_dir: str | None = None) -> list[str]:
    """Download cache files that are missing locally. Returns names fetched."""
    data_dir = data_dir or os.path.join(_HERE, "data")
    os.makedirs(data_dir, exist_ok=True)
    got = []
    for name in CACHE_FILES:
        path = os.path.join(data_dir, name)
        if os.path.exists(path):
            continue
        raw = fetch_file(f"cache/{name}")
        if raw:
            try:
                json.loads(raw.decode("utf-8"))      # never install a broken file
            except (UnicodeDecodeError, json.JSONDecodeError):
                continue
            with open(path, "wb") as fh:
                fh.write(raw)
            got.append(name)
    return got


def push_caches(data_dir: str | None = None) -> list[str]:
    """Upload the cache files that exist locally. Returns names pushed."""
    data_dir = data_dir or os.path.join(_HERE, "data")
    done = []
    for name in CACHE_FILES:
        path = os.path.join(data_dir, name)
        if os.path.exists(path) and push_file(f"cache/{name}", path, f"cache: {name}")[0]:
            done.append(name)
    return done


# --- today's brief -------------------------------------------------------

BRIEF_PATH = os.path.join(_HERE, "data", "brief.json")


def save_brief(brief: dict, path: str | None = None) -> None:
    path = path or BRIEF_PATH
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump({"items": [brief]}, fh, ensure_ascii=False, indent=1)
    os.replace(tmp, path)


def load_brief(path: str | None = None) -> dict | None:
    """Today's brief: this computer's copy, else the data branch."""
    path = path or BRIEF_PATH

    def first(items) -> dict | None:
        good = [b for b in items or [] if isinstance(b, dict) and b.get("markdown")]
        return good[0] if good else None

    local = first((_read_payload(path) or {}).get("items"))
    return _newer(local, first(fetch_remote("brief.json")))


def check_github() -> list[str]:
    """Step-by-step diagnosis for `python library.py --check`."""
    out = []
    tok = _token()
    if not tok:
        return ["FAIL  GITHUB_TOKEN is not set in .env"]
    out.append(f"ok    token found ({tok[:11]}..., {len(tok)} characters)")
    try:
        me = requests.get(f"{_API}/user", headers=_headers(), timeout=_TIMEOUT)
        if me.status_code != 200:
            return out + ["FAIL  " + _explain(me.status_code, "checking who the token belongs to")]
        out.append(f"ok    token belongs to {me.json().get('login')}")
        repo = requests.get(f"{_API}/repos/{GITHUB_REPO}", headers=_headers(), timeout=_TIMEOUT)
        if repo.status_code != 200:
            return out + ["FAIL  " + _explain(repo.status_code, f"opening {GITHUB_REPO}")]
        info = repo.json()
        out.append(f"ok    can see {GITHUB_REPO} ({'private' if info.get('private') else 'public'}, "
                   f"default branch {info.get('default_branch')})")
        perms = info.get("permissions") or {}
        if perms and not perms.get("push"):
            return out + ["FAIL  " + _WHY[403]]
        out.append("ok    token can write to the repository" if perms else
                   "?     GitHub did not report write permission; --push will tell")
    except Exception as e:
        out.append(f"FAIL  could not reach GitHub ({type(e).__name__})")
    return out


# --- articles (editor-owned) -------------------------------------------

def load_articles(path: str | None = None) -> list[dict]:
    """Drafts and published AI pieces. Online copy wins when a token exists."""
    if _token():
        remote = fetch_remote("articles.json")
        if remote is not None:
            return remote
    path = path or ARTICLES_PATH
    try:
        with open(path, encoding="utf-8") as fh:
            data = json.load(fh)
        items = data.get("items", []) if isinstance(data, dict) else []
        return [i for i in items if isinstance(i, dict)]
    except (OSError, json.JSONDecodeError):
        return []


def save_articles(items: list[dict], message: str, path: str | None = None) -> tuple[bool, str]:
    """Save locally always; also online when a token exists."""
    path = path or ARTICLES_PATH
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        tmp = path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump({"items": items}, fh, ensure_ascii=False, indent=1)
        os.replace(tmp, path)
        local_ok = True
    except OSError:
        local_ok = False          # read-only disk on Streamlit Cloud: fine
    if _token():
        return push_remote("articles.json", items, message)
    if local_ok:
        return True, "Saved on this computer (no GITHUB_TOKEN, so not online yet)."
    return False, "Could not save: no GITHUB_TOKEN and the disk is read-only."


def _newer(a: dict | None, b: dict | None) -> dict | None:
    """Of two saved copies, the one built later (missing dates count as oldest)."""
    if not a or not b:
        return a or b
    return a if (a.get("built_at") or "") >= (b.get("built_at") or "") else b


def _read_payload(path: str) -> dict | None:
    try:
        with open(path, encoding="utf-8") as fh:
            data = json.load(fh)
        return data if isinstance(data, dict) and isinstance(data.get("items"), list) else None
    except (OSError, json.JSONDecodeError):
        return None


def load_site_items() -> list[dict]:
    """Everything the site shows: library plus articles.

    On the laptop there are two copies: the one this computer last built,
    and the one the morning job published. The newer one wins, so the
    laptop shows the morning's work without anyone copying files. On the
    deployed site there is only the online copy.
    """
    best = _newer(_read_payload(LIBRARY_PATH), fetch_payload("library.json"))
    items = [i for i in (best or {}).get("items", []) if isinstance(i, dict)]
    return items + load_articles()


if __name__ == "__main__":
    import sys

    from dotenv import load_dotenv
    load_dotenv()
    if "--check" in sys.argv:
        for line in check_github():
            print(line)
    elif "--push-caches" in sys.argv:
        print("Pushed:", push_caches() or "nothing")
    elif "--push" in sys.argv:
        lib = load_library()
        if not lib:
            print("No local library to push. Run casestudy.py and images.py first.")
            raise SystemExit(1)
        ok, msg = push_remote("library.json", lib, f"library: {len(lib)} items")
        print(("OK  " if ok else "FAILED  ") + msg)
        if ok:
            print(f"Online at https://github.com/{GITHUB_REPO}/blob/{DATA_BRANCH}/library.json")
    else:
        print("Usage: python library.py --check   (tests the GitHub token step by step)\n"
              "       python library.py --push    (uploads data/library.json to the data branch)")
