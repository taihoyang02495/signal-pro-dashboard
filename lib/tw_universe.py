"""
tw_universe.py — Taiwan Stock Exchange (TWSE) ticker universe.
~120 large/mid-cap stocks for batch scanning, sorted by market cap dynamically.
Tickers use yfinance format: .TW (TWSE main board).

TPEx (.TWO, over-the-counter board) is intentionally excluded — top 100 by
market cap is essentially all .TW. Add .TWO names later if needed.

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
"""

# ── TWSE large-caps + mid-caps (~120) ──────────────────────────────
# Ordered by approximate market cap (mega-caps first for partial-build priority)
TW_CANDIDATES = [
    # ── Mega caps — semis & tech (dominate TAIEX weight) ──
    "2330.TW",  # Taiwan Semiconductor (TSMC)
    "2317.TW",  # Hon Hai Precision (Foxconn)
    "2454.TW",  # MediaTek
    "2382.TW",  # Quanta Computer
    "2308.TW",  # Delta Electronics
    "3711.TW",  # ASE Technology Holding
    "2303.TW",  # United Microelectronics (UMC)
    "3034.TW",  # Novatek Microelectronics
    "2379.TW",  # Realtek Semiconductor
    "6669.TW",  # Wiwynn
    "3008.TW",  # Largan Precision
    "2474.TW",  # Catcher Technology
    "2376.TW",  # Gigabyte Technology
    "2356.TW",  # Inventec
    "2357.TW",  # ASUSTek Computer
    "2377.TW",  # Micro-Star International (MSI)
    "3231.TW",  # Wistron
    "2353.TW",  # Acer
    "2344.TW",  # Winbond Electronics
    "2451.TW",  # Transcend Information
    "3037.TW",  # Unimicron Technology
    "2360.TW",  # Chroma ATE
    "2409.TW",  # AU Optronics
    "6488.TW",  # GlobalWafers
    "8046.TW",  # Nan Ya Printed Circuit
    "2049.TW",  # Hiwin Technologies
    "2347.TW",  # Synnex Technology International
    "5269.TW",  # Aspeed Technology
    "6415.TW",  # Silergy
    "6770.TW",  # Powerchip Semiconductor
    "8069.TW",  # E Ink Holdings
    "3017.TW",  # Asia Vital Components
    "3661.TW",  # Wiwynn (also used)
    "2615.TW",  # Wan Hai Lines (transport — moved later in original; keep for top-priority ordering)
    "4938.TW",  # Pegatron
    "2912.TW",  # President Chain Store (7-Eleven)
    "2227.TW",  # Yulon Motor (auto)
    "2105.TW",  # Cheng Shin Rubber (Maxxis)

    # ── Financial Holdings (TAIEX heavyweight cluster) ──
    "2881.TW",  # Fubon Financial Holding
    "2882.TW",  # Cathay Financial Holding
    "2891.TW",  # CTBC Financial Holding
    "2886.TW",  # Mega Financial Holding
    "2884.TW",  # E.SUN Financial Holding
    "2885.TW",  # Yuanta Financial Holding
    "2890.TW",  # SinoPac Financial Holding
    "2892.TW",  # First Financial Holding
    "5880.TW",  # Taiwan Cooperative Financial Holding
    "2880.TW",  # Hua Nan Financial Holding
    "2887.TW",  # Taishin Financial Holding
    "2883.TW",  # China Development Financial Holding
    "2888.TW",  # Shin Kong Financial Holding
    "2889.TW",  # KGI Financial Holding
    "2823.TW",  # China Life Insurance

    # ── Telecom ──
    "2412.TW",  # Chunghwa Telecom
    "3045.TW",  # Taiwan Mobile
    "4904.TW",  # Far EasTone Telecommunications

    # ── Plastics / Petrochemical (Formosa group + others) ──
    "1301.TW",  # Formosa Plastics
    "1303.TW",  # Nan Ya Plastics
    "1326.TW",  # Formosa Chemicals & Fibre
    "6505.TW",  # Formosa Petrochemical
    "1402.TW",  # Far Eastern New Century
    "1605.TW",  # Walsin Lihwa
    "1722.TW",  # Taiwan Fertilizer
    "1314.TW",  # China Petrochemical Development

    # ── Cement / Materials ──
    "1101.TW",  # Taiwan Cement
    "1102.TW",  # Asia Cement
    "1104.TW",  # Universal Cement

    # ── Steel / Metals ──
    "2002.TW",  # China Steel
    "2027.TW",  # ChengLoong (paper/packaging)

    # ── Retail / Consumer / Conglomerates ──
    "1216.TW",  # Uni-President Enterprises
    "2207.TW",  # Hotai Motor (Toyota Taiwan dealer)
    "9921.TW",  # Giant Manufacturing
    "9904.TW",  # Pou Chen (footwear OEM — Nike/Adidas)
    "9914.TW",  # Merida Industry
    "1234.TW",  # Hey-Song Corporation
    "1102B.TW",  # (preferred shares, may not exist as ticker — yfinance will skip if invalid)

    # ── Marine Transport / Airlines ──
    "2603.TW",  # Evergreen Marine
    "2609.TW",  # Yang Ming Marine Transport
    "2615.TW",  # Wan Hai Lines (already listed; will dedupe)
    "2610.TW",  # China Airlines
    "2618.TW",  # Eva Airways
    "2606.TW",  # U-Ming Marine Transport

    # ── E-commerce / Internet ──
    "8454.TW",  # momo.com (PChome 24h, e-commerce)
    "4945.TW",  # PChome Online
    "8044.TW",  # Cathay Hardware Industries

    # ── Pharma / Biotech ──
    "4174.TW",  # ScinoPharm Taiwan
    "4108.TW",  # PE Pharm
    "6446.TW",  # Pharma Essentia
    "4707.TW",  # Pegavision (contact lenses)
    "6541.TW",  # Sino Biopharmaceutical (smaller)

    # ── Industrial / Engineering / Construction ──
    "9933.TW",  # CTCI Corporation
    "1538.TW",  # Falcon Industry (industrial)
    "9938.TW",  # Pou Chen (already listed; dedupe)
    "1227.TW",  # Standard Foods

    # ── Additional electronics / mid-large caps ──
    "2421.TW",  # Sunonwealth Electric Machine
    "3045.TW",  # Taiwan Mobile (dedupe — already)
    "2455.TW",  # Visual Photonics Epitaxy
    "8081.TW",  # Tech Front
    "2393.TW",  # Everlight Electronics
    "8086.TW",  # Universal Microelectronics
    "6488.TW",  # GlobalWafers (dedupe — already)
    "3653.TW",  # Foxlink
    "2059.TW",  # Hiwin Technologies (dupe — already 2049)
    "2492.TW",  # Walsin Technology
    "2455.TW",  # Visual Photonics (dupe)

    # ── Energy / Utilities ──
    "9907.TW",  # Tung Ho Steel Enterprise
    "1419.TW",  # Shinkong Synthetic Fibers
    "1434.TW",  # Formosa Taffeta

    # ── Smaller financial / asset management ──
    "5871.TW",  # Chailease Holding
    "2812.TW",  # Taichung Commercial Bank

    # ── Misc large-mid caps for top-100 cushion ──
    "2329.TW",  # Orient Semiconductor
    "1517.TW",  # Lee Chi Enterprises
    "2548.TW",  # Huaku Development
    "2542.TW",  # Highwealth Construction
    "5871.TW",  # Chailease (dupe)
    "1504.TW",  # Tatung Co
    "9941.TW",  # Yu Chi Industrial
    "2204.TW",  # China Motor
    "2201.TW",  # Yulon Group (skip if invalid)
    "1802.TW",  # Taiwan Glass
    "2542.TW",  # Highwealth (dupe)
    "5347.TW",  # Vanguard International Semiconductor (VIS)
    "3702.TW",  # WPG Holdings
    "3406.TW",  # Genius Electronic Optical
    "2049.TW",  # Hiwin (dupe — earlier)
    "1789.TW",  # Excelsior Pharmtech
]

# Remove duplicates while preserving order
_seen = set()
_unique = []
for _t in TW_CANDIDATES:
    if _t not in _seen:
        _seen.add(_t)
        _unique.append(_t)
TW_CANDIDATES = _unique


# ── Company names (English) ──────────────────────────────────────────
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
    "6488.TW": "GlobalWafers",
    "8046.TW": "Nan Ya Printed Circuit",
    "2049.TW": "Hiwin Technologies",
    "2347.TW": "Synnex Technology",
    "5269.TW": "Aspeed Technology",
    "6415.TW": "Silergy",
    "6770.TW": "Powerchip Semiconductor",
    "8069.TW": "E Ink Holdings",
    "3017.TW": "Asia Vital Components",
    "3661.TW": "Wiwynn (alt)",
    "4938.TW": "Pegatron",
    "5347.TW": "Vanguard International Semi",
    "3702.TW": "WPG Holdings",
    "3406.TW": "Genius Electronic Optical",
    "2492.TW": "Walsin Technology",
    "3653.TW": "Foxlink",
    "2393.TW": "Everlight Electronics",

    # ── Financial Holdings ──
    "2881.TW": "Fubon Financial",
    "2882.TW": "Cathay Financial",
    "2891.TW": "CTBC Financial",
    "2886.TW": "Mega Financial",
    "2884.TW": "E.SUN Financial",
    "2885.TW": "Yuanta Financial",
    "2890.TW": "SinoPac Financial",
    "2892.TW": "First Financial",
    "5880.TW": "Taiwan Coop Financial",
    "2880.TW": "Hua Nan Financial",
    "2887.TW": "Taishin Financial",
    "2883.TW": "China Dev Financial",
    "2888.TW": "Shin Kong Financial",
    "2889.TW": "KGI Financial",
    "2823.TW": "China Life Insurance",
    "5871.TW": "Chailease Holding",
    "2812.TW": "Taichung Commercial Bank",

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
    "1101.TW": "Taiwan Cement",
    "1102.TW": "Asia Cement",
    "1104.TW": "Universal Cement",

    # ── Steel / Metals / Industrial ──
    "2002.TW": "China Steel",
    "2027.TW": "ChengLoong",
    "9907.TW": "Tung Ho Steel",

    # ── Retail / Consumer / Conglomerates ──
    "1216.TW": "Uni-President Enterprises",
    "2912.TW": "President Chain Store (7-Eleven)",
    "2207.TW": "Hotai Motor",
    "9921.TW": "Giant Manufacturing",
    "9904.TW": "Pou Chen",
    "9914.TW": "Merida Industry",
    "2227.TW": "Yulon Motor",
    "2105.TW": "Cheng Shin Rubber",
    "2204.TW": "China Motor",
    "1227.TW": "Standard Foods",

    # ── Marine Transport / Airlines ──
    "2603.TW": "Evergreen Marine",
    "2609.TW": "Yang Ming",
    "2615.TW": "Wan Hai Lines",
    "2610.TW": "China Airlines",
    "2618.TW": "Eva Airways",
    "2606.TW": "U-Ming Marine",

    # ── E-commerce / Internet ──
    "8454.TW": "momo.com",
    "4945.TW": "PChome Online",

    # ── Pharma / Biotech ──
    "4174.TW": "ScinoPharm",
    "4108.TW": "PE Pharm",
    "6446.TW": "Pharma Essentia",
    "4707.TW": "Pegavision",
    "6541.TW": "Sino Biopharmaceutical",

    # ── Industrial / Engineering / Construction ──
    "9933.TW": "CTCI Corporation",
    "2548.TW": "Huaku Development",
    "2542.TW": "Highwealth Construction",
    "1504.TW": "Tatung",
    "1802.TW": "Taiwan Glass",
    "1419.TW": "Shinkong Synthetic Fibers",
    "1434.TW": "Formosa Taffeta",
    "2421.TW": "Sunonwealth Electric Machine",
}
