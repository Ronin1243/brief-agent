"""
S0 test - prove the Gemini API key works and find a model that's actually live.

Run (with .venv activated):   python test_gemini.py

Why this is more than three lines:

Google retires models continuously. A name that works today returns 404
"no longer available to new users" in a few months, and the model list your
key reports still INCLUDES retired names - so you can't trust the list alone.

So this asks your key what it has, ranks the candidates sensibly, and then
actually tries them one at a time until one answers. Whatever it lands on
is a model that worked, just now, for you.
"""

import os
import re
import sys

from dotenv import load_dotenv
from google import genai
from google.genai import errors

load_dotenv()

api_key = os.getenv("GEMINI_API_KEY")
if not api_key:
    sys.exit(
        "GEMINI_API_KEY not found.\n"
        "Copy .env.example to .env and paste your key from aistudio.google.com"
    )

client = genai.Client(api_key=api_key)

# --- 1. What does this key have? ---------------------------------------
usable = [
    m.name
    for m in client.models.list()
    if "generateContent" in (getattr(m, "supported_actions", None) or [])
]
if not usable:
    sys.exit("No text-generation models available on this key.")

print(f"{len(usable)} text-generation models visible to your key.\n")

# --- 2. Rank the sensible ones -----------------------------------------
# Drop anything built for a different job. An image or audio model will
# technically accept text and give you nonsense for our purposes.
EXCLUDE = ("image", "audio", "tts", "embedding", "vision", "omni",
           "nano-banana", "gemma")


def version_of(name: str) -> tuple[int, int]:
    """gemini-3.5-flash -> (3, 5). Used to prefer newer models."""
    m = re.search(r"gemini-(\d+)(?:\.(\d+))?", name)
    return (int(m.group(1)), int(m.group(2) or 0)) if m else (0, 0)


def tier(name: str) -> int:
    """Full flash is our sweet spot: strong enough to write well, cheap,
    and generous on the free tier. Lite is the fallback, pro the last resort."""
    if "flash" in name and "lite" not in name:
        return 0
    if "flash-lite" in name:
        return 1
    if "pro" in name:
        return 2
    return 3


candidates = [
    n for n in usable
    if "gemini" in n and not any(x in n for x in EXCLUDE)
]
candidates.sort(key=lambda n: (tier(n), -version_of(n)[0], -version_of(n)[1]))

if not candidates:
    sys.exit("No suitable text model found. Paste me the full model list.")

# --- 3. Try them until one actually answers ----------------------------
print("Trying models in order of preference:\n")

working = None
for name in candidates[:6]:
    try:
        response = client.models.generate_content(
            model=name,
            contents="Reply with exactly these three words: Gemini connection OK",
        )
        print(f"   {name}  ->  WORKS")
        working = (name, response.text.strip())
        break
    except errors.ClientError as e:
        reason = "retired" if "no longer available" in str(e) else f"{e.code}"
        print(f"   {name}  ->  unavailable ({reason})")

if not working:
    sys.exit("\nNone of the candidates worked. Paste me this output.")

name, reply = working
print(f"\nResponse: {reply}")
print(f"\n{'=' * 60}")
print(f"  USE THIS MODEL IN S5:   {name}")
print(f"{'=' * 60}")
