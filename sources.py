"""
sources.py - where the research comes from.

Updated after the first verification run. Three things changed:

1. Real feed URLs, found from the publishers' own RSS directory pages.
   FacilitiesNet uses .aspx paths; Facility Executive publishes per-section
   feeds, not one at the root. Guessing /feed/ was never going to work.

2. The Google News queries are fixed. The first version searched for bare
   "asset management", which in news means FUND MANAGEMENT - we got stories
   about equity funds buying shares in Big River Industries. Now the
   finance sense is excluded by construction, not by filtering later.

3. Verified feeds load automatically from feeds_verified.json if it exists,
   so you no longer paste anything by hand.
"""

import json
import os

TOPICS = [
    "Physical Asset Management",
    "Facilities Management",
    "Maintenance Management",
    "Reliability Engineering",
    "Operations Management",
]

TIER_WEIGHTS = {
    "association": 1.00,
    "standards": 1.00,
    "government": 0.95,
    "academic": 0.95,
    "industry_pub": 0.80,
    "aggregator": 0.55,
    "vendor": 0.35,
}

CANDIDATE_FEEDS = [
    # --- confirmed working in the first run ----------------------------
    {"publisher": "Plant Engineering", "source_type": "industry_pub", "urls": [
        "https://www.plantengineering.com/feed/",
    ]},
    {"publisher": "Maintworld", "source_type": "industry_pub", "urls": [
        "https://www.maintworld.com/feed/",
    ]},

    # --- FacilitiesNet: real paths from their own RSS directory --------
    # They publish 43 feeds. These are the three that match IMA's subjects.
    {"publisher": "FacilitiesNet", "source_type": "industry_pub", "urls": [
        "https://www.facilitiesnet.com/rss/facilitiesnetarticles.aspx",
    ]},
    {"publisher": "FacilitiesNet (Maintenance & Operations)",
     "source_type": "industry_pub",
     "topic": "Maintenance Management", "urls": [
        "https://www.facilitiesnet.com/rss/section/Maintenance-Operations--154",
    ]},
    {"publisher": "FacilitiesNet (Facilities Management)",
     "source_type": "industry_pub",
     "topic": "Facilities Management", "urls": [
        "https://www.facilitiesnet.com/rss/section/Facilities-Management--149",
    ]},
    {"publisher": "Building Operating Management", "source_type": "industry_pub", "urls": [
        "https://www.facilitiesnet.com/rss/bomarticles.asp",
    ]},
    {"publisher": "Facility Maintenance Decisions", "source_type": "industry_pub", "urls": [
        "https://www.facilitiesnet.com/rss/msarticles.asp",
    ]},

    # --- Facility Executive: section feeds, not the root --------------
    {"publisher": "Facility Executive", "source_type": "industry_pub", "urls": [
        "https://facilityexecutive.com/in-the-news/feed/",
        "https://facilityexecutive.com/featured/feed/",
    ]},
    {"publisher": "Facility Executive (Magazine)", "source_type": "industry_pub", "urls": [
        "https://facilityexecutive.com/magazine/feed/",
    ]},

    # --- retry with better headers: these gave 403, meaning the feed
    #     probably exists but a bot filter refused us ---------------------
    {"publisher": "Plant Services", "source_type": "industry_pub", "urls": [
        "https://www.plantservices.com/rss/",
        "https://www.plantservices.com/__rss/website-scheduled-content.xml",
    ]},
    {"publisher": "Processing Magazine", "source_type": "industry_pub", "urls": [
        "https://www.processingmagazine.com/rss/",
        "https://www.processingmagazine.com/__rss/website-scheduled-content.xml",
    ]},
]

# --- Google News -------------------------------------------------------
# Free, no key. The query is everything: get it wrong and you fill the
# brief with the wrong industry.
_GN = "https://news.google.com/rss/search?q={q}&hl=en-US&gl=US&ceid=US:en"

GOOGLE_NEWS_FEEDS = [
    # NOTE: bare "asset management" is deliberately absent. In news it
    # means funds and equities. These phrases only have the physical sense.
    {"publisher": "Google News", "source_type": "aggregator",
     "topic": "Physical Asset Management",
     "url": _GN.format(q='%22physical+asset+management%22+OR+%22enterprise+asset+management%22'
                         '+OR+%22asset+integrity%22+OR+%22ISO+55001%22')},

    {"publisher": "Google News", "source_type": "aggregator",
     "topic": "Facilities Management",
     "url": _GN.format(q='%22facilities+management%22+OR+%22facility+management%22'
                         '+OR+%22building+operations%22')},

    {"publisher": "Google News", "source_type": "aggregator",
     "topic": "Maintenance Management",
     "url": _GN.format(q='%22predictive+maintenance%22+OR+%22preventive+maintenance%22'
                         '+OR+%22maintenance+management%22+OR+%22CMMS%22')},

    {"publisher": "Google News", "source_type": "aggregator",
     "topic": "Reliability Engineering",
     "url": _GN.format(q='%22reliability+engineering%22+OR+%22reliability-centered+maintenance%22'
                         '+OR+%22asset+reliability%22+OR+%22condition+monitoring%22')},

    {"publisher": "Google News", "source_type": "aggregator",
     "topic": "Operations Management",
     "url": _GN.format(q='%22operational+excellence%22+OR+%22plant+operations%22'
                         '+OR+%22industrial+operations%22+OR+%22OEE%22+manufacturing')},
]

# --- Tavily -----------------------------------------------------------
# Tavily reaches what RSS cannot. Four publications refuse our feed reader
# with HTTP 403, but their articles are still public and still indexed -
# so we ask Tavily for them by domain instead. A blocked feed is not a
# blocked publication.
BLOCKED_DOMAINS = [
    "plantservices.com",
    "facilityexecutive.com",
    "processingmagazine.com",
    "reliabilityweb.com",
    "efficientplantmag.com",
    "reliableplant.com",
]

# One search per topic. Same phrasing discipline as the Google News
# queries: no bare "asset management".
TAVILY_QUERIES = [
    ("Physical Asset Management",
     "physical asset management OR enterprise asset management OR asset integrity industrial"),
    ("Facilities Management",
     "facilities management building operations news"),
    ("Maintenance Management",
     "predictive maintenance OR preventive maintenance OR CMMS industrial"),
    ("Reliability Engineering",
     "reliability engineering OR condition monitoring OR reliability centered maintenance"),
    ("Operations Management",
     "operational excellence OR plant operations manufacturing"),
]

# Map a domain back to a known publisher so a Tavily hit from a real trade
# publication is tiered as industry_pub, not lumped in as "aggregator".
DOMAIN_PUBLISHERS = {
    "plantservices.com": ("Plant Services", "industry_pub"),
    "plantengineering.com": ("Plant Engineering", "industry_pub"),
    "facilityexecutive.com": ("Facility Executive", "industry_pub"),
    "facilitiesnet.com": ("FacilitiesNet", "industry_pub"),
    "processingmagazine.com": ("Processing Magazine", "industry_pub"),
    "reliabilityweb.com": ("Reliabilityweb", "industry_pub"),
    "reliableplant.com": ("Reliable Plant", "industry_pub"),
    "efficientplantmag.com": ("Efficient Plant", "industry_pub"),
    "maintworld.com": ("Maintworld", "industry_pub"),
    "maintenancetechnology.com": ("Maintenance Technology", "industry_pub"),
    "ifma.org": ("IFMA", "association"),
    "smrp.org": ("SMRP", "association"),
    "theiam.org": ("The IAM", "association"),
    "iso.org": ("ISO", "standards"),
    "energy.gov": ("US Dept of Energy", "government"),

    # Added after real runs returned these scored as generic "aggregator".
    # A publication is trade press whether we reached it by feed or search.
    "themanufacturer.com": ("The Manufacturer", "industry_pub"),
    "powermag.com": ("POWER Magazine", "industry_pub"),
    "facilitiesdive.com": ("Facilities Dive", "industry_pub"),
    "manufacturingdive.com": ("Manufacturing Dive", "industry_pub"),
    "constructiondive.com": ("Construction Dive", "industry_pub"),
    "industryweek.com": ("IndustryWeek", "industry_pub"),
    "controleng.com": ("Control Engineering", "industry_pub"),
    "automationworld.com": ("Automation World", "industry_pub"),
    "chemicalprocessing.com": ("Chemical Processing", "industry_pub"),
    "hydrocarbonprocessing.com": ("Hydrocarbon Processing", "industry_pub"),
    "pumpsandsystems.com": ("Pumps & Systems", "industry_pub"),
    "buildings.com": ("BUILDINGS", "industry_pub"),
    "bdcnetwork.com": ("Building Design+Construction", "industry_pub"),
    "facilitiesmanagementadvisor.com": ("Facilities Management Advisor", "industry_pub"),
    "cleanlink.com": ("CleanLink", "industry_pub"),
    "advancedmanufacturing.org": ("SME", "association"),
    "asme.org": ("ASME", "association"),
    "ieee.org": ("IEEE", "association"),
    "nist.gov": ("NIST", "government"),
    "epa.gov": ("US EPA", "government"),
    "osha.gov": ("OSHA", "government"),

    # Press-release wires: real announcements, but the company wrote them.
    "prnewswire.com": ("PR Newswire", "vendor"),
    "businesswire.com": ("Business Wire", "vendor"),
    "globenewswire.com": ("GlobeNewswire", "vendor"),
    "newswise.com": ("Newswise", "vendor"),
    "einpresswire.com": ("EIN Presswire", "vendor"),
}

# --- verified feeds load themselves -----------------------------------
# verify_feeds.py --save writes this file. It lives at the project root,
# NOT in data/, because the feed list is a curation decision worth having
# in git - you want to see when a source appears or disappears.
_VERIFIED_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                              "feeds_verified.json")

VERIFIED_FEEDS: list[dict] = []
if os.path.exists(_VERIFIED_PATH):
    try:
        with open(_VERIFIED_PATH, encoding="utf-8") as fh:
            VERIFIED_FEEDS = json.load(fh)
    except (OSError, json.JSONDecodeError) as e:
        print(f"WARNING: could not read feeds_verified.json ({e}). "
              f"Falling back to candidates.")
