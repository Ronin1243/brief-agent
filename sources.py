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


# ======================================================================
#  PHASE 2 - case-study library
# ======================================================================
# Everything below is read by the Phase 2 code (collect_case_studies,
# casestudy.py, the site's filters). Phase 1 never touches it, so the
# daily brief keeps working exactly as before.

# --- taxonomy: what the site's filter chips show ------------------------
# "live" = returns real data on Monday. Everything else is drawn on the
# page as a dashed "coming soon" chip, so Fahad sees the full vision.
TYPES = [
    {"key": "case_study", "label": "Case study", "live": True},
    {"key": "news",       "label": "News",       "live": True},
    {"key": "ai_article", "label": "Article",    "live": True},
    {"key": "blog",       "label": "Blog",       "live": True},
    {"key": "newsletter", "label": "Newsletter", "live": True},
    {"key": "magazine",   "label": "Magazine",   "live": False},
]

YEARS = [
    {"key": 2026, "label": "2026", "live": True},
    {"key": 2025, "label": "2025", "live": True},
    {"key": 2024, "label": "2024", "live": False},
]

INDUSTRIES = [
    {"key": "railways",      "label": "Railways",      "live": True},
    {"key": "energy",        "label": "Energy",        "live": False},
    {"key": "water",         "label": "Water",         "live": False},
    {"key": "manufacturing", "label": "Manufacturing", "live": False},
    {"key": "facilities",    "label": "Facilities",    "live": False},
    {"key": "oil_gas",       "label": "Oil and gas",   "live": False},
]

REGIONS = [
    {"key": "europe",      "label": "Europe",      "live": True},
    {"key": "middle_east", "label": "Middle East", "live": False},
    {"key": "asia",        "label": "Asia",        "live": False},
    {"key": "americas",    "label": "Americas",    "live": False},
    {"key": "africa",      "label": "Africa",      "live": False},
]

# --- Europe: ISO code -> display name ------------------------------------
EUROPE_COUNTRIES = {
    "AT": "Austria", "BE": "Belgium", "BG": "Bulgaria", "HR": "Croatia",
    "CY": "Cyprus", "CZ": "Czechia", "DK": "Denmark", "EE": "Estonia",
    "FI": "Finland", "FR": "France", "DE": "Germany", "GR": "Greece",
    "HU": "Hungary", "IE": "Ireland", "IT": "Italy", "LV": "Latvia",
    "LT": "Lithuania", "LU": "Luxembourg", "MT": "Malta", "NL": "Netherlands",
    "PL": "Poland", "PT": "Portugal", "RO": "Romania", "SK": "Slovakia",
    "SI": "Slovenia", "ES": "Spain", "SE": "Sweden",
    "GB": "United Kingdom", "CH": "Switzerland", "NO": "Norway",
    "IS": "Iceland", "RS": "Serbia", "BA": "Bosnia and Herzegovina",
    "ME": "Montenegro", "MK": "North Macedonia", "AL": "Albania",
    "UA": "Ukraine", "MD": "Moldova",
}

# Other names people write for the same country. Lower case.
COUNTRY_ALIASES = {
    "uk": "GB", "britain": "GB", "great britain": "GB", "england": "GB",
    "scotland": "GB", "wales": "GB", "northern ireland": "GB",
    "holland": "NL", "the netherlands": "NL", "dutch": "NL",
    "czech republic": "CZ", "german": "DE", "french": "FR",
    "swiss": "CH", "austrian": "AT", "belgian": "BE", "swedish": "SE",
    "norwegian": "NO", "danish": "DK", "finnish": "FI", "spanish": "ES",
    "italian": "IT", "polish": "PL", "hungarian": "HU", "irish": "IE",
    "portuguese": "PT",
}

# A railway operator or infrastructure manager pins the country far more
# reliably than any mention of a place name in the text.
OPERATOR_COUNTRY = {
    "network rail": "GB", "great british railways": "GB", "hs2": "GB",
    "gwr": "GB", "great western railway": "GB", "southeastern": "GB",
    "south eastern railway": "GB", "lner": "GB", "avanti west coast": "GB",
    "scotrail": "GB", "northern trains": "GB", "transpennine": "GB",
    "merseyrail": "GB", "crossrail": "GB", "elizabeth line": "GB",
    "london underground": "GB", "govia thameslink": "GB", "c2c": "GB",
    "chiltern railways": "GB", "translink": "GB",
    "metro do porto": "PT", "metro of porto": "PT", "porto metro": "PT",
    "metro de madrid": "ES", "euskotren": "ES",
    "arriva nederland": "NL", "de lijn": "BE",
    "db engineering": "DE", "db cargo": "DE", "s-bahn": "DE", "bvg": "DE",
    "wiener linien": "AT", "sncf voyageurs": "FR", "transilien": "FR",
    "getlink": "FR", "eurotunnel": "FR", "ruter": "NO", "atm milano": "IT",
    "transport for london": "GB", "tfl": "GB", "eurostar": "GB",
    "prorail": "NL", "nederlandse spoorwegen": "NL", "dutch railways": "NL",
    "infrabel": "BE", "sncb": "BE", "nmbs": "BE",
    "sncf": "FR", "sncf réseau": "FR", "sncf reseau": "FR", "ratp": "FR",
    "deutsche bahn": "DE", "db netz": "DE", "db infrago": "DE",
    "öbb": "AT", "obb": "AT", "oebb": "AT",
    "sbb": "CH", "bls": "CH", "rhb": "CH",
    "trafikverket": "SE", "sj ab": "SE",
    "bane nor": "NO", "vy": "NO",
    "banedanmark": "DK", "dsb": "DK",
    "rfi": "IT", "trenitalia": "IT", "trenord": "IT", "ferrovie dello stato": "IT",
    "adif": "ES", "renfe": "ES",
    "infraestruturas de portugal": "PT", "cp - comboios": "PT",
    "iarnród éireann": "IE", "irish rail": "IE",
    "pkp plk": "PL", "pkp": "PL",
    "gysev": "HU", "máv": "HU", "mav": "HU",
    "správa železnic": "CZ", "sprava zeleznic": "CZ", "české dráhy": "CZ",
    "väylä": "FI", "vayla": "FI", "vr group": "FI",
    "cfl": "LU", "zssk": "SK", "žsr": "SK", "cfr": "RO", "hž": "HR",
}

# --- railways: words that make a page about railways ---------------------
RAIL_KEYWORDS = [
    "railway", "railways", "rail ", "rail-", "railroad", "train", "trains",
    "rolling stock", "locomotive", "metro", "tram", "light rail",
    "track", "signalling", "signaling", "catenary", "overhead line",
    "overhead contact", "sleeper", "ballast", "turnout", "switches and crossings",
    "points", "bogie", "wagon", "depot", "infrastructure manager",
    "level crossing", "ertms", "etcs",
]

# --- evidence: who published a case study, and how much that tells us ----
# Rank 1 is strongest. This is shown on every card, never hidden: most case
# studies are written by the vendor that sold the solution, and the reader
# deserves to know that.
EVIDENCE_LABELS = {
    "peer_reviewed": ("Peer-reviewed", 1),
    "operator":      ("Operator-published", 2),
    "eu_research":   ("EU research", 3),
    "association":   ("Industry body", 4),
    "press":         ("Independent press", 5),
    "consultant":    ("Consultant-reported", 6),
    "vendor":        ("Vendor-reported", 7),
    "other":         ("Other source", 8),
}

# domain -> (publisher name, evidence key)
CASE_STUDY_SOURCES = {
    # EU research and EU bodies
    "rail-research.europa.eu": ("Europe's Rail", "eu_research"),
    "cordis.europa.eu": ("CORDIS (EU research)", "eu_research"),
    "shift2rail.org": ("Shift2Rail", "eu_research"),
    "era.europa.eu": ("EU Agency for Railways", "eu_research"),
    # industry bodies
    "uic.org": ("UIC", "association"),
    "cer.be": ("CER", "association"),
    "eim-rail.eu": ("EIM", "association"),
    "unife.org": ("UNIFE", "association"),
    # independent trade press
    "globalrailwayreview.com": ("Global Railway Review", "press"),
    "railwaygazette.com": ("Railway Gazette International", "press"),
    "railtech.com": ("RailTech", "press"),
    "railway-news.com": ("Railway-News", "press"),
    "railway-technology.com": ("Railway Technology", "press"),
    "railjournal.com": ("International Railway Journal", "press"),
    "railengineer.co.uk": ("Rail Engineer", "press"),
    "railwaypro.com": ("Railway PRO", "press"),
    "railadvent.co.uk": ("RailAdvent", "press"),
    "newcivilengineer.com": ("New Civil Engineer", "press"),
    "smartrailworld.com": ("SmartRail World", "press"),
    "railbusinessdaily.com": ("Rail Business Daily", "press"),
    "case-studies.ai": ("Case-Studies.ai", "press"),
    "rollingstockworld.com": ("Rolling Stock World", "press"),
    "railway-international.com": ("Railway International", "press"),
    # operators and infrastructure managers
    "networkrail.co.uk": ("Network Rail", "operator"),
    "prorail.nl": ("ProRail", "operator"),
    "ns.nl": ("Dutch Railways (NS)", "operator"),
    "infrabel.be": ("Infrabel", "operator"),
    "sncf-reseau.com": ("SNCF Réseau", "operator"),
    "sncf.com": ("SNCF", "operator"),
    "deutschebahn.com": ("Deutsche Bahn", "operator"),
    "oebb.at": ("ÖBB", "operator"),
    "sbb.ch": ("SBB", "operator"),
    "trafikverket.se": ("Trafikverket", "operator"),
    "banenor.no": ("Bane NOR", "operator"),
    "bane.dk": ("Banedanmark", "operator"),
    "rfi.it": ("RFI", "operator"),
    "adif.es": ("Adif", "operator"),
    "irishrail.ie": ("Irish Rail", "operator"),
    "plk-sa.pl": ("PKP PLK", "operator"),
    "spravazeleznic.cz": ("Správa železnic", "operator"),
    "infraestruturasdeportugal.pt": ("Infraestruturas de Portugal", "operator"),
    "vayla.fi": ("Finnish Transport Infrastructure Agency", "operator"),
    "tfl.gov.uk": ("Transport for London", "operator"),
    "hs2.org.uk": ("HS2", "operator"),
    # vendors
    "siemens.com": ("Siemens Mobility", "vendor"),
    "alstom.com": ("Alstom", "vendor"),
    "hitachirail.com": ("Hitachi Rail", "vendor"),
    "knorr-bremse.com": ("Knorr-Bremse", "vendor"),
    "skf.com": ("SKF", "vendor"),
    "konux.com": ("KONUX", "vendor"),
    "nttdata.com": ("NTT DATA", "vendor"),
    "ibm.com": ("IBM", "vendor"),
    "wabteccorp.com": ("Wabtec", "vendor"),
    "stadlerrail.com": ("Stadler", "vendor"),
    "caf.net": ("CAF", "vendor"),
    "plassertheurer.com": ("Plasser & Theurer", "vendor"),
    "voestalpine.com": ("voestalpine Railway Systems", "vendor"),
    "nomad-digital.com": ("Nomad Digital", "vendor"),
    "thalesgroup.com": ("Thales", "vendor"),
    "sap.com": ("SAP", "vendor"),
    "ifs.com": ("IFS", "vendor"),
    "bentley.com": ("Bentley Systems", "vendor"),
    "hexagon.com": ("Hexagon", "vendor"),
    "aveva.com": ("AVEVA", "vendor"),
    # consultancies and engineering firms
    "kpmg.com": ("KPMG", "consultant"),
    "mckinsey.com": ("McKinsey", "consultant"),
    "bcg.com": ("BCG", "consultant"),
    "deloitte.com": ("Deloitte", "consultant"),
    "pwc.com": ("PwC", "consultant"),
    "ey.com": ("EY", "consultant"),
    "accenture.com": ("Accenture", "consultant"),
    "capgemini.com": ("Capgemini", "consultant"),
    "rolandberger.com": ("Roland Berger", "consultant"),
    "ramboll.com": ("Ramboll", "consultant"),
    "arcadis.com": ("Arcadis", "consultant"),
    "atkinsrealis.com": ("AtkinsRéalis", "consultant"),
    "mottmac.com": ("Mott MacDonald", "consultant"),
    "arup.com": ("Arup", "consultant"),
    "wsp.com": ("WSP", "consultant"),
    "systra.com": ("SYSTRA", "consultant"),
    # peer-reviewed publishers
    "mdpi.com": ("MDPI", "peer_reviewed"),
    "sciencedirect.com": ("ScienceDirect", "peer_reviewed"),
    "springer.com": ("Springer", "peer_reviewed"),
    "tandfonline.com": ("Taylor & Francis", "peer_reviewed"),
    "ieeexplore.ieee.org": ("IEEE Xplore", "peer_reviewed"),
    "sagepub.com": ("SAGE", "peer_reviewed"),
    "wiley.com": ("Wiley", "peer_reviewed"),
}


def _domains(evidence: str) -> list[str]:
    return [d for d, (_, ev) in CASE_STUDY_SOURCES.items() if ev == evidence]


# --- the case-study searches ---------------------------------------------
# (label, query, include_domains or None). Twelve searches per run.
# Open searches catch sources we have never heard of; domain searches make
# sure the known good sources are always covered. The word "case study"
# is in most queries on purpose: that is how these pages describe themselves.
CASE_STUDY_QUERIES = [
    ("open: maintenance", "railway maintenance case study results Europe", None),
    ("open: predictive", "rail infrastructure predictive maintenance case study operator", None),
    ("open: rolling stock", "rolling stock maintenance case study depot results", None),
    ("open: track inspection", "track inspection AI case study railway infrastructure manager", None),
    ("open: asset management", "railway asset management digital twin case study", None),
    ("open: condition monitoring", "railway signalling overhead line condition monitoring case study", None),
    ("EU research", "railway maintenance asset management demonstration results", _domains("eu_research")),
    ("trade press", "case study railway maintenance results", _domains("press")),
    ("operators", "predictive maintenance programme results railway", _domains("operator")),
    ("vendors", "railway customer case study maintenance", _domains("vendor")),
    ("consultants", "rail client case study maintenance asset management", _domains("consultant")),
    ("peer-reviewed", "railway maintenance case study", _domains("peer_reviewed")),
]

# Second pass (S13): name the operators. The first pass found that pages
# about a named railway's project are the ones that become case studies;
# generic "case study" searches mostly return papers and vendor brochures.
CASE_STUDY_BOOST_QUERIES = [
    ("boost: Network Rail", "Network Rail predictive maintenance results reduced", None),
    ("boost: ProRail NS", "ProRail OR \"Dutch Railways\" maintenance inspection results", None),
    ("boost: Deutsche Bahn", "Deutsche Bahn predictive maintenance results digital", None),
    ("boost: SNCF", "SNCF predictive maintenance results trains infrastructure", None),
    ("boost: Infrabel OBB SBB", "Infrabel OR ÖBB OR SBB maintenance monitoring results", None),
    ("boost: Nordics", "Trafikverket OR \"Bane NOR\" OR Banedanmark maintenance results", None),
    ("boost: Southern Europe", "Adif OR RFI OR Renfe OR Trenitalia predictive maintenance results", None),
    ("boost: case-study sites", "railway rail train maintenance inspection", ["case-studies.ai", "railway-news.com", "railwaypro.com"]),
]

CASE_STUDY_YEAR_FROM = 2025   # Monday slice: 2025 and 2026
CASE_STUDY_MAX_RESULTS = 15   # per search; 12 searches -> up to 180 pages
