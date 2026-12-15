"""ui/pages/cases.py - the case-study library with filters (S16).

Filters live in the address (?type=case_study&year=2026&...), so every
filtered view is a link Fahad can share. One value per filter, as he asked.
"""

from __future__ import annotations

import streamlit as st

import library
import sources
from ui import components as c

DEFAULTS = {"type": "case_study", "year": "2026", "industry": "railways", "region": "europe"}


def _choice(params, key):
    v = params.get(key)
    return DEFAULTS.get(key) if v is None else (v or None)


def render(items: list[dict], params) -> None:
    p = {"page": "cases"}
    for key in ("type", "year", "industry", "region", "country", "sort"):
        v = params.get(key)
        if v is not None:
            p[key] = v
    typ = _choice(params, "type")
    year = _choice(params, "year")
    year = None if year == "all" else year
    industry = _choice(params, "industry")
    region = _choice(params, "region")
    country = params.get("country") or None
    sort = params.get("sort", "newest")

    found = library.filter_items(items, type=typ, year=int(year) if year else None,
                                 industry=industry, region=region, country=country)
    if sort == "evidence":
        found.sort(key=lambda i: (sources.EVIDENCE_LABELS.get(i.get("evidence"), ("", 9))[1],
                                  -(i.get("score") or 0)))
    else:
        found.sort(key=lambda i: (i.get("published_at") or "", i.get("score") or 0), reverse=True)

    # --- chips ---
    type_chips = [c.chip(t["label"], c.href_with(p, type=t["key"], country=None),
                         on=t["key"] == typ, soon=t["key"] not in ("case_study", "news"))
                  for t in sources.TYPES]
    year_chips = [c.chip("All years", c.href_with(p, year="all"), on=year is None)] + [
        c.chip(y["label"], c.href_with(p, year=str(y["key"])), on=str(y["key"]) == year, soon=not y["live"])
        for y in sources.YEARS]
    ind_chips = [c.chip(i["label"], c.href_with(p, industry=i["key"]), on=i["key"] == industry, soon=not i["live"])
                 for i in sources.INDUSTRIES]
    reg_chips = [c.chip(r["label"], c.href_with(p, region=r["key"]), on=r["key"] == region, soon=not r["live"])
                 for r in sources.REGIONS]
    # Countries that actually appear under the current type/year/industry/region.
    base = library.filter_items(items, type=typ, year=int(year) if year else None,
                                industry=industry, region=region)
    present = sorted({i.get("country") for i in base if i.get("country")} | ({country} if country else set()),
                     key=lambda iso: c.country_name(iso))
    country_chips = [c.chip("All countries", c.href_with(p, country=None), on=country is None)] + [
        c.chip(c.country_name(iso), c.href_with(p, country=iso), on=iso == country) for iso in present]

    type_label = {"case_study": "case studies", "news": "project updates"}.get(typ, "items")
    head = c.sentence(type_label, f"from {year}" if year else "from all years",
                      (industry or "all industries").replace("_", " "),
                      "Europe" if region == "europe" else (region or "all regions"),
                      c.country_name(country))
    filters = ('<div class="mi-filters">' + c.chip_row("Type", type_chips) + c.chip_row("Year", year_chips)
               + c.chip_row("Industry", ind_chips) + c.chip_row("Region", reg_chips)
               + c.chip_row("Country", country_chips) + '</div>')
    word = "result" if len(found) == 1 else "results"
    bar = (f'<div class="mi-resultbar"><span>{len(found)} {word}</span><span>Sort:'
           f'<a class="{"on" if sort != "evidence" else ""}" href="{c.esc(c.href_with(p, sort="newest"))}" target="_self">Newest</a>'
           f'<a class="{"on" if sort == "evidence" else ""}" href="{c.esc(c.href_with(p, sort="evidence"))}" target="_self">Strongest evidence</a>'
           f'</span></div>')
    if found:
        body = c.grid(found)
    else:
        body = (c.empty("Nothing matches these filters yet", "Try all years, or another country.")
                + f'<div style="text-align:center"><a class="mi-btn" href="{c.esc(c.href_with(p, year="all", country=None))}" target="_self">Show all years</a></div>')
    st.html(c.page(c.masthead("cases" if typ == "case_study" else "news"), head, filters, bar, body, c.footer()))
