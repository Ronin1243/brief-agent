"""
S0 test - prove the Tavily API key works.

Run (with .venv activated):   python test_tavily.py

This runs a real query from the project's actual subject area rather than
a "hello world", because what matters is not just that the key works but
WHICH FIELDS come back. The record shape in S2 depends on that, and some
fields (published_date especially) are missing more often than you'd expect.

Read the output carefully. Note which results have a date and which don't.
"""

import os
import sys

from dotenv import load_dotenv
from tavily import TavilyClient

load_dotenv()

api_key = os.getenv("TAVILY_API_KEY")
if not api_key:
    sys.exit(
        "TAVILY_API_KEY not found.\n"
        "Copy .env.example to .env and paste your key from tavily.com"
    )

client = TavilyClient(api_key=api_key)

# topic="news" makes Tavily return published dates, which general search
# often omits. time_range="week" matches our default 7-day window.
response = client.search(
    query="predictive maintenance reliability asset management",
    topic="news",
    time_range="week",
    max_results=5,
)

results = response.get("results", [])
print(f"Tavily returned {len(results)} results\n")

missing_dates = 0
for i, r in enumerate(results, 1):
    published = r.get("published_date") or "MISSING"
    if published == "MISSING":
        missing_dates += 1
    print(f"{i}. {r.get('title')}")
    print(f"   url:       {r.get('url')}")
    print(f"   published: {published}")
    print(f"   relevance: {r.get('score')}")
    print()

print(f"{missing_dates} of {len(results)} results had no publication date.")
print("That is normal, and it is why published_at stays None rather than")
print("being guessed. We never invent a date.")
