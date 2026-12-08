"""
Check what's actually in .env without printing your keys to the screen.

Run:  python check_keys.py
"""

import os

from dotenv import load_dotenv

load_dotenv()

EXPECTED = {
    "GEMINI_API_KEY": ("AIza", 39, "aistudio.google.com"),
    "TAVILY_API_KEY": ("tvly", 40, "tavily.com"),
}

for var, (prefix, approx_len, where) in EXPECTED.items():
    k = os.getenv(var)
    print(f"\n{var}")
    if not k:
        print("   NOT FOUND - the line is missing from .env entirely")
        continue

    print(f"   length:        {len(k)}  (expected roughly {approx_len})")
    print(f"   starts with:   {k[:4]!r}  (expected {prefix!r})")
    print(f"   ends with:     {k[-4:]!r}")

    problems = []
    if k.startswith("paste_") or k.startswith("your_"):
        problems.append("still the placeholder - .env was not edited or not saved")
    if not k.startswith(prefix):
        problems.append(f"wrong prefix - a real key from {where} starts with {prefix!r}")
    if any(c in k for c in "\"'"):
        problems.append("contains quotes - write it bare: VAR=value")
    if " " in k:
        problems.append("contains a space")
    if k != k.strip():
        problems.append("has leading/trailing whitespace")
    if len(k) < approx_len - 8:
        problems.append("looks truncated - re-copy the whole key")

    if problems:
        for p in problems:
            print(f"   PROBLEM:       {p}")
    else:
        print("   looks well-formed")

print()
