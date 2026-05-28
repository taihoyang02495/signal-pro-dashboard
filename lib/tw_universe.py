"""
tw_universe.py — Taiwan Stock Exchange (TWSE) ticker universe.
~108 large/mid-cap stocks for batch scanning, sorted by market cap dynamically.
Tickers use yfinance format: .TW (TWSE main board).

TPEx (.TWO, over-the-counter board) is intentionally excluded — top 100 by
market cap is essentially all .TW.

Sectors covered (in approximate order of TWSE weight):
  - Semiconductors / Tech (TSMC dominates ~30% of TAIEX)
  - Financial Holdings (Fubon, Cathay, CTBC, Mega, E.Sun, etc.)
  - Plastics / Petrochemical (Formosa group)
  - Telecom
  - Electronics / Hardware (PC OEMs, ODMs)
  - Marine transport / Airlines
  - Cement / Steel / Materials
  - Retail / Consumer
  - Pharma / Biotech

History:
  2026-05-01 — initial seed (v4 expansion). 119 tickers from memory.
  2026-05-01 — full yfinance audit (this revision):
    Removed 11 invalid tickers that yfinance returns 404/empty for:
      1102B.TW (preferred shares not separately listed)
      2823.TW, 2888.TW, 4174.TW, 4707.TW, 4945.TW, 5347.TW, 6488.TW,
      8044.TW, 8069.TW, 8086.TW (all 404 on yfinance — wrong codes from memory)
    Corrected 8 hard mis-mappings:
      3661.TW: was "Wiwynn (alt)" → actually ALCHIP TECHNOLOGIES (NT$336B)
      3653.TW: was "Foxlink" → actually JENTECH PRECISION INDUSTRIAL
      1101.TW: was "Taiwan Cement" → renamed TCC GROUP HOLDINGS in 2024
      1504.TW: was "Tatung" → actually TECO ELECTRIC & MACHINERY
      2027.TW: was "ChengLoong" → actually TA CHEN STAINLESS PIPE
      9907.TW: was "Tung Ho Steel" → actually TON YI INDUSTRIAL
      6541.TW: was "Sino Biopharmaceutical" → actually TANVEX BIOPHARMA
      4108.TW: was "PE Pharm" → actually PHYTOHEALTH CORP
      5269.TW: was "Aspeed Technology" → actually ASMedia Technology
      1538.TW: was "Falcon Industry" → actually JENN FENG INDUSTRIAL TOOLS
      9938.TW: was "Pou Chen (dupe)" → actually TAIWAN PAIHO
      8081.TW: was "Tech Front" → actually GLOBAL MIXED-MODE TECHNOLOGY
    Added 8 missing names:
      2059.TW (King Slide Works — NT$372B!), 2455.TW (Visual Photonics
      Epitaxy), 9941.TW (Taiwan Acceptance), 2329.TW (Orient Semiconductor),
      2201.TW (Yulon Motor), 1789.TW (ScinoPharm Taiwan), 1234.TW (Hey Song),
      1517.TW (Lee Chi Enterprises).
  Defense in depth: scripts/collect_signals.py now also has a yfinance
  fallback when name_cache.get(ticker) is empty, so future seed-list edits
  that forget to add the name still get a populated company_name field.
"""

# ── TWSE large-caps + mid-caps (~108) ──────────────────────────────
# Ordered by approximate market cap (mega-caps first for partial-build priority)
TW_CANDIDATES = [
    # ── Mega caps — semis & tech ──
    "2330.TW",  # TSMC
    "2317.TW",  # Hon Hai (Foxconn)
    "2454.TW",  # MediaTek
    "2382.TW",  # Quanta Computer
    "2308.TW",  # Delta Electronics
    "3711.TW",  # ASE Tech Holding
    "2303.TW",  # UMC
    "3034.TW",  # Novatek Microelectronics
    "2379.TW",  # Realtek Semiconductor
    "6669.TW",  # Wiwynn
    "3008.TW",  # Largan Precision
    "2474.TW",  # Catcher Technology
    "2376.TW",  # Gigabyte Technology
    "2356.TW",  # Inventec
    "2357.TW",  # ASUSTek Computer
    "2377.TW",  # MSI (Micro-Star International)
    "3231.TW",  # Wistron
    "2353.TW",  # Acer
    "2344.TW",  # Winbond Electronics
    "2451.TW",  # Transcend Information
    "3037.TW",  # Unimicron Technology
    "2360.TW",  # Chroma ATE
    "2409.TW",  # AU Optronics
    "2049.TW",  # Hiwin Technologies
    "2347.TW",  # Synnex Technology
    "5269.TW",  # ASMedia Technology
    "6415.TW",  # Silergy
    "6770.TW",  # Powerchip Semiconductor
    "3017.TW",  # Asia Vital Components
    "4938.TW",  # Pegatron
    "3406.TW",  # Genius Electronic Optical
    "2492.TW",  # Walsin Technology
    "3653.TW",  # Jentech Precision Industrial
    "2393.TW",  # Everlight Electronics
    "3661.TW",  # Alchip Technologies
    "3702.TW",  # WPG Holdings
    "2059.TW",  # King Slide Works
    "2455.TW",  # Visual Photonics Epitaxy
    "2329.TW",  # Orient Semiconductor Electronic
    "8081.TW",  # Global Mixed-Mode Technology
    "2421.TW",  # Sunonwealth Electric Machine
    "8046.TW",  # Nan Ya Printed Circuit

    # ── Financial Holdings ──
    "2881.TW",  # Fubon Financial
    "2882.TW",  # Cathay Financial
    "2891.TW",  # CTBC Financial
    "2886.TW",  # Mega Financial
    "2884.TW",  # E.SUN Financial
    "2885.TW",  # Yuanta Financial
    "2890.TW",  # SinoPac Financial
    "2892.TW",  # First Financial
    "5880.TW",  # Taiwan Cooperative Financial
    "2880.TW",  # Hua Nan Financial
    "2887.TW",  # Taishin Financial
    "2883.TW",  # China Development Financial
    "2889.TW",  # KGI Financial
    "5871.TW",  # Chailease Holding
    "2812.TW",  # Taichung Commercial Bank
    "9941.TW",  # Taiwan Acceptance (consumer finance)

    # ── Telecom ──
    "2412.TW",  # Chunghwa Telecom
    "3045.TW",  # Taiwan Mobile
    "4904.TW",  # Far EasTone

    # ── Plastics / Petrochemical ──
    "1301.TW",  # Formosa Plastics
    "1303.TW",  # Nan Ya Plastics
    "1326.TW",  # Formosa Chemicals & Fibre
    "6505.TW",  # Formosa Petrochemical
    "1402.TW",  # Far Eastern New Century
    "1605.TW",  # Walsin Lihwa
    "1722.TW",  # Taiwan Fertilizer
    "1314.TW",  # China Petrochemical Dev

    # ── Cement / Materials ──
    "1101.TW",  # TCC Group Holdings (formerly Taiwan Cement)
    "1102.TW",  # Asia Cement
    "1104.TW",  # Universal Cement

    # ── Steel / Metals / Industrial ──
    "2002.TW",  # China Steel
    "2027.TW",  # Ta Chen Stainless Pipe
    "9907.TW",  # Ton Yi Industrial

    # ── Retail / Consumer / Conglomerates ──
    "1216.TW",  # Uni-President Enterprises
    "2912.TW",  # President Chain Store (7-Eleven Taiwan)
    "2207.TW",  # Hotai Motor (Toyota Taiwan dealer)
    "9921.TW",  # Giant Manufacturing
    "9904.TW",  # Pou Chen (Nike/Adidas footwear OEM)
    "9914.TW",  # Merida Industry
    "2227.TW",  # Yulon Motor (parent)
    "2201.TW",  # Yulon Motor (separate listing)
    "2105.TW",  # Cheng Shin Rubber (Maxxis)
    "2204.TW",  # China Motor
    "1227.TW",  # Standard Foods
    "1234.TW",  # Hey Song

    # ── Marine Transport / Airlines ──
    "2603.TW",  # Evergreen Marine
    "2609.TW",  # Yang Ming Marine Transport
    "2615.TW",  # Wan Hai Lines
    "2610.TW",  # China Airlines
    "2618.TW",  # Eva Airways
    "2606.TW",  # U-Ming Marine

    # ── E-commerce / Internet ──
    "8454.TW",  # momo.com

    # ── Pharma / Biotech ──
    "4108.TW",  # Phytohealth Corp
    "6446.TW",  # PharmaEssentia
    "6541.TW",  # Tanvex Biopharma
    "1789.TW",  # ScinoPharm Taiwan

    # ── Industrial / Engineering / Construction / Misc ──
    "9933.TW",  # CTCI Corporation
    "2548.TW",  # Huaku Development
    "2542.TW",  # Highwealth Construction
    "1504.TW",  # TECO Electric & Machinery
    "1802.TW",  # Taiwan Glass
    "1419.TW",  # Shinkong Synthetic Fibers
    "1434.TW",  # Formosa Taffeta
    "1538.TW",  # Jenn Feng Industrial Tools
    "9938.TW",  # Taiwan Paiho
    "1517.TW",  # Lee Chi Enterprises
]

# Remove duplicates while preserving order (defensive — list is already unique)
_seen = set()
_unique = []
for _t in TW_CANDIDATES:
    if _t not in _seen:
        _seen.add(_t)
        _unique.append(_t)
TW_CANDIDATES = _unique


# ── Company names (English) ──────────────────────────────────────────
# Friendly aliases preferred where the yfinance shortName is verbose
# (e.g. "TSMC" instead of "TAIWAN SEMICONDUCTOR MANUFACTURING COMPANY LIMITED").
# All entries verified against yfinance shortName 2026-05-01.
TW_COMPANY_NAMES = {
    # ── Mega / Large caps — semis & tech ──
    "2330.TW": "TSMC",
    "2317.TW": "Hon Hai (Foxconn)",
    "2454.TW": "MediaTek",
    "2382.TW": "Quanta Computer",
    "2308.TW": "Delta Electronics",
    "3711.TW": "ASE Tech Holding",
    "2303.TW": "UMC",
    "3034.TW": "Novatek Microelectronics",
    "2379.TW": "Realtek Semiconductor",
    "6669.TW": "Wiwynn",
    "3008.TW": "Largan Precision",
    "2474.TW": "Catcher Technology",
    "2376.TW": "Gigabyte Technology",
    "2356.TW": "Inventec",
    "2357.TW": "ASUSTek Computer",
    "2377.TW": "MSI",
    "3231.TW": "Wistron",
    "2353.TW": "Acer",
    "2344.TW": "Winbond Electronics",
    "2451.TW": "Transcend Information",
    "3037.TW": "Unimicron Technology",
    "2360.TW": "Chroma ATE",
    "2409.TW": "AU Optronics",
    "2049.TW": "Hiwin Technologies",
    "2347.TW": "Synnex Technology",
    "5269.TW": "ASMedia Technology",
    "6415.TW": "Silergy",
    "6770.TW": "Powerchip Semiconductor",
    "3017.TW": "Asia Vital Components",
    "4938.TW": "Pegatron",
    "3406.TW": "Genius Electronic Optical",
    "2492.TW": "Walsin Technology",
    "3653.TW": "Jentech Precision Industrial",
    "2393.TW": "Everlight Electronics",
    "3661.TW": "Alchip Technologies",
    "3702.TW": "WPG Holdings",
    "2059.TW": "King Slide Works",
    "2455.TW": "Visual Photonics Epitaxy",
    "2329.TW": "Orient Semiconductor",
    "8081.TW": "Global Mixed-Mode Technology",
    "2421.TW": "Sunonwealth Electric Machine",
    "8046.TW": "Nan Ya Printed Circuit",

    # ── Financial Holdings ──
    "2881.TW": "Fubon Financial",
    "2882.TW": "Cathay Financial",
    "2891.TW": "CTBC Financial",
    "2886.TW": "Mega Financial",
    "2884.TW": "E.SUN Financial",
    "2885.TW": "Yuanta Financial",
    "2890.TW": "SinoPac Financial",
    "2892.TW": "First Financial",
    "5880.TW": "Taiwan Cooperative Financial",
    "2880.TW": "Hua Nan Financial",
    "2887.TW": "Taishin Financial",
    "2883.TW": "China Development Financial",
    "2889.TW": "KGI Financial",
    "5871.TW": "Chailease Holding",
    "2812.TW": "Taichung Commercial Bank",
    "9941.TW": "Taiwan Acceptance",

    # ── Telecom ──
    "2412.TW": "Chunghwa Telecom",
    "3045.TW": "Taiwan Mobile",
    "4904.TW": "Far EasTone",

    # ── Plastics / Petrochemical ──
    "1301.TW": "Formosa Plastics",
    "1303.TW": "Nan Ya Plastics",
    "1326.TW": "Formosa Chemicals & Fibre",
    "6505.TW": "Formosa Petrochemical",
    "1402.TW": "Far Eastern New Century",
    "1605.TW": "Walsin Lihwa",
    "1722.TW": "Taiwan Fertilizer",
    "1314.TW": "China Petrochemical Dev",

    # ── Cement / Materials ──
    "1101.TW": "TCC Group Holdings",
    "1102.TW": "Asia Cement",
    "1104.TW": "Universal Cement",

    # ── Steel / Metals / Industrial ──
    "2002.TW": "China Steel",
    "2027.TW": "Ta Chen Stainless Pipe",
    "9907.TW": "Ton Yi Industrial",

    # ── Retail / Consumer / Conglomerates ──
    "1216.TW": "Uni-President Enterprises",
    "2912.TW": "President Chain Store (7-Eleven)",
    "2207.TW": "Hotai Motor",
    "9921.TW": "Giant Manufacturing",
    "9904.TW": "Pou Chen",
    "9914.TW": "Merida Industry",
    "2227.TW": "Yulon Motor",
    "2201.TW": "Yulon Motor (alt)",
    "2105.TW": "Cheng Shin Rubber",
    "2204.TW": "China Motor",
    "1227.TW": "Standard Foods",
    "1234.TW": "Hey Song",

    # ── Marine Transport / Airlines ──
    "2603.TW": "Evergreen Marine",
    "2609.TW": "Yang Ming",
    "2615.TW": "Wan Hai Lines",
    "2610.TW": "China Airlines",
    "2618.TW": "Eva Airways",
    "2606.TW": "U-Ming Marine",

    # ── E-commerce / Internet ──
    "8454.TW": "momo.com",

    # ── Pharma / Biotech ──
    "4108.TW": "Phytohealth Corp",
    "6446.TW": "PharmaEssentia",
    "6541.TW": "Tanvex Biopharma",
    "1789.TW": "ScinoPharm Taiwan",

    # ── Industrial / Engineering / Construction / Misc ──
    "9933.TW": "CTCI Corporation",
    "2548.TW": "Huaku Development",
    "2542.TW": "Highwealth Construction",
    "1504.TW": "TECO Electric & Machinery",
    "1802.TW": "Taiwan Glass",
    "1419.TW": "Shinkong Synthetic Fibers",
    "1434.TW": "Formosa Taffeta",
    "1538.TW": "Jenn Feng Industrial Tools",
    "9938.TW": "Taiwan Paiho",
    "1517.TW": "Lee Chi Enterprises",
}
