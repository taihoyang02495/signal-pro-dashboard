"""
batch_signal.py — Signal Pro Batch: Daily Signal Inflection Scanner
====================================================================
Scans the top 250 US equities (S&P 500 + NASDAQ) by market cap,
detects trading signal changes over the last N business days,
and generates an HTML report.

Usage:
  python3 batch_signal.py                              # Top 250 US / 150 KR, 10-day lookback
  python3 batch_signal.py --tickers NVDA,MSFT,GOOGL    # Custom tickers
  python3 batch_signal.py --tickers @watchlist.txt      # From file
  python3 batch_signal.py --lookback 15 --years 5       # Override defaults

Built on Trading Signal v1 (signal_pro.py).
"""

import sys
import os
import time
import warnings
warnings.filterwarnings("ignore")

import yfinance as yf
import pandas as pd
import numpy as np
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.lines import Line2D
import base64
from io import BytesIO
from datetime import date, timedelta

from lib.signal_pro import ema, rsi, macd_lines, bollinger, sma

# ── CANDIDATE S&P 500 + NASDAQ LARGE-CAP TICKERS (~520 for top-250 ranking) ──
# Source: signal-pro-vercel/lib/universe_builder.py (synced 2026-02-25)
CANDIDATES = [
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

# ── US COMPANY NAMES — Clean short names (no suffix stripping needed) ────────
# Source: signal-pro-vercel/lib/universe_builder.py (synced 2026-02-25)
US_COMPANY_NAMES = {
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
    "EL": "Estee Lauder",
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

# ── KOREAN (KOSPI + KOSDAQ) CANDIDATE TICKERS (~341) ────────────────────────
# Source: signal-pro-vercel/lib/kr_universe.py (audited 2026-02-24, 99.1% valid)
# Excludes 3 invalid tickers: 000060.KS, 007630.KS, 034300.KS
CANDIDATES_KR = [
    # ── KOSPI — Mega / Large caps ──
    "005930.KS",  # Samsung Electronics
    "000660.KS",  # SK Hynix
    "373220.KS",  # LG Energy Solution
    "207940.KS",  # Samsung Biologics
    "006400.KS",  # Samsung SDI
    "051910.KS",  # LG Chem
    "005380.KS",  # Hyundai Motor
    "000270.KS",  # Kia
    "035420.KS",  # Naver
    "035720.KS",  # Kakao
    "068270.KS",  # Celltrion
    "105560.KS",  # KB Financial
    "055550.KS",  # Shinhan Financial
    "005490.KS",  # POSCO Holdings
    "012330.KS",  # Hyundai Mobis
    "028260.KS",  # Samsung C&T
    "003670.KS",  # POSCO Future M
    "066570.KS",  # LG Electronics
    "259960.KS",  # Krafton
    "034730.KS",  # SK Inc
    "003550.KS",  # LG Corp
    "032830.KS",  # Samsung Life
    "096770.KS",  # SK Innovation
    "086790.KS",  # Hana Financial
    "316140.KS",  # Woori Financial
    "009150.KS",  # Samsung Electro-Mechanics
    "017670.KS",  # SK Telecom
    "030200.KS",  # KT
    "000810.KS",  # Samsung Fire & Marine
    "018260.KS",  # Samsung SDS
    "033780.KS",  # KT&G
    "352820.KS",  # HYBE
    "003490.KS",  # Korean Air
    "011200.KS",  # HMM
    "138040.KS",  # Meritz Financial
    "010130.KS",  # Korea Zinc
    "090430.KS",  # Amorepacific
    "267250.KS",  # HD Hyundai
    "009540.KS",  # HD Korea Shipbuilding
    "011070.KS",  # LG Innotek
    "024110.KS",  # Industrial Bank of Korea
    "000720.KS",  # Hyundai E&C
    "015760.KS",  # Korea Electric Power
    "047050.KS",  # POSCO International
    "004020.KS",  # Hyundai Steel
    "036570.KS",  # NCsoft
    "302440.KS",  # SK Bioscience
    "010140.KS",  # Samsung Heavy Industries
    "326030.KS",  # SK Biopharmaceuticals
    "180640.KS",  # Hanjin Kal
    "161390.KS",  # Hankook Tire
    "097950.KS",  # CJ CheilJedang
    "402340.KS",  # SK Square
    "005830.KS",  # DB Insurance
    "034220.KS",  # LG Display
    "006800.KS",  # Mirae Asset Securities
    "128940.KS",  # Hanmi Pharm
    "000100.KS",  # Yuhan Corp
    "051900.KS",  # LG H&H
    "016360.KS",  # Samsung Securities
    "271560.KS",  # Orion
    "009830.KS",  # Hanwha Solutions
    "272210.KS",  # Hanwha Systems
    "010950.KS",  # S-Oil
    "034020.KS",  # Doosan Enerbility
    "042660.KS",  # Hanwha Ocean
    "241560.KS",  # Doosan Bobcat
    "011780.KS",  # Kumho Petrochemical
    "002790.KS",  # Amorepacific Group
    "021240.KS",  # Coway
    "000880.KS",  # Hanwha Corp
    "004170.KS",  # Shinsegae
    "139480.KS",  # E-Mart
    "007070.KS",  # GS Retail
    "078930.KS",  # GS
    "069960.KS",  # Hyundai Department Store
    # ── KOSPI — Defense / Aerospace / Shipbuilding ──
    "012450.KS",  # Hanwha Aerospace
    "329180.KS",  # HD Hyundai Heavy Industries
    "267260.KS",  # HD Hyundai Electric
    "443060.KS",  # HD Hyundai Marine Solution
    "064350.KS",  # Hyundai Rotem
    "047810.KS",  # Korea Aerospace Industries (KAI)
    "079550.KS",  # LIG Nex1
    # ── KOSPI — Platform / Fintech ──
    "323410.KS",  # KakaoBank
    "377300.KS",  # KakaoPay
    # ── KOSPI — Gaming / Entertainment ──
    "462870.KS",  # SHIFT UP
    "251270.KS",  # Netmarble
    "181710.KS",  # NHN
    "192080.KS",  # DoubleUGames
    "034120.KS",  # SBS Media Holdings
    "030000.KS",  # Cheil Worldwide
    "214320.KS",  # Innocean Worldwide
    # ── KOSPI — Automotive / Transport / Logistics ──
    "086280.KS",  # Hyundai Glovis
    "000120.KS",  # CJ Logistics
    "028670.KS",  # PanOcean
    "073240.KS",  # Kumho Tire
    "020560.KS",  # Asiana Airlines
    "272450.KS",  # Jin Air
    "089590.KS",  # Jeju Air
    "204320.KS",  # Mando
    "018880.KS",  # Hanon Systems
    "307950.KS",  # Hyundai Autoever
    "005850.KS",  # SL Corp
    # ── KOSPI — Semiconductor / Tech ──
    "042700.KS",  # Hanmi Semiconductor
    "000990.KS",  # DB HiTek
    "012510.KS",  # Douzone Bizon
    "137310.KS",  # SD Biosensor
    "454910.KS",  # Doosan Robotics
    # ── KOSPI — Consumer / Retail / Food ──
    "383220.KS",  # F&F
    "081660.KS",  # Misto Holdings
    "282330.KS",  # BGF Retail
    "035250.KS",  # Kangwon Land
    "005180.KS",  # Binggrae
    "004990.KS",  # LOTTE Corp
    "023530.KS",  # LOTTE Shopping
    "005300.KS",  # LOTTE Chilsung Beverage
    "280360.KS",  # LOTTE Confectionery
    "007310.KS",  # Ottogi
    "004370.KS",  # Nongshim
    "003230.KS",  # Samyang Foods
    "000080.KS",  # HiteJinro
    "192400.KS",  # Cuckoo Holdings
    "284740.KS",  # Cuckoo Homesys
    "001680.KS",  # Daesang
    "031430.KS",  # Shinsegae International
    "339770.KS",  # Kyochon F&B
    "111770.KS",  # Youngone
    "093050.KS",  # LF Corp
    "005440.KS",  # Hyundai Green Food
    "039130.KS",  # Hana Tour Service
    "009240.KS",  # Hanssem
    "161890.KS",  # Kolmar Korea
    "024720.KS",  # Kolmar Korea Holdings
    "192820.KS",  # Cosmax
    "105630.KS",  # Hansae
    # ── KOSPI — Industrial / Energy / Materials ──
    "006260.KS",  # LS Corp
    "010120.KS",  # LS Electric
    "229640.KS",  # LS Eco Energy
    "036460.KS",  # Korea Gas Corp (KOGAS)
    "011170.KS",  # LOTTE Chemical
    "014680.KS",  # Hansol Chemical
    "002380.KS",  # KCC Corp
    "344820.KS",  # KCC Glass
    "112610.KS",  # CS Wind
    "336370.KS",  # Solus Advanced Materials
    "000150.KS",  # Doosan Corp
    "010060.KS",  # OCI Holdings
    "004800.KS",  # Hyosung
    "298050.KS",  # Hyosung Advanced Materials
    "298000.KS",  # Hyosung Chemical
    "298040.KS",  # Hyosung Heavy Industries
    "298020.KS",  # Hyosung TNC
    "005810.KS",  # Poongsan
    "004430.KS",  # Songwon Industrial
    "003240.KS",  # Taekwang Industrial
    "248070.KS",  # Solum
    "001230.KS",  # Dongkuk Steel Mill
    "002960.KS",  # Hankook Shell Oil
    "009450.KS",  # Kyungdong Navien
    "120110.KS",  # Kolon Industries
    "002020.KS",  # Kolon Corp
    "036530.KS",  # SNT Holdings
    "064960.KS",  # SNT Motiv
    "213500.KS",  # Hansol Paper
    # ── KOSPI — Telecom / Media ──
    "032640.KS",  # LG Uplus
    "037560.KS",  # LG HelloVision
    # ── KOSPI — Financial ──
    "138930.KS",  # BNK Financial
    "175330.KS",  # JB Financial
    "139130.KS",  # DGB Financial
    "008930.KS",  # Hanmi Science
    "039490.KS",  # Kiwoom Securities
    "003540.KS",  # Daishin Securities
    "003690.KS",  # Korean Reinsurance
    "000370.KS",  # Hanwha General Insurance
    "088350.KS",  # Hanwha Life Insurance
    # ── KOSPI — Pharma / Bio ──
    "069620.KS",  # Daewoong Pharmaceutical
    "003850.KS",  # Boryung
    "185750.KS",  # Chongkundang
    "007570.KS",  # Ilyang Pharmaceutical
    "001060.KS",  # JW Pharmaceutical
    "271980.KS",  # Jeil Pharmaceutical
    "009290.KS",  # Kwangdong Pharmaceutical
    "004310.KS",  # Hyundai Pharmaceutical
    "145720.KS",  # Dentium
    # ── KOSPI — Construction ──
    "006360.KS",  # GS E&C
    "375500.KS",  # DL E&C
    "000210.KS",  # DL Inc
    "009410.KS",  # Taeyang E&C
    # ── KOSPI — SK Group affiliates ──
    "001740.KS",  # SK Networks
    "285130.KS",  # SK Chemicals
    "361610.KS",  # SK IE Technology
    "018670.KS",  # SK Gas
    "006120.KS",  # SK Discovery
    "210980.KS",  # SK D&D
    "011790.KS",  # SKC
    # ── KOSPI — LX / Conglomerate ──
    "108670.KS",  # LX Hausys
    "383800.KS",  # LX Holdings
    "001120.KS",  # LX International
    # ── KOSPI — Other large / mid-caps ──
    "001040.KS",  # CJ Corp
    "036580.KS",  # FARMSCO
    "267270.KS",  # HD Hyundai Construction Equipment
    "227840.KS",  # Hyundai Corporation Holdings
    "011760.KS",  # Hyundai Corp
    "000670.KS",  # Youngpoong
    "012750.KS",  # S-1 Corp
    "004000.KS",  # LOTTE Fine Chemical
    "001390.KS",  # Korea Ginseng Corp (KGC)
    "088980.KS",  # Macquarie Korea Infrastructure Fund
    "006040.KS",  # Dongwon Industries
    "001800.KS",  # Orion Holdings
    "000320.KS",  # Noroo Holdings
    "123690.KS",  # Hankook Cosmetics
    "192650.KS",  # Dreamtech
    "005740.KS",  # CrownHaiTai Holdings
    "001250.KS",  # GS Global
    "007280.KS",  # Korea Steel Shapes
    # ── KOSDAQ — Top leaders ──
    "247540.KQ",  # Ecopro BM
    "086520.KQ",  # Ecopro
    "263750.KQ",  # Pearl Abyss
    "293490.KQ",  # Kakao Games
    "068760.KQ",  # Celltrion Healthcare
    "196170.KQ",  # Alteogen
    "145020.KQ",  # Hugel
    "041510.KQ",  # SM Entertainment
    "357780.KQ",  # Soulbrain
    "253450.KQ",  # Studio Dragon
    "035760.KQ",  # CJ ENM
    "095340.KQ",  # ISC
    "058470.KQ",  # LEENO Industrial
    "039030.KQ",  # EO Technics
    "328130.KQ",  # Lunit
    "067310.KQ",  # Hana Micron
    "141080.KQ",  # LCB
    # ── KOSDAQ — Biotech / Pharma ──
    "028300.KQ",  # HLB
    "298380.KQ",  # ABL Bio
    "950160.KQ",  # Kolon TissueGene
    "214370.KQ",  # Caregen
    "087010.KQ",  # Peptron
    "310210.KQ",  # Voronoi
    "140410.KQ",  # Mezzion Pharma
    "347850.KQ",  # D&D Pharmatech
    "214450.KQ",  # PharmaResearch
    "237690.KQ",  # ST Pharm
    "039200.KQ",  # Oscotec
    "085660.KQ",  # Chabiotech
    "048410.KQ",  # Hyundai Bioscience
    "082270.KQ",  # GemVax & KAEL
    "226950.KQ",  # OliX Pharmaceuticals
    "290650.KQ",  # L&C Bio
    "397030.KQ",  # AprilBio
    "195940.KQ",  # HK inno.N
    "086900.KQ",  # Medy-Tox
    "086450.KQ",  # DongKook Pharmaceutical
    "096530.KQ",  # Seegene
    "115180.KQ",  # Qurient
    "174900.KQ",  # AbClon
    "358570.KQ",  # GI Innovation
    "389470.KQ",  # Inventage Lab
    "376900.KQ",  # ROKIT Healthcare
    "475830.KQ",  # Orum Therapeutics
    "476060.KQ",  # Onconic Therapeutics
    "000250.KQ",  # Sam Chun Dang Pharm
    "234080.KQ",  # JW Lifescience
    "491000.KQ",  # Livsmed
    # ── KOSDAQ — Semiconductor / Electronics ──
    "403870.KQ",  # HPSP
    "240810.KQ",  # Wonik IPS
    "036930.KQ",  # Jusung Engineering
    "098460.KQ",  # Koh Young Technology
    "222800.KQ",  # SIMMTECH
    "036540.KQ",  # SFA Semicon
    "065350.KQ",  # Shinsung Delta Tech
    "084370.KQ",  # Eugene Technology
    "257720.KQ",  # Silicon2
    "101490.KQ",  # S&S Tech
    "043260.KQ",  # Sungho Electronics
    "080220.KQ",  # Jeju Semiconductor
    "218410.KQ",  # RFHIC
    "204270.KQ",  # JNTC
    "078600.KQ",  # Daejoo Electronic Materials
    "161580.KQ",  # Philoptics
    "183300.KQ",  # KoMiCo
    "166090.KQ",  # Hana Materials
    "171090.KQ",  # Sunic System
    "213420.KQ",  # Duk San Neolux
    "031980.KQ",  # PSK Holdings
    "319660.KQ",  # PSK Inc
    "131970.KQ",  # Doosan Tesna
    "348370.KQ",  # Enchem
    "440110.KQ",  # FADU
    "490470.KQ",  # SemiFive
    "437730.KQ",  # Samhyun
    "056190.KQ",  # SFA Engineering
    "089030.KQ",  # Techwing
    "417200.KQ",  # LS Materials
    "033100.KQ",  # Cheryong Electric
    "295310.KQ",  # HVM
    # ── KOSDAQ — Robotics ──
    "277810.KQ",  # Rainbow Robotics
    "108490.KQ",  # ROBOTIS
    "090710.KQ",  # Hyulim Robot
    "056080.KQ",  # Yujin Robot
    "348340.KQ",  # Neuromeka
    "466100.KQ",  # CLOBOT
    "388720.KQ",  # Yuil Robotics
    # ── KOSDAQ — Entertainment ──
    "035900.KQ",  # JYP Entertainment
    "122870.KQ",  # YG Entertainment
    "376300.KQ",  # DEAR U
    "112040.KQ",  # Wemade
    # ── KOSDAQ — Industrial / Materials ──
    "005290.KQ",  # Dongjin Semichem
    "083650.KQ",  # BHI
    "064760.KQ",  # Tokai Carbon Korea
    "030530.KQ",  # Wonik Holdings
    "036830.KQ",  # Soulbrain Holdings
    "038500.KQ",  # Sampyo Cement
    "003380.KQ",  # Harim Holdings
    "060370.KQ",  # LS Marine Solution
    "033500.KQ",  # Dongsung FineTec
    "006730.KQ",  # Seobu T&D
    "014620.KQ",  # Sung Kwang Bend
    "281740.KQ",  # Lake Materials
    "388210.KQ",  # CMTX
    # ── KOSDAQ — Other Tech / Services ──
    "214150.KQ",  # CLASSYS
    "140860.KQ",  # Park Systems
    "319400.KQ",  # Hyundai Movex
    "032820.KQ",  # Woori Technology
    "058610.KQ",  # SPG
    "178320.KQ",  # Seojin System
    "323280.KQ",  # Taesung
    "099320.KQ",  # Satrec Initiative
    "160190.KQ",  # Higen Motor
    "189300.KQ",  # Intellian Technologies
    "052400.KQ",  # Kona I
    "082920.KQ",  # Vitzrocell
    "241710.KQ",  # Cosmecca Korea
    "131290.KQ",  # TSE
    "095610.KQ",  # TES
    "137400.KQ",  # People & Technology
    "124500.KQ",  # ITCEN Global
    "100790.KQ",  # Mirae Asset Venture Investment
    "032190.KQ",  # Daou Data
    "445680.KQ",  # Curiox Biosystems
    "456160.KQ",  # G2GBIO
]

# De-duplicate KR candidates while preserving order
_seen_kr = set()
_unique_kr = []
for _t in CANDIDATES_KR:
    if _t not in _seen_kr:
        _seen_kr.add(_t)
        _unique_kr.append(_t)
CANDIDATES_KR = _unique_kr

# ── Korean company names (English) for report display ────────────────────────
KR_COMPANY_NAMES = {
    "005930.KS": "Samsung Electronics", "000660.KS": "SK Hynix",
    "373220.KS": "LG Energy Solution", "207940.KS": "Samsung Biologics",
    "006400.KS": "Samsung SDI", "051910.KS": "LG Chem",
    "005380.KS": "Hyundai Motor", "000270.KS": "Kia",
    "035420.KS": "Naver", "035720.KS": "Kakao",
    "068270.KS": "Celltrion", "105560.KS": "KB Financial",
    "055550.KS": "Shinhan Financial", "005490.KS": "POSCO Holdings",
    "012330.KS": "Hyundai Mobis", "028260.KS": "Samsung C&T",
    "003670.KS": "POSCO Future M", "066570.KS": "LG Electronics",
    "259960.KS": "Krafton", "034730.KS": "SK Inc",
    "003550.KS": "LG Corp", "032830.KS": "Samsung Life",
    "096770.KS": "SK Innovation", "086790.KS": "Hana Financial",
    "316140.KS": "Woori Financial", "009150.KS": "Samsung Electro-Mechanics",
    "017670.KS": "SK Telecom", "030200.KS": "KT",
    "000810.KS": "Samsung Fire & Marine", "018260.KS": "Samsung SDS",
    "033780.KS": "KT&G", "352820.KS": "HYBE",
    "003490.KS": "Korean Air", "011200.KS": "HMM",
    "138040.KS": "Meritz Financial", "010130.KS": "Korea Zinc",
    "090430.KS": "Amorepacific", "267250.KS": "HD Hyundai",
    "009540.KS": "HD Korea Shipbuilding", "011070.KS": "LG Innotek",
    "024110.KS": "Industrial Bank of Korea", "000720.KS": "Hyundai E&C",
    "015760.KS": "Korea Electric Power", "047050.KS": "POSCO International",
    "004020.KS": "Hyundai Steel", "036570.KS": "NCsoft",
    "302440.KS": "SK Bioscience", "010140.KS": "Samsung Heavy Industries",
    "326030.KS": "SK Biopharmaceuticals", "180640.KS": "Hanjin Kal",
    "161390.KS": "Hankook Tire", "097950.KS": "CJ CheilJedang",
    "402340.KS": "SK Square", "005830.KS": "DB Insurance",
    "034220.KS": "LG Display", "006800.KS": "Mirae Asset Securities",
    "128940.KS": "Hanmi Pharm", "000100.KS": "Yuhan Corp",
    "051900.KS": "LG H&H", "016360.KS": "Samsung Securities",
    "271560.KS": "Orion", "009830.KS": "Hanwha Solutions",
    "272210.KS": "Hanwha Systems", "010950.KS": "S-Oil",
    "034020.KS": "Doosan Enerbility", "042660.KS": "Hanwha Ocean",
    "241560.KS": "Doosan Bobcat", "011780.KS": "Kumho Petrochemical",
    "002790.KS": "Amorepacific Group", "021240.KS": "Coway",
    "000880.KS": "Hanwha Corp", "004170.KS": "Shinsegae",
    "139480.KS": "E-Mart", "007070.KS": "GS Retail",
    "078930.KS": "GS", "069960.KS": "Hyundai Department Store",
    "012450.KS": "Hanwha Aerospace", "329180.KS": "HD Hyundai Heavy Industries",
    "267260.KS": "HD Hyundai Electric", "443060.KS": "HD Hyundai Marine Solution",
    "064350.KS": "Hyundai Rotem", "047810.KS": "Korea Aerospace Industries",
    "079550.KS": "LIG Nex1", "323410.KS": "KakaoBank",
    "377300.KS": "KakaoPay", "462870.KS": "SHIFT UP",
    "251270.KS": "Netmarble", "181710.KS": "NHN",
    "192080.KS": "DoubleUGames", "034120.KS": "SBS Media Holdings",
    "030000.KS": "Cheil Worldwide", "214320.KS": "Innocean Worldwide",
    "086280.KS": "Hyundai Glovis", "000120.KS": "CJ Logistics",
    "028670.KS": "PanOcean", "073240.KS": "Kumho Tire",
    "020560.KS": "Asiana Airlines", "272450.KS": "Jin Air",
    "089590.KS": "Jeju Air", "204320.KS": "Mando",
    "018880.KS": "Hanon Systems", "307950.KS": "Hyundai Autoever",
    "005850.KS": "SL Corp", "042700.KS": "Hanmi Semiconductor",
    "000990.KS": "DB HiTek", "012510.KS": "Douzone Bizon",
    "137310.KS": "SD Biosensor", "454910.KS": "Doosan Robotics",
    "383220.KS": "F&F", "081660.KS": "Misto Holdings",
    "282330.KS": "BGF Retail", "035250.KS": "Kangwon Land",
    "005180.KS": "Binggrae", "004990.KS": "LOTTE Corp",
    "023530.KS": "LOTTE Shopping", "005300.KS": "LOTTE Chilsung Beverage",
    "280360.KS": "LOTTE Confectionery", "007310.KS": "Ottogi",
    "004370.KS": "Nongshim", "003230.KS": "Samyang Foods",
    "000080.KS": "HiteJinro", "192400.KS": "Cuckoo Holdings",
    "284740.KS": "Cuckoo Homesys", "001680.KS": "Daesang",
    "031430.KS": "Shinsegae International", "339770.KS": "Kyochon F&B",
    "111770.KS": "Youngone", "093050.KS": "LF Corp",
    "005440.KS": "Hyundai Green Food", "039130.KS": "Hana Tour Service",
    "009240.KS": "Hanssem", "161890.KS": "Kolmar Korea",
    "024720.KS": "Kolmar Korea Holdings", "192820.KS": "Cosmax",
    "105630.KS": "Hansae", "006260.KS": "LS Corp",
    "010120.KS": "LS Electric", "229640.KS": "LS Eco Energy",
    "036460.KS": "Korea Gas Corp", "011170.KS": "LOTTE Chemical",
    "014680.KS": "Hansol Chemical", "002380.KS": "KCC Corp",
    "344820.KS": "KCC Glass", "112610.KS": "CS Wind",
    "336370.KS": "Solus Advanced Materials", "000150.KS": "Doosan Corp",
    "010060.KS": "OCI Holdings", "004800.KS": "Hyosung",
    "298050.KS": "Hyosung Advanced Materials", "298000.KS": "Hyosung Chemical",
    "298040.KS": "Hyosung Heavy Industries", "298020.KS": "Hyosung TNC",
    "005810.KS": "Poongsan", "004430.KS": "Songwon Industrial",
    "003240.KS": "Taekwang Industrial", "248070.KS": "Solum",
    "001230.KS": "Dongkuk Steel Mill", "002960.KS": "Hankook Shell Oil",
    "009450.KS": "Kyungdong Navien", "120110.KS": "Kolon Industries",
    "002020.KS": "Kolon Corp", "036530.KS": "SNT Holdings",
    "064960.KS": "SNT Motiv", "213500.KS": "Hansol Paper",
    "032640.KS": "LG Uplus", "037560.KS": "LG HelloVision",
    "138930.KS": "BNK Financial", "175330.KS": "JB Financial",
    "139130.KS": "DGB Financial", "008930.KS": "Hanmi Science",
    "039490.KS": "Kiwoom Securities", "003540.KS": "Daishin Securities",
    "003690.KS": "Korean Reinsurance", "000370.KS": "Hanwha General Insurance",
    "088350.KS": "Hanwha Life Insurance", "069620.KS": "Daewoong Pharmaceutical",
    "003850.KS": "Boryung", "185750.KS": "Chongkundang",
    "007570.KS": "Ilyang Pharmaceutical", "001060.KS": "JW Pharmaceutical",
    "271980.KS": "Jeil Pharmaceutical", "009290.KS": "Kwangdong Pharmaceutical",
    "004310.KS": "Hyundai Pharmaceutical", "145720.KS": "Dentium",
    "006360.KS": "GS E&C", "375500.KS": "DL E&C",
    "000210.KS": "DL Inc", "009410.KS": "Taeyang E&C",
    "001740.KS": "SK Networks", "285130.KS": "SK Chemicals",
    "361610.KS": "SK IE Technology", "018670.KS": "SK Gas",
    "006120.KS": "SK Discovery", "210980.KS": "SK D&D",
    "011790.KS": "SKC", "108670.KS": "LX Hausys",
    "383800.KS": "LX Holdings", "001120.KS": "LX International",
    "001040.KS": "CJ Corp", "036580.KS": "FARMSCO",
    "267270.KS": "HD Hyundai Construction Equipment",
    "227840.KS": "Hyundai Corporation Holdings",
    "011760.KS": "Hyundai Corp", "000670.KS": "Youngpoong",
    "012750.KS": "S-1 Corp", "004000.KS": "LOTTE Fine Chemical",
    "001390.KS": "Korea Ginseng Corp", "088980.KS": "Macquarie Korea Infrastructure Fund",
    "006040.KS": "Dongwon Industries", "001800.KS": "Orion Holdings",
    "000320.KS": "Noroo Holdings", "123690.KS": "Hankook Cosmetics",
    "192650.KS": "Dreamtech", "005740.KS": "CrownHaiTai Holdings",
    "001250.KS": "GS Global", "007280.KS": "Korea Steel Shapes",
    # ── KOSDAQ ──
    "247540.KQ": "Ecopro BM", "086520.KQ": "Ecopro",
    "263750.KQ": "Pearl Abyss", "293490.KQ": "Kakao Games",
    "068760.KQ": "Celltrion Healthcare", "196170.KQ": "Alteogen",
    "145020.KQ": "Hugel", "041510.KQ": "SM Entertainment",
    "357780.KQ": "Soulbrain", "253450.KQ": "Studio Dragon",
    "035760.KQ": "CJ ENM", "095340.KQ": "ISC",
    "058470.KQ": "LEENO Industrial", "039030.KQ": "EO Technics",
    "328130.KQ": "Lunit", "067310.KQ": "Hana Micron",
    "141080.KQ": "LCB", "028300.KQ": "HLB",
    "298380.KQ": "ABL Bio", "950160.KQ": "Kolon TissueGene",
    "214370.KQ": "Caregen", "087010.KQ": "Peptron",
    "310210.KQ": "Voronoi", "140410.KQ": "Mezzion Pharma",
    "347850.KQ": "D&D Pharmatech", "214450.KQ": "PharmaResearch",
    "237690.KQ": "ST Pharm", "039200.KQ": "Oscotec",
    "085660.KQ": "Chabiotech", "048410.KQ": "Hyundai Bioscience",
    "082270.KQ": "GemVax & KAEL", "226950.KQ": "OliX Pharmaceuticals",
    "290650.KQ": "L&C Bio", "397030.KQ": "AprilBio",
    "195940.KQ": "HK inno.N", "086900.KQ": "Medy-Tox",
    "086450.KQ": "DongKook Pharmaceutical", "096530.KQ": "Seegene",
    "115180.KQ": "Qurient", "174900.KQ": "AbClon",
    "358570.KQ": "GI Innovation", "389470.KQ": "Inventage Lab",
    "376900.KQ": "ROKIT Healthcare", "475830.KQ": "Orum Therapeutics",
    "476060.KQ": "Onconic Therapeutics", "000250.KQ": "Sam Chun Dang Pharm",
    "234080.KQ": "JW Lifescience", "491000.KQ": "Livsmed",
    "403870.KQ": "HPSP", "240810.KQ": "Wonik IPS",
    "036930.KQ": "Jusung Engineering", "098460.KQ": "Koh Young Technology",
    "222800.KQ": "SIMMTECH", "036540.KQ": "SFA Semicon",
    "065350.KQ": "Shinsung Delta Tech", "084370.KQ": "Eugene Technology",
    "257720.KQ": "Silicon2", "101490.KQ": "S&S Tech",
    "043260.KQ": "Sungho Electronics", "080220.KQ": "Jeju Semiconductor",
    "218410.KQ": "RFHIC", "204270.KQ": "JNTC",
    "078600.KQ": "Daejoo Electronic Materials", "161580.KQ": "Philoptics",
    "183300.KQ": "KoMiCo", "166090.KQ": "Hana Materials",
    "171090.KQ": "Sunic System", "213420.KQ": "Duk San Neolux",
    "031980.KQ": "PSK Holdings", "319660.KQ": "PSK Inc",
    "131970.KQ": "Doosan Tesna", "348370.KQ": "Enchem",
    "440110.KQ": "FADU", "490470.KQ": "SemiFive",
    "437730.KQ": "Samhyun", "056190.KQ": "SFA Engineering",
    "089030.KQ": "Techwing", "417200.KQ": "LS Materials",
    "033100.KQ": "Cheryong Electric", "295310.KQ": "HVM",
    "277810.KQ": "Rainbow Robotics", "108490.KQ": "ROBOTIS",
    "090710.KQ": "Hyulim Robot", "056080.KQ": "Yujin Robot",
    "348340.KQ": "Neuromeka", "466100.KQ": "CLOBOT",
    "388720.KQ": "Yuil Robotics", "035900.KQ": "JYP Entertainment",
    "122870.KQ": "YG Entertainment", "376300.KQ": "DEAR U",
    "112040.KQ": "Wemade", "005290.KQ": "Dongjin Semichem",
    "083650.KQ": "BHI", "064760.KQ": "Tokai Carbon Korea",
    "030530.KQ": "Wonik Holdings", "036830.KQ": "Soulbrain Holdings",
    "038500.KQ": "Sampyo Cement", "003380.KQ": "Harim Holdings",
    "060370.KQ": "LS Marine Solution", "033500.KQ": "Dongsung FineTec",
    "006730.KQ": "Seobu T&D", "014620.KQ": "Sung Kwang Bend",
    "281740.KQ": "Lake Materials", "388210.KQ": "CMTX",
    "214150.KQ": "CLASSYS", "140860.KQ": "Park Systems",
    "319400.KQ": "Hyundai Movex", "032820.KQ": "Woori Technology",
    "058610.KQ": "SPG", "178320.KQ": "Seojin System",
    "323280.KQ": "Taesung", "099320.KQ": "Satrec Initiative",
    "160190.KQ": "Higen Motor", "189300.KQ": "Intellian Technologies",
    "052400.KQ": "Kona I", "082920.KQ": "Vitzrocell",
    "241710.KQ": "Cosmecca Korea", "131290.KQ": "TSE",
    "095610.KQ": "TES", "137400.KQ": "People & Technology",
    "124500.KQ": "ITCEN Global", "100790.KQ": "Mirae Asset Venture Investment",
    "032190.KQ": "Daou Data", "445680.KQ": "Curiox Biosystems",
    "456160.KQ": "G2GBIO",
}


# ── Taiwan (TWSE) ──
# Imported from lib.tw_universe so the seed list lives in one place. Re-exported
# under TW_COMPANY_NAMES + CANDIDATES_TW for symmetry with the US/KR pattern
# that the rest of this module + signals_index.py expect.
from lib.tw_universe import TW_CANDIDATES as CANDIDATES_TW  # noqa: E402
from lib.tw_universe import TW_COMPANY_NAMES  # noqa: E402


# ── Market selector helper ──────────────────────────────────────────────────
INVALID_KR = {"000060.KS", "007630.KS", "034300.KS"}

def _get_candidates_for_market(market="US"):
    """Return the candidate ticker list for the given market."""
    m = market.upper()
    if m == "KR":
        return [t for t in CANDIDATES_KR if t not in INVALID_KR]
    if m == "TW":
        return CANDIDATES_TW
    return CANDIDATES



# ── SIGNAL SERIES RECONSTRUCTION ────────────────────────────────────────────

def _is_in_position_at(trades_df, target_date):
    """Check if the backtest was in a position on/before target_date."""
    if trades_df.empty:
        return False
    before = trades_df[trades_df["date"] <= target_date]
    if before.empty:
        return False
    last_action = before.iloc[-1]["action"]
    if last_action == "BUY":
        return True
    if "final" in last_action:
        # SELL(final) is auto-close at end — was still in position
        return True
    return False  # SELL


def compute_signal_series(result, lookback_days=10):
    """
    Compute the signal state for the last `lookback_days` trading days.
    Returns list of (date, signal_str) tuples.
    """
    best = result["best"]
    best_sig = result["sigs"][best["label"]]
    trades_df = best["trades"]
    df = result["df"]

    n = len(df)
    # We need one extra day before the lookback to detect transitions at the boundary
    start_idx = max(0, n - lookback_days - 1)

    signals = []
    for i in range(start_idx, n):
        bar_date = df.index[i]
        buy_flag = bool(best_sig["buy"].iloc[i]) if i < len(best_sig) else False
        sell_flag = bool(best_sig["sell"].iloc[i]) if i < len(best_sig) else False
        in_position = _is_in_position_at(trades_df, bar_date)

        if buy_flag and not in_position:
            sig = "BUY"
        elif sell_flag and in_position:
            sig = "SELL"
        elif in_position:
            sig = "BUY"
        else:
            sig = "SELL"

        signals.append((bar_date, sig))

    return signals


def detect_transitions(signal_series):
    """
    Find all signal transitions.
    Returns list of (date, from_signal, to_signal).
    """
    transitions = []
    for i in range(1, len(signal_series)):
        prev_sig = signal_series[i - 1][1]
        curr_sig = signal_series[i][1]
        if prev_sig != curr_sig:
            transitions.append((
                signal_series[i][0],
                prev_sig,
                curr_sig,
            ))
    return transitions


# ── CHART GENERATION ────────────────────────────────────────────────────────

def fig_to_base64(fig):
    """Convert a matplotlib figure to a base64-encoded PNG string."""
    buf = BytesIO()
    fig.savefig(buf, format="png", dpi=120, bbox_inches="tight",
                facecolor="#1a1a2e", edgecolor="none")
    buf.seek(0)
    encoded = base64.b64encode(buf.read()).decode("utf-8")
    plt.close(fig)
    return encoded


def generate_inflection_chart(result, transitions):
    """
    Generate a 4-panel condensed chart for a stock with signal transitions.
    Panels: Price+SMA20/SMA120+BB, RSI, MACD, Volume.
    """
    df = result["df"]
    Cl = df["Close"].squeeze()
    Hi = df["High"].squeeze()
    Lo = df["Low"].squeeze()
    Vo = df["Volume"].squeeze().astype(float)

    # Last 120 trading days for readability
    tail = min(120, len(df))
    df_tail = df.iloc[-tail:]
    Cl_t = Cl.iloc[-tail:]
    Vo_t = Vo.iloc[-tail:]

    # Compute indicators
    # v3 trend display (TY 2026-12-08): SMA20 / SMA120, same lines as the
    # trend badge (lib/trend_state.py). The old EMA20/50/200 lines are gone.
    s20 = Cl.rolling(20).mean().iloc[-tail:]
    s120 = Cl.rolling(120).mean().iloc[-tail:]
    bb_lo, bb_mid, bb_hi = bollinger(Cl)
    bb_lo = bb_lo.iloc[-tail:]
    bb_mid = bb_mid.iloc[-tail:]
    bb_hi = bb_hi.iloc[-tail:]
    r14 = rsi(Cl).iloc[-tail:]
    mac, mac_sig, mac_hist = macd_lines(Cl)
    mac = mac.iloc[-tail:]
    mac_sig = mac_sig.iloc[-tail:]
    mac_hist = mac_hist.iloc[-tail:]
    va20 = sma(Vo, 20).iloc[-tail:]

    # Get buy/sell markers from best strategy
    best_sig = result["sigs"][result["best"]["label"]]
    buys = best_sig["buy"].iloc[-tail:]
    sells = best_sig["sell"].iloc[-tail:]
    buy_dates = Cl_t.index[buys.reindex(Cl_t.index, fill_value=False).astype(bool)]
    sell_dates = Cl_t.index[sells.reindex(Cl_t.index, fill_value=False).astype(bool)]

    # Transition dates (convert strings to Timestamps for matching date_to_x keys)
    trans_dates = [pd.Timestamp(t[0]) for t in transitions]

    # Dark theme
    fig, axes = plt.subplots(4, 1, figsize=(14, 10), gridspec_kw={
        "height_ratios": [3, 1, 1, 1]}, sharex=True)
    fig.patch.set_facecolor("#1a1a2e")
    for ax in axes:
        ax.set_facecolor("#16213e")
        ax.tick_params(colors="#aaa", labelsize=8)
        ax.spines["top"].set_visible(False)
        ax.spines["right"].set_visible(False)
        for spine in ax.spines.values():
            spine.set_color("#333")

    dates = Cl_t.index
    ticker = result["ticker"]

    # Use sequential integer index to eliminate weekend/holiday gaps
    x = np.arange(len(dates))
    date_to_x = {d: i for i, d in enumerate(dates)}

    # Panel 1: Price + SMA20/SMA120 + Bollinger
    ax = axes[0]
    ax.plot(x, Cl_t.values, color="#e0e0e0", linewidth=1.2, label="Close")
    ax.plot(x, s20.values, color="#00bcd4", linewidth=0.9, alpha=0.9, label="SMA20")
    ax.plot(x, s120.values, color="#e91e63", linewidth=1.1, alpha=0.9, label="SMA120")
    ax.fill_between(x, bb_lo.values, bb_hi.values, color="#7c4dff", alpha=0.1)
    ax.plot(x, bb_lo.values, color="#7c4dff", linewidth=0.5, alpha=0.4)
    ax.plot(x, bb_hi.values, color="#7c4dff", linewidth=0.5, alpha=0.4)

    # Buy/sell markers
    for d in buy_dates:
        if d in date_to_x:
            ax.scatter(date_to_x[d], Cl_t.loc[d], marker="^", color="#00e676", s=60, zorder=5)
    for d in sell_dates:
        if d in date_to_x:
            ax.scatter(date_to_x[d], Cl_t.loc[d], marker="v", color="#ff1744", s=60, zorder=5)

    # Transition vertical lines
    for td in trans_dates:
        if td in date_to_x:
            for a in axes:
                a.axvline(date_to_x[td], color="#ffeb3b", linewidth=1.5, alpha=0.7, linestyle="--")

    ax.set_title(f"{ticker} — Signal Inflection Detail", color="#e0e0e0",
                 fontsize=12, fontweight="bold", pad=10)
    ax.legend(loc="upper left", fontsize=7, facecolor="#16213e",
              edgecolor="#333", labelcolor="#ccc")
    ax.set_ylabel("Price", color="#aaa", fontsize=8)

    # Panel 2: RSI
    ax = axes[1]
    ax.plot(x, r14.values, color="#00bcd4", linewidth=1)
    ax.axhline(70, color="#ff1744", linewidth=0.6, alpha=0.5, linestyle="--")
    ax.axhline(30, color="#00e676", linewidth=0.6, alpha=0.5, linestyle="--")
    ax.fill_between(x, 30, 70, color="#333", alpha=0.2)
    ax.set_ylabel("RSI", color="#aaa", fontsize=8)
    ax.set_ylim(0, 100)

    # Panel 3: MACD
    ax = axes[2]
    ax.plot(x, mac.values, color="#00bcd4", linewidth=1, label="MACD")
    ax.plot(x, mac_sig.values, color="#ff9800", linewidth=0.8, label="Signal")
    colors_hist = ["#00e676" if v >= 0 else "#ff1744" for v in mac_hist.values]
    ax.bar(x, mac_hist.values, color=colors_hist, alpha=0.5, width=0.8)
    ax.axhline(0, color="#666", linewidth=0.5)
    ax.set_ylabel("MACD", color="#aaa", fontsize=8)

    # Panel 4: Volume
    ax = axes[3]
    ax.bar(x, Vo_t.values, color="#546e7a", alpha=0.6, width=0.8)
    ax.plot(x, va20.values, color="#ff9800", linewidth=0.8)
    ax.set_ylabel("Volume", color="#aaa", fontsize=8)

    # Date tick labels on bottom axis (business days only, no gaps)
    tick_interval = max(1, len(x) // 12)
    tick_positions = x[::tick_interval]
    tick_labels = [dates[i].strftime("%Y-%m-%d") for i in tick_positions]
    axes[3].set_xticks(tick_positions)
    axes[3].set_xticklabels(tick_labels, rotation=45, ha="right", fontsize=7, color="#aaa")

    plt.tight_layout()
    return fig


# ── HTML REPORT GENERATION ──────────────────────────────────────────────────

_SIGNAL_MAP = {
    "HOLD (in position)": "BUY (in position)",
    "HOLD (no position)": "SELL (no position)",
}

def _map_signal(sig):
    return _SIGNAL_MAP.get(sig, sig)


def _signal_color(sig):
    if "BUY" in sig:
        return "#00e676"
    if "SELL" in sig:
        return "#ff1744"
    return "#9e9e9e"


def _signal_badge(sig):
    color = _signal_color(sig)
    return (f'<span style="color:{color}; font-weight:bold; padding:2px 8px; '
            f'border:1px solid {color}; border-radius:4px; font-size:12px;">'
            f'{sig}</span>')


def _fmt(v, decimals=1):
    if v is None or (isinstance(v, float) and (np.isnan(v) or np.isinf(v))):
        return "—"
    return f"{v:.{decimals}f}"


def _fmt_price(v, market="US"):
    """Format a price with the appropriate currency symbol and decimals."""
    if v is None or (isinstance(v, float) and (np.isnan(v) or np.isinf(v))):
        return "—"
    if market.upper() == "KR":
        return f"\u20A9{v:,.0f}"
    return f"${v:.2f}"


# ── DB-BACKED CHART HELPER ──────────────────────────────────────────────────

def build_chart_result(ticker, transitions=None, df=None, trade_rows=None):
    """
    Build a minimal result dict compatible with generate_inflection_chart().

    Only fetches OHLCV data (~0.5s) — NO backtesting.
    Indicators are computed by generate_inflection_chart() itself.

    Args:
        ticker: Stock ticker symbol (e.g., 'NVDA', '005930.KS')
        transitions: List of (date, from_signal, to_signal) tuples from DB
                     Used for yellow dotted vertical lines on chart.
        df: Pre-downloaded OHLCV DataFrame (skip yfinance if provided)
        trade_rows: List of {trade_date, action, ...} dicts from trade_log DB.
                    When provided, creates DENSE buy/sell markers (5-20 per ticker)
                    matching Full Scan charts. Falls back to sparse transition-only
                    markers if not provided.

    Returns:
        result dict compatible with generate_inflection_chart(), or None on failure
    """
    try:
        if df is None:
            df = yf.download(ticker, period="8mo", progress=False)
        if df.empty or len(df) < 50:
            return None

        # Flatten MultiIndex columns if present (yfinance sometimes returns them)
        if isinstance(df.columns, pd.MultiIndex):
            df.columns = df.columns.get_level_values(0)

        Cl = df["Close"].squeeze()

        # Build buy/sell signal arrays
        buy_signals = pd.Series(False, index=df.index)
        sell_signals = pd.Series(False, index=df.index)

        if trade_rows:
            # Dense path: map ALL trade dates from trade_log (5-20 markers)
            # Skip SELL(final) — artificial backtest close, not a real signal
            for trade in trade_rows:
                action = trade["action"]
                if action.lower() == "sell(final)":
                    continue
                t_ts = pd.Timestamp(trade["trade_date"])
                if t_ts in df.index:
                    if action == "BUY":
                        buy_signals.loc[t_ts] = True
                    else:  # SELL, SELL(Stop), etc.
                        sell_signals.loc[t_ts] = True
                else:
                    # Find nearest trading day within 3 days
                    mask = abs(df.index - t_ts) <= pd.Timedelta(days=3)
                    if mask.any():
                        nearest = df.index[mask][0]
                        if action == "BUY":
                            buy_signals.loc[nearest] = True
                        else:
                            sell_signals.loc[nearest] = True
        elif transitions:
            # Sparse fallback: only transition dates (1-2 markers)
            for tdate, from_sig, to_sig in transitions:
                t_ts = pd.Timestamp(tdate)
                if t_ts in df.index:
                    if to_sig == "BUY":
                        buy_signals.loc[t_ts] = True
                    else:
                        sell_signals.loc[t_ts] = True
                else:
                    mask = abs(df.index - t_ts) <= pd.Timedelta(days=3)
                    if mask.any():
                        nearest = df.index[mask][0]
                        if to_sig == "BUY":
                            buy_signals.loc[nearest] = True
                        else:
                            sell_signals.loc[nearest] = True

        # Build minimal result dict
        strategy_label = "DB Signal"
        result = {
            "df": df,
            "ticker": ticker,
            "signal": "BUY",  # placeholder — actual signal comes from DB
            "close": float(Cl.iloc[-1]),
            "sigs": {
                strategy_label: {
                    "buy": buy_signals,
                    "sell": sell_signals,
                }
            },
            "best": {
                "label": strategy_label,
            },
        }
        return result

    except Exception:
        return None


