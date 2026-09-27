"""
universe_builder.py — Dynamic stock universe with daily market-cap sorting.

Maintains large seed lists (~500 US, ~300 KR) and sorts by live market cap.
Uses in-memory cache + /tmp JSON fallback for Vercel serverless.

Usage:
    from lib.universe_builder import get_universe, US_NAMES, KR_NAMES
    data = get_universe("US")   # returns {"tickers": [...], "names": {...}, ...}
"""
import json
import os
import time
import logging
from datetime import datetime, timezone
from concurrent.futures import ThreadPoolExecutor, as_completed

import yfinance as yf

from lib.kr_universe import KR_CANDIDATES, KR_COMPANY_NAMES
from lib.tw_universe import TW_CANDIDATES, TW_COMPANY_NAMES

logger = logging.getLogger(__name__)

# ── Configuration ──
CACHE_TTL_SECONDS = 24 * 60 * 60   # 24 hours
CACHE_DIR = "/tmp/signal_pro_cache"
THREAD_WORKERS = 50
BUILD_TIMEOUT = 9.0                 # seconds — soft limit to stay within Vercel 10s
# The collector is not under Vercel's limit and must not be: a timed-out build
# keeps whatever resolved first — the mega caps at the head of US_SEED, then
# names in alphabetical order — and the top N of that is not the top N. Until
# 2026-09-21 about 82 of the US "top 250" were mid caps from A-D (AES, AIZ,
# ALLE, AOS, APA, BEN ...) while DUK, EQIX, GM, MMM, MO, NEM ... were missing.
COMPLETE_BUILD_TIMEOUT = 600.0
COMPLETE_SHARE = 0.95               # resolved / seeds for a build to count as complete

# ── In-memory cache ──
_cache = {}  # {"US": {...}, "KR": {...}}


# ════════════════════════════════════════════════════════════════
#  US SEED LIST — S&P 500 + major non-S&P large caps (~520)
# ════════════════════════════════════════════════════════════════
US_SEED = [
    # ── Top mega/large caps (~150, pre-sorted by approximate market cap) ──
    "AAPL", "NVDA", "MSFT", "GOOGL", "GOOG", "AMZN", "META", "BRK-B",
    "TSM", "AVGO", "LLY", "JPM", "V", "UNH", "TSLA", "WMT",
    "XOM", "MA", "JNJ", "PG", "COST", "HD", "ORCL", "ABBV",
    "MRK", "NFLX", "CRM", "BAC", "AMD", "CVX", "KO", "PEP",
    "TMO", "ACN", "LIN", "MCD", "ADBE", "CSCO", "WFC", "ABT",
    "DHR", "TXN", "PM", "NEE", "AMGN", "INTC", "UNP", "RTX",
    "CMCSA", "QCOM", "AMAT", "IBM", "GE", "ISRG", "NOW", "UBER",
    "INTU", "BKNG", "T", "SPGI", "GS", "BLK", "AXP", "SCHW",
    "MS", "GILD", "VRTX", "MDT", "SYK", "PLD", "DE", "CB",
    "MRSH", "C", "BMY", "COP", "LOW", "PANW", "ADP", "FISV",
    "SNPS", "CDNS", "KLAC", "LRCX", "MCHP", "FTNT", "REGN",
    "CRWD", "MNST", "ABNB", "CEG", "DASH", "MRVL", "ON", "FICO",
    "CARR", "CTAS", "DXCM", "EW", "IDXX", "MSCI", "ODFL", "VRSK",
    "WDAY", "ZS", "TT", "GEV", "APH", "SHW", "ITW", "ECL",
    "AFL", "AIG", "MET", "PRU", "TRV", "ALL", "HIG", "WTW",
    "ETN", "ROK", "EMR", "HON", "CAT", "CMI", "GD", "LMT",
    "NOC", "BA", "MU", "PLTR", "ARM", "SHOP", "APP", "BX",
    "KKR", "APO", "HLT", "MCO", "MCK", "BSX", "DIS", "PYPL",
    "PGR", "TMUS", "CME", "PH", "CRH", "NKE", "CI",
    "HCA", "NXPI",
    # ── Remaining S&P 500 + extras (alphabetical) ──
    "A", "ACGL", "ADI", "ADM", "ADSK", "AEE", "AEP", "AES",
    "AIZ", "AJG", "AKAM", "ALB", "ALGN", "ALLE", "AMCR", "AME",
    "AMP", "AMT", "ANET", "AON", "AOS", "APA", "APD", "APTV",
    "ARE", "ARES", "ATO", "AVB", "AVY", "AWK", "AXON", "AZO",
    "BALL", "BAX", "BBY", "BDX", "BEN", "BF-B", "BG", "BIIB",
    "BK", "BKR", "BLDR", "BR", "BRO", "BXP", "CAG", "CAH",
    "CBRE", "CCI", "CCL", "CDW", "CF", "CFG", "CHD", "CHRW",
    "CHTR", "CIEN", "CINF", "CL", "CLX", "CMG", "CMS", "CNC", "CNP",
    "COF", "COIN", "COO", "COR", "CPAY", "CPB", "CPRT", "CPT",
    "CRL", "CSGP", "CSX", "CTRA", "CTSH", "CTVA", "CVNA", "CVS",
    "D", "DAL", "DD", "DDOG", "DECK", "DELL", "DG", "DGX",
    "DHI", "DLR", "DLTR", "DOC", "DOV", "DOW", "DPZ", "DRI",
    "DTE", "DUK", "DVA", "DVN", "EA", "EBAY", "ED", "EFX",
    "EG", "EIX", "EL", "ELV", "EME", "EOG", "EPAM", "EQIX",
    "EQR", "EQT", "ERIE", "ES", "ESS", "ETR", "EVRG", "EXC",
    "EXE", "EXPD", "EXPE", "EXR", "F", "FANG", "FAST", "FCX",
    "FDS", "FDX", "FE", "FFIV", "FIS", "FITB", "FIX", "FOX",
    "FOXA", "FRT", "FSLR", "FTV", "GDDY", "GEHC", "GEN", "GIS",
    "GL", "GLW", "GM", "GNRC", "GPC", "GPN", "GRMN", "GWW",
    "HAL", "HAS", "HBAN", "HII", "HOLX", "HOOD", "HPE", "HPQ",
    "HRL", "HSIC", "HST", "HSY", "HUBB", "HUM", "HWM", "IBKR",
    "ICE", "IEX", "IFF", "INCY", "INVH", "IP", "IQV", "IR",
    "IRM", "IT", "IVZ", "J", "JBHT", "JBL", "JCI", "JKHY",
    "KDP", "KEY", "KEYS", "KHC", "KIM", "KMB", "KMI", "KR",
    "KVUE", "L", "LDOS", "LEN", "LH", "LHX", "LII",
    "LNT", "LULU", "LUV", "LVS", "LW", "LYB", "LYV", "MAA",
    "MAR", "MAS", "MDLZ", "MGM", "MKC", "MLM", "MMM", "MO", "MOH", "MOS",
    "MPC", "MPWR", "MRNA", "MSI", "MTB", "MTCH", "MTD", "NCLH",
    "NDAQ", "NDSN", "NEM", "NI", "NRG", "NSC", "NTAP", "NTRS",
    "NUE", "NVR", "NWS", "NWSA", "O", "OKE", "OMC", "ORLY",
    "OTIS", "OXY", "PAYC", "PAYX", "PCAR", "PCG", "PEG", "PFE",
    "PFG", "PHM", "PKG", "PNC", "PNR", "PNW", "PODD",
    "POOL", "PPG", "PPL", "PSA", "PSX", "PTC", "PWR", "RCL",
    "REG", "RF", "RJF", "RL", "RMD", "ROL", "ROP", "ROST",
    "RSG", "RVTY", "SBAC", "SBUX", "SJM", "SLB", "SMCI", "SNA",
    "SO", "SOLV", "SPG", "SRE", "STE", "STLD", "STT", "STX",
    "STZ", "SW", "SWK", "SWKS", "SYF", "SYY", "TAP", "TDG",
    "TDY", "TECH", "TEL", "TER", "TFC", "TGT", "TJX", "TKO",
    "TPL", "TPR", "TRGP", "TRMB", "TROW", "TSCO", "TSN", "TTD",
    "TTWO", "TXT", "TYL", "UAL", "UDR", "UHS", "ULTA", "UPS",
    "URI", "USB", "VICI", "VLO", "VLTO", "VMC", "VRSN", "VST",
    "VTR", "VTRS", "VZ", "WAB", "WAT", "WBD", "WDC", "WEC",
    "WELL", "WM", "WMB", "WRB", "WSM", "WST", "WY", "WYNN",
    "XEL", "XYL", "XYZ", "YUM", "ZBH", "ZBRA", "ZTS",
    # ── Non-S&P 500 large-caps ──
    "MELI", "NET", "TEAM", "ZM", "SNOW", "ENPH", "SEDG", "RIVN",
    "LCID", "ROKU", "SE", "SPOT", "SNAP", "PINS", "U", "RBLX",
    "DUOL", "BILL", "FOUR", "GRAB", "NU",
]


# ════════════════════════════════════════════════════════════════
#  US COMPANY NAMES — Consolidated from all files
# ════════════════════════════════════════════════════════════════
US_NAMES = {
    "A": "Agilent Technologies",
    "AAPL": "Apple",
    "ABBV": "AbbVie",
    "ABNB": "Airbnb",
    "ABT": "Abbott Labs",
    "ACGL": "Arch Capital Group",
    "ACN": "Accenture",
    "ADBE": "Adobe",
    "ADI": "Analog Devices",
    "ADM": "Archer Daniels Midland",
    "ADP": "ADP",
    "ADSK": "Autodesk",
    "AEE": "Ameren",
    "AEP": "American Electric Power",
    "AES": "AES",
    "AFL": "Aflac",
    "AIG": "AIG",
    "AIZ": "Assurant",
    "AJG": "Arthur J. Gallagher",
    "AKAM": "Akamai Technologies",
    "ALB": "Albemarle",
    "ALGN": "Align Technology",
    "ALL": "Allstate",
    "ALLE": "Allegion",
    "AMAT": "Applied Materials",
    "AMCR": "Amcor",
    "AMD": "AMD",
    "AME": "Ametek",
    "AMGN": "Amgen",
    "AMP": "Ameriprise Financial",
    "AMT": "American Tower",
    "AMZN": "Amazon",
    "ANET": "Arista Networks",
    "AON": "Aon",
    "AOS": "A. O. Smith",
    "APA": "APA",
    "APD": "Air Products",
    "APH": "Amphenol",
    "APO": "Apollo Global Management",
    "APP": "AppLovin",
    "APTV": "Aptiv",
    "ARE": "Alexandria Real Estate",
    "ARES": "Ares Management",
    "ARM": "Arm Holdings",
    "ATO": "Atmos Energy",
    "AVB": "AvalonBay Communities",
    "AVGO": "Broadcom",
    "AVY": "Avery Dennison",
    "AWK": "American Water Works",
    "AXON": "Axon Enterprise",
    "AXP": "American Express",
    "AZO": "AutoZone",
    "BA": "Boeing",
    "BAC": "Bank of America",
    "BALL": "Ball Corp",
    "BAX": "Baxter International",
    "BBY": "Best Buy",
    "BDX": "Becton Dickinson",
    "BEN": "Franklin Templeton",
    "BF-B": "Brown-Forman",
    "BG": "Bunge Global",
    "BIIB": "Biogen",
    "BILL": "BILL Holdings",
    "BK": "BNY Mellon",
    "BKNG": "Booking Holdings",
    "BKR": "Baker Hughes",
    "BLDR": "Builders FirstSource",
    "BLK": "BlackRock",
    "BMY": "Bristol-Myers Squibb",
    "BR": "Broadridge Financial",
    "BRK-B": "Berkshire Hathaway",
    "BRO": "Brown & Brown",
    "BSX": "Boston Scientific",
    "BX": "Blackstone",
    "BXP": "BXP Inc",
    "C": "Citigroup",
    "CAG": "Conagra Brands",
    "CAH": "Cardinal Health",
    "CARR": "Carrier Global",
    "CAT": "Caterpillar",
    "CB": "Chubb",
    "CBRE": "CBRE Group",
    "CCI": "Crown Castle",
    "CCL": "Carnival",
    "CDNS": "Cadence Design",
    "CDW": "CDW",
    "CEG": "Constellation Energy",
    "CF": "CF Industries",
    "CFG": "Citizens Financial",
    "CHD": "Church & Dwight",
    "CHRW": "C.H. Robinson",
    "CHTR": "Charter Communications",
    "CI": "Cigna",
    "CIEN": "Ciena",
    "CINF": "Cincinnati Financial",
    "CL": "Colgate-Palmolive",
    "CLX": "Clorox",
    "CMCSA": "Comcast",
    "CME": "CME Group",
    "CMG": "Chipotle",
    "CMI": "Cummins",
    "CMS": "CMS Energy",
    "CNC": "Centene",
    "CNP": "CenterPoint Energy",
    "COF": "Capital One",
    "COIN": "Coinbase",
    "COO": "Cooper Companies",
    "COP": "ConocoPhillips",
    "COR": "Cencora",
    "COST": "Costco",
    "CPAY": "Corpay",
    "CPB": "Campbell's",
    "CPRT": "Copart",
    "CPT": "Camden Property Trust",
    "CRH": "CRH",
    "CRL": "Charles River Labs",
    "CRM": "Salesforce",
    "CRWD": "CrowdStrike",
    "CSCO": "Cisco",
    "CSGP": "CoStar Group",
    "CSX": "CSX",
    "CTAS": "Cintas",
    "CTRA": "Coterra",
    "CTSH": "Cognizant",
    "CTVA": "Corteva",
    "CVNA": "Carvana",
    "CVS": "CVS Health",
    "CVX": "Chevron",
    "D": "Dominion Energy",
    "DAL": "Delta Air Lines",
    "DASH": "DoorDash",
    "DD": "DuPont",
    "DDOG": "Datadog",
    "DE": "John Deere",
    "DECK": "Deckers Brands",
    "DELL": "Dell Technologies",
    "DG": "Dollar General",
    "DGX": "Quest Diagnostics",
    "DHI": "D.R. Horton",
    "DHR": "Danaher",
    "DIS": "Walt Disney",
    "DLR": "Digital Realty",
    "DLTR": "Dollar Tree",
    "DOC": "Healthpeak Properties",
    "DOV": "Dover",
    "DOW": "Dow",
    "DPZ": "Domino's",
    "DRI": "Darden Restaurants",
    "DTE": "DTE Energy",
    "DUOL": "Duolingo",
    "DUK": "Duke Energy",
    "DVA": "DaVita",
    "DVN": "Devon Energy",
    "DXCM": "DexCom",
    "EA": "Electronic Arts",
    "EBAY": "eBay",
    "ECL": "Ecolab",
    "ED": "Consolidated Edison",
    "EFX": "Equifax",
    "EG": "Everest Group",
    "EIX": "Edison International",
    "EL": "Estée Lauder",
    "ELV": "Elevance Health",
    "EME": "Emcor",
    "EMR": "Emerson Electric",
    "ENPH": "Enphase Energy",
    "EOG": "EOG Resources",
    "EPAM": "EPAM Systems",
    "EQIX": "Equinix",
    "EQR": "Equity Residential",
    "EQT": "EQT",
    "ERIE": "Erie Insurance",
    "ES": "Eversource Energy",
    "ESS": "Essex Property Trust",
    "ETN": "Eaton Corp",
    "ETR": "Entergy",
    "EVRG": "Evergy",
    "EW": "Edwards Lifesciences",
    "EXC": "Exelon",
    "EXE": "Expand Energy",
    "EXPD": "Expeditors International",
    "EXPE": "Expedia Group",
    "EXR": "Extra Space Storage",
    "F": "Ford Motor",
    "FANG": "Diamondback Energy",
    "FAST": "Fastenal",
    "FCX": "Freeport-McMoRan",
    "FDS": "FactSet",
    "FDX": "FedEx",
    "FE": "FirstEnergy",
    "FFIV": "F5 Networks",
    "FICO": "Fair Isaac",
    "FIS": "FIS",
    "FISV": "Fiserv",
    "FITB": "Fifth Third Bancorp",
    "FIX": "Comfort Systems USA",
    "FOUR": "Shift4 Payments",
    "FOX": "Fox Corp",
    "FOXA": "Fox Corp",
    "FRT": "Federal Realty",
    "FSLR": "First Solar",
    "FTNT": "Fortinet",
    "FTV": "Fortive",
    "GD": "General Dynamics",
    "GDDY": "GoDaddy",
    "GE": "GE Aerospace",
    "GEHC": "GE HealthCare",
    "GEN": "Gen Digital",
    "GEV": "GE Vernova",
    "GILD": "Gilead Sciences",
    "GIS": "General Mills",
    "GL": "Globe Life",
    "GLW": "Corning",
    "GM": "General Motors",
    "GNRC": "Generac",
    "GOOG": "Alphabet",
    "GOOGL": "Alphabet",
    "GPC": "Genuine Parts",
    "GPN": "Global Payments",
    "GRAB": "Grab Holdings",
    "GRMN": "Garmin",
    "GS": "Goldman Sachs",
    "GWW": "W.W. Grainger",
    "HAL": "Halliburton",
    "HAS": "Hasbro",
    "HBAN": "Huntington Bancshares",
    "HCA": "HCA Healthcare",
    "HD": "Home Depot",
    "HIG": "Hartford Financial",
    "HII": "Huntington Ingalls",
    "HLT": "Hilton",
    "HOLX": "Hologic",
    "HON": "Honeywell",
    "HOOD": "Robinhood",
    "HPE": "Hewlett Packard Enterprise",
    "HPQ": "HP",
    "HRL": "Hormel Foods",
    "HSIC": "Henry Schein",
    "HST": "Host Hotels & Resorts",
    "HSY": "Hershey",
    "HUBB": "Hubbell",
    "HUM": "Humana",
    "HWM": "Howmet Aerospace",
    "IBKR": "Interactive Brokers",
    "IBM": "IBM",
    "ICE": "Intercontinental Exchange",
    "IDXX": "IDEXX Labs",
    "IEX": "IDEX",
    "IFF": "Intl Flavors & Fragrances",
    "INCY": "Incyte",
    "INTC": "Intel",
    "INTU": "Intuit",
    "INVH": "Invitation Homes",
    "IP": "International Paper",
    "IQV": "IQVIA",
    "IR": "Ingersoll Rand",
    "IRM": "Iron Mountain",
    "ISRG": "Intuitive Surgical",
    "IT": "Gartner",
    "ITW": "Illinois Tool Works",
    "IVZ": "Invesco",
    "J": "Jacobs Solutions",
    "JBHT": "J.B. Hunt",
    "JBL": "Jabil",
    "JCI": "Johnson Controls",
    "JKHY": "Jack Henry",
    "JNJ": "Johnson & Johnson",
    "JPM": "JPMorgan Chase",
    "KDP": "Keurig Dr Pepper",
    "KEY": "KeyCorp",
    "KEYS": "Keysight Technologies",
    "KHC": "Kraft Heinz",
    "KIM": "Kimco Realty",
    "KKR": "KKR",
    "KLAC": "KLA Corp",
    "KMB": "Kimberly-Clark",
    "KMI": "Kinder Morgan",
    "KO": "Coca-Cola",
    "KR": "Kroger",
    "KVUE": "Kenvue",
    "L": "Loews",
    "LCID": "Lucid Motors",
    "LDOS": "Leidos",
    "LEN": "Lennar",
    "LH": "Labcorp",
    "LHX": "L3Harris",
    "LII": "Lennox International",
    "LIN": "Linde",
    "LLY": "Eli Lilly",
    "LMT": "Lockheed Martin",
    "LNT": "Alliant Energy",
    "LOW": "Lowe's",
    "LRCX": "Lam Research",
    "LULU": "Lululemon",
    "LUV": "Southwest Airlines",
    "LVS": "Las Vegas Sands",
    "LW": "Lamb Weston",
    "LYB": "LyondellBasell",
    "LYV": "Live Nation",
    "MA": "Mastercard",
    "MAA": "Mid-America Apartments",
    "MAR": "Marriott International",
    "MAS": "Masco",
    "MCD": "McDonald's",
    "MCHP": "Microchip Tech",
    "MCK": "McKesson",
    "MCO": "Moody's",
    "MDLZ": "Mondelez",
    "MDT": "Medtronic",
    "MELI": "MercadoLibre",
    "MET": "MetLife",
    "META": "Meta Platforms",
    "MGM": "MGM Resorts",
    "MKC": "McCormick",
    "MLM": "Martin Marietta",
    "MMM": "3M",
    "MNST": "Monster Beverage",
    "MO": "Altria",
    "MOH": "Molina Healthcare",
    "MOS": "Mosaic",
    "MPC": "Marathon Petroleum",
    "MPWR": "Monolithic Power",
    "MRK": "Merck",
    "MRNA": "Moderna",
    "MRSH": "Marsh McLennan",
    "MRVL": "Marvell Tech",
    "MS": "Morgan Stanley",
    "MSCI": "MSCI Inc",
    "MSFT": "Microsoft",
    "MSI": "Motorola Solutions",
    "MTB": "M&T Bank",
    "MTCH": "Match Group",
    "MTD": "Mettler Toledo",
    "MU": "Micron Technology",
    "NCLH": "Norwegian Cruise Line",
    "NDAQ": "Nasdaq",
    "NDSN": "Nordson",
    "NEE": "NextEra Energy",
    "NEM": "Newmont",
    "NET": "Cloudflare",
    "NFLX": "Netflix",
    "NI": "NiSource",
    "NKE": "Nike",
    "NOC": "Northrop Grumman",
    "NOW": "ServiceNow",
    "NRG": "NRG Energy",
    "NSC": "Norfolk Southern",
    "NTAP": "NetApp",
    "NTRS": "Northern Trust",
    "NU": "Nu Holdings",
    "NUE": "Nucor",
    "NVDA": "NVIDIA",
    "NVR": "NVR",
    "NWS": "News Corp",
    "NWSA": "News Corp",
    "NXPI": "NXP Semiconductors",
    "O": "Realty Income",
    "ODFL": "Old Dominion Freight",
    "OKE": "Oneok",
    "OMC": "Omnicom Group",
    "ON": "ON Semiconductor",
    "ORCL": "Oracle",
    "ORLY": "O'Reilly Auto Parts",
    "OTIS": "Otis Worldwide",
    "OXY": "Occidental Petroleum",
    "PANW": "Palo Alto Networks",
    "PAYC": "Paycom",
    "PAYX": "Paychex",
    "PCAR": "Paccar",
    "PCG": "PG&E",
    "PEG": "PSEG",
    "PEP": "PepsiCo",
    "PFE": "Pfizer",
    "PFG": "Principal Financial",
    "PG": "Procter & Gamble",
    "PGR": "Progressive",
    "PH": "Parker Hannifin",
    "PHM": "PulteGroup",
    "PINS": "Pinterest",
    "PKG": "Packaging Corp",
    "PLD": "Prologis",
    "PLTR": "Palantir",
    "PM": "Philip Morris",
    "PNC": "PNC Financial",
    "PNR": "Pentair",
    "PNW": "Pinnacle West",
    "PODD": "Insulet",
    "POOL": "Pool Corp",
    "PPG": "PPG Industries",
    "PPL": "PPL Corp",
    "PRU": "Prudential",
    "PSA": "Public Storage",
    "PSX": "Phillips 66",
    "PTC": "PTC",
    "PWR": "Quanta Services",
    "PYPL": "PayPal",
    "QCOM": "Qualcomm",
    "RBLX": "Roblox",
    "RCL": "Royal Caribbean",
    "REG": "Regency Centers",
    "REGN": "Regeneron",
    "RF": "Regions Financial",
    "RIVN": "Rivian",
    "RJF": "Raymond James",
    "RL": "Ralph Lauren",
    "RMD": "ResMed",
    "ROK": "Rockwell Automation",
    "ROKU": "Roku",
    "ROL": "Rollins",
    "ROP": "Roper Technologies",
    "ROST": "Ross Stores",
    "RSG": "Republic Services",
    "RTX": "RTX Corp",
    "RVTY": "Revvity",
    "SBAC": "SBA Communications",
    "SBUX": "Starbucks",
    "SCHW": "Charles Schwab",
    "SE": "Sea Limited",
    "SEDG": "SolarEdge",
    "SHOP": "Shopify",
    "SHW": "Sherwin-Williams",
    "SJM": "J.M. Smucker",
    "SLB": "Schlumberger",
    "SMCI": "Supermicro",
    "SNA": "Snap-on",
    "SNAP": "Snap Inc",
    "SNOW": "Snowflake",
    "SNPS": "Synopsys",
    "SO": "Southern Company",
    "SOLV": "Solventum",
    "SPG": "Simon Property Group",
    "SPGI": "S&P Global",
    "SPOT": "Spotify",
    "SRE": "Sempra",
    "STE": "Steris",
    "STLD": "Steel Dynamics",
    "STT": "State Street",
    "STX": "Seagate Technology",
    "STZ": "Constellation Brands",
    "SW": "Smurfit Westrock",
    "SWK": "Stanley Black & Decker",
    "SWKS": "Skyworks Solutions",
    "SYF": "Synchrony Financial",
    "SYK": "Stryker",
    "SYY": "Sysco",
    "T": "AT&T",
    "TAP": "Molson Coors",
    "TDG": "TransDigm Group",
    "TDY": "Teledyne Technologies",
    "TEAM": "Atlassian",
    "TECH": "Bio-Techne",
    "TEL": "TE Connectivity",
    "TER": "Teradyne",
    "TFC": "Truist Financial",
    "TGT": "Target",
    "TJX": "TJX Companies",
    "TKO": "TKO Group Holdings",
    "TMO": "Thermo Fisher",
    "TMUS": "T-Mobile US",
    "TPL": "Texas Pacific Land",
    "TPR": "Tapestry",
    "TRGP": "Targa Resources",
    "TRMB": "Trimble",
    "TROW": "T. Rowe Price",
    "TRV": "Travelers",
    "TSCO": "Tractor Supply",
    "TSLA": "Tesla",
    "TSM": "TSMC",
    "TSN": "Tyson Foods",
    "TT": "Trane Technologies",
    "TTD": "Trade Desk",
    "TTWO": "Take-Two Interactive",
    "TXN": "Texas Instruments",
    "TXT": "Textron",
    "TYL": "Tyler Technologies",
    "U": "Unity Software",
    "UAL": "United Airlines",
    "UBER": "Uber",
    "UDR": "UDR",
    "UHS": "Universal Health Services",
    "ULTA": "Ulta Beauty",
    "UNH": "UnitedHealth",
    "UNP": "Union Pacific",
    "UPS": "United Parcel Service",
    "URI": "United Rentals",
    "USB": "U.S. Bancorp",
    "V": "Visa",
    "VICI": "Vici Properties",
    "VLO": "Valero Energy",
    "VLTO": "Veralto",
    "VMC": "Vulcan Materials",
    "VRSK": "Verisk Analytics",
    "VRSN": "VeriSign",
    "VRTX": "Vertex Pharma",
    "VST": "Vistra Corp",
    "VTR": "Ventas",
    "VTRS": "Viatris",
    "VZ": "Verizon",
    "WAB": "Wabtec",
    "WAT": "Waters Corp",
    "WBD": "Warner Bros. Discovery",
    "WDAY": "Workday",
    "WDC": "Western Digital",
    "WEC": "WEC Energy Group",
    "WELL": "Welltower",
    "WFC": "Wells Fargo",
    "WM": "Waste Management",
    "WMB": "Williams Companies",
    "WMT": "Walmart",
    "WRB": "W.R. Berkley",
    "WSM": "Williams-Sonoma",
    "WST": "West Pharmaceutical",
    "WTW": "Willis Towers Watson",
    "WY": "Weyerhaeuser",
    "WYNN": "Wynn Resorts",
    "XEL": "Xcel Energy",
    "XOM": "ExxonMobil",
    "XYL": "Xylem",
    "XYZ": "Block Inc",
    "YUM": "Yum! Brands",
    "ZBH": "Zimmer Biomet",
    "ZBRA": "Zebra Technologies",
    "ZM": "Zoom",
    "ZS": "Zscaler",
    "ZTS": "Zoetis",
}

# KR seed — imported from kr_universe.py
KR_SEED = KR_CANDIDATES
KR_NAMES = KR_COMPANY_NAMES

# Taiwan (TWSE) — added 2026-05-01
TW_SEED = TW_CANDIDATES
TW_NAMES = TW_COMPANY_NAMES


# ════════════════════════════════════════════════════════════════
#  CACHE MANAGEMENT
# ════════════════════════════════════════════════════════════════

def _today_str():
    return datetime.now(timezone.utc).strftime("%Y-%m-%d")


def _cache_path(market):
    return os.path.join(CACHE_DIR, f"universe_{market}.json")


def _is_stale(entry):
    """Check if cache entry is older than CACHE_TTL_SECONDS."""
    epoch = entry.get("built_at_epoch", 0)
    return (time.time() - epoch) > CACHE_TTL_SECONDS


def _load_file_cache(market):
    """Load cache from /tmp JSON file."""
    path = _cache_path(market)
    try:
        if os.path.exists(path):
            with open(path, "r") as f:
                return json.load(f)
    except Exception:
        pass
    return None


def _save_file_cache(market, entry):
    """Save cache to /tmp JSON file."""
    try:
        os.makedirs(CACHE_DIR, exist_ok=True)
        with open(_cache_path(market), "w") as f:
            json.dump(entry, f)
    except Exception:
        pass  # /tmp write failure is non-fatal


# ════════════════════════════════════════════════════════════════
#  UNIVERSE BUILDER
# ════════════════════════════════════════════════════════════════

def _fetch_market_cap(ticker):
    """Fetch market cap for a single ticker via yfinance fast_info."""
    try:
        mc = yf.Ticker(ticker).fast_info.market_cap
        return (ticker, mc if mc and mc > 0 else 0)
    except Exception:
        return (ticker, 0)


def _seeds_and_names_for_market(market):
    """Return (seeds_list, names_dict) for a given market. Falls back to US."""
    m = (market or "US").upper()
    if m == "KR":
        return list(KR_SEED), dict(KR_NAMES)
    if m == "TW":
        return list(TW_SEED), dict(TW_NAMES)
    return list(US_SEED), dict(US_NAMES)


def _build_universe(market, timeout=BUILD_TIMEOUT):
    """
    Build sorted universe by fetching live market caps.
    Uses ThreadPoolExecutor for parallel fetching.
    Has a soft timeout (default: Vercel's function limit); a build that hits it
    is partial — see COMPLETE_BUILD_TIMEOUT.
    """
    seeds, names_dict = _seeds_and_names_for_market(market)

    # De-duplicate seeds
    seen = set()
    unique_seeds = []
    for s in seeds:
        if s not in seen:
            seen.add(s)
            unique_seeds.append(s)
    seeds = unique_seeds

    market_caps = {}
    failed = []
    start_time = time.time()

    with ThreadPoolExecutor(max_workers=THREAD_WORKERS) as executor:
        futures = {executor.submit(_fetch_market_cap, t): t for t in seeds}
        for future in as_completed(futures):
            ticker, mcap = future.result()
            if mcap and mcap > 0:
                market_caps[ticker] = mcap
            else:
                failed.append(ticker)

            # Soft timeout: save what we have and stop
            if time.time() - start_time > timeout:
                # Cancel remaining futures
                for f in futures:
                    f.cancel()
                logger.warning(
                    "Universe build timed out after %.1fs, "
                    "resolved %d/%d tickers",
                    timeout, len(market_caps), len(seeds)
                )
                break

    # Sort resolved tickers by market cap descending
    sorted_resolved = sorted(
        market_caps.keys(), key=lambda t: market_caps[t], reverse=True
    )

    # Append unresolved tickers in original seed order (already ~sorted by mcap)
    resolved_set = set(sorted_resolved)
    unresolved = [t for t in seeds if t not in resolved_set]
    all_tickers = sorted_resolved + unresolved

    now = datetime.now(timezone.utc)
    return {
        "built_at": now.isoformat(),
        "built_at_epoch": now.timestamp(),
        "seed_count": len(seeds),
        "resolved_count": len(sorted_resolved),
        "failed_count": len(failed),
        "tickers": all_tickers,
        "market_caps": market_caps,
        "names": names_dict,
    }


# ════════════════════════════════════════════════════════════════
#  PUBLIC API
# ════════════════════════════════════════════════════════════════

def build_complete_universe(market, timeout=COMPLETE_BUILD_TIMEOUT):
    """A fresh build for the collector: no in-memory or /tmp cache (a /tmp file
    on the Mac can hold a partial Vercel-style build), no 9-second cut.
    Adds "complete": resolved market caps for >= COMPLETE_SHARE of the seeds."""
    entry = _build_universe(market.upper(), timeout=timeout)
    entry["complete"] = entry["resolved_count"] >= COMPLETE_SHARE * max(entry["seed_count"], 1)
    return entry


def get_universe(market="US"):
    """
    Get the daily universe sorted by market cap (cached).
    Rebuilds automatically if cache is stale or missing.

    Returns dict with:
        tickers: list[str]       — sorted by market cap desc
        names: dict[str, str]    — ticker → company name
        market_caps: dict        — ticker → market cap value
        built_at: str            — ISO timestamp
        from_cache: bool
        total_available: int     — number of resolved tickers
    """
    market = market.upper()

    # 1. Check in-memory cache
    entry = _cache.get(market)
    if entry and not _is_stale(entry):
        return _format_response(entry, from_cache=True)

    # 2. Check /tmp file cache
    entry_file = _load_file_cache(market)
    if entry_file and not _is_stale(entry_file):
        _cache[market] = entry_file  # promote to in-memory
        return _format_response(entry_file, from_cache=True)

    # 3. Try to rebuild
    try:
        new_entry = _build_universe(market)
        if new_entry["resolved_count"] > 0:
            _cache[market] = new_entry
            _save_file_cache(market, new_entry)
            return _format_response(new_entry, from_cache=False)
    except Exception as e:
        logger.error("Universe build failed: %s", e)

    # 4. Fallback: use stale cache if available
    stale = entry or entry_file
    if stale:
        _cache[market] = stale
        return _format_response(stale, from_cache=True)

    # 5. Last resort: return seed list unsorted (zero network calls)
    seeds, names = _seeds_and_names_for_market(market)
    return {
        "tickers": seeds,
        "names": names,
        "market_caps": {},
        "built_at": "",
        "from_cache": False,
        "total_available": len(seeds),
    }


def _format_response(entry, from_cache):
    return {
        "tickers": entry["tickers"],
        "names": entry.get("names", {}),
        "market_caps": entry.get("market_caps", {}),
        "built_at": entry.get("built_at", ""),
        "from_cache": from_cache,
        "total_available": len(entry["tickers"]),
        "resolved_count": entry.get("resolved_count", 0),
    }


def get_all_company_names():
    """
    Return merged US + KR + TW company names from static seed dicts.
    No yfinance calls — instant. Used by analyze.py and scan-ticker.
    """
    return {**US_NAMES, **KR_NAMES, **TW_NAMES}
