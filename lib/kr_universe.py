"""
kr_universe.py — Korean stock (KOSPI + KOSDAQ) ticker universe.
~300 stocks for batch scanning, sorted by market cap dynamically.
Tickers use yfinance format: .KS (KOSPI) / .KQ (KOSDAQ).
"""

# ── KOSPI large-caps + mid-caps (~230) ──────────────────────────────
# Ordered by approximate market cap (mega-caps first for partial-build priority)
KR_CANDIDATES = [
    # ── KOSPI — Mega / Large caps (existing seed, priority-sorted) ──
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
    "081660.KS",  # Misto Holdings (prev Fila Holdings)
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

    # ── KOSDAQ — Top leaders (existing seed) ──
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

# Remove duplicates while preserving order
_seen = set()
_unique = []
for _t in KR_CANDIDATES:
    if _t not in _seen:
        _seen.add(_t)
        _unique.append(_t)
KR_CANDIDATES = _unique

# ── Company names (English) ──────────────────────────────────────────
KR_COMPANY_NAMES = {
    # ── KOSPI — Mega / Large caps ──
    "005930.KS": "Samsung Electronics",
    "000660.KS": "SK Hynix",
    "373220.KS": "LG Energy Solution",
    "207940.KS": "Samsung Biologics",
    "006400.KS": "Samsung SDI",
    "051910.KS": "LG Chem",
    "005380.KS": "Hyundai Motor",
    "000270.KS": "Kia",
    "035420.KS": "Naver",
    "035720.KS": "Kakao",
    "068270.KS": "Celltrion",
    "105560.KS": "KB Financial",
    "055550.KS": "Shinhan Financial",
    "005490.KS": "POSCO Holdings",
    "012330.KS": "Hyundai Mobis",
    "028260.KS": "Samsung C&T",
    "003670.KS": "POSCO Future M",
    "066570.KS": "LG Electronics",
    "259960.KS": "Krafton",
    "034730.KS": "SK Inc",
    "003550.KS": "LG Corp",
    "032830.KS": "Samsung Life",
    "096770.KS": "SK Innovation",
    "086790.KS": "Hana Financial",
    "316140.KS": "Woori Financial",
    "009150.KS": "Samsung Electro-Mechanics",
    "017670.KS": "SK Telecom",
    "030200.KS": "KT",
    "000810.KS": "Samsung Fire & Marine",
    "018260.KS": "Samsung SDS",
    "033780.KS": "KT&G",
    "352820.KS": "HYBE",
    "003490.KS": "Korean Air",
    "011200.KS": "HMM",
    "138040.KS": "Meritz Financial",
    "010130.KS": "Korea Zinc",
    "090430.KS": "Amorepacific",
    "267250.KS": "HD Hyundai",
    "009540.KS": "HD Korea Shipbuilding",
    "011070.KS": "LG Innotek",
    "024110.KS": "Industrial Bank of Korea",
    "000720.KS": "Hyundai E&C",
    "015760.KS": "Korea Electric Power",
    "047050.KS": "POSCO International",
    "004020.KS": "Hyundai Steel",
    "036570.KS": "NCsoft",
    "302440.KS": "SK Bioscience",
    "010140.KS": "Samsung Heavy Industries",
    "326030.KS": "SK Biopharmaceuticals",
    "180640.KS": "Hanjin Kal",
    "161390.KS": "Hankook Tire",
    "097950.KS": "CJ CheilJedang",
    "402340.KS": "SK Square",
    "005830.KS": "DB Insurance",
    "034220.KS": "LG Display",
    "006800.KS": "Mirae Asset Securities",
    "128940.KS": "Hanmi Pharm",
    "000100.KS": "Yuhan Corp",
    "051900.KS": "LG H&H",
    "016360.KS": "Samsung Securities",
    "271560.KS": "Orion",
    "009830.KS": "Hanwha Solutions",
    "272210.KS": "Hanwha Systems",
    "010950.KS": "S-Oil",
    "034020.KS": "Doosan Enerbility",
    "042660.KS": "Hanwha Ocean",
    "241560.KS": "Doosan Bobcat",
    "011780.KS": "Kumho Petrochemical",
    "002790.KS": "Amorepacific Group",
    "021240.KS": "Coway",
    "000880.KS": "Hanwha Corp",
    "004170.KS": "Shinsegae",
    "139480.KS": "E-Mart",
    "007070.KS": "GS Retail",
    "078930.KS": "GS",
    "069960.KS": "Hyundai Department Store",
    # ── KOSPI — Defense / Aerospace / Shipbuilding ──
    "012450.KS": "Hanwha Aerospace",
    "329180.KS": "HD Hyundai Heavy Industries",
    "267260.KS": "HD Hyundai Electric",
    "443060.KS": "HD Hyundai Marine Solution",
    "064350.KS": "Hyundai Rotem",
    "047810.KS": "Korea Aerospace Industries",
    "079550.KS": "LIG Nex1",
    # ── KOSPI — Platform / Fintech ──
    "323410.KS": "KakaoBank",
    "377300.KS": "KakaoPay",
    # ── KOSPI — Gaming / Entertainment ──
    "462870.KS": "SHIFT UP",
    "251270.KS": "Netmarble",
    "181710.KS": "NHN",
    "192080.KS": "DoubleUGames",
    "034120.KS": "SBS Media Holdings",
    "030000.KS": "Cheil Worldwide",
    "214320.KS": "Innocean Worldwide",
    # ── KOSPI — Automotive / Transport / Logistics ──
    "086280.KS": "Hyundai Glovis",
    "000120.KS": "CJ Logistics",
    "028670.KS": "PanOcean",
    "073240.KS": "Kumho Tire",
    "020560.KS": "Asiana Airlines",
    "272450.KS": "Jin Air",
    "089590.KS": "Jeju Air",
    "204320.KS": "Mando",
    "018880.KS": "Hanon Systems",
    "307950.KS": "Hyundai Autoever",
    "005850.KS": "SL Corp",
    # ── KOSPI — Semiconductor / Tech ──
    "042700.KS": "Hanmi Semiconductor",
    "000990.KS": "DB HiTek",
    "012510.KS": "Douzone Bizon",
    "137310.KS": "SD Biosensor",
    "454910.KS": "Doosan Robotics",
    # ── KOSPI — Consumer / Retail / Food ──
    "383220.KS": "F&F",
    "081660.KS": "Misto Holdings",
    "282330.KS": "BGF Retail",
    "035250.KS": "Kangwon Land",
    "005180.KS": "Binggrae",
    "004990.KS": "LOTTE Corp",
    "023530.KS": "LOTTE Shopping",
    "005300.KS": "LOTTE Chilsung Beverage",
    "280360.KS": "LOTTE Confectionery",
    "007310.KS": "Ottogi",
    "004370.KS": "Nongshim",
    "003230.KS": "Samyang Foods",
    "000080.KS": "HiteJinro",
    "192400.KS": "Cuckoo Holdings",
    "284740.KS": "Cuckoo Homesys",
    "001680.KS": "Daesang",
    "031430.KS": "Shinsegae International",
    "339770.KS": "Kyochon F&B",
    "111770.KS": "Youngone",
    "093050.KS": "LF Corp",
    "005440.KS": "Hyundai Green Food",
    "039130.KS": "Hana Tour Service",
    "009240.KS": "Hanssem",
    "161890.KS": "Kolmar Korea",
    "024720.KS": "Kolmar Korea Holdings",
    "192820.KS": "Cosmax",
    "105630.KS": "Hansae",
    # ── KOSPI — Industrial / Energy / Materials ──
    "006260.KS": "LS Corp",
    "010120.KS": "LS Electric",
    "229640.KS": "LS Eco Energy",
    "036460.KS": "Korea Gas Corp",
    "011170.KS": "LOTTE Chemical",
    "014680.KS": "Hansol Chemical",
    "002380.KS": "KCC Corp",
    "344820.KS": "KCC Glass",
    "112610.KS": "CS Wind",
    "336370.KS": "Solus Advanced Materials",
    "000150.KS": "Doosan Corp",
    "010060.KS": "OCI Holdings",
    "004800.KS": "Hyosung",
    "298050.KS": "Hyosung Advanced Materials",
    "298000.KS": "Hyosung Chemical",
    "298040.KS": "Hyosung Heavy Industries",
    "298020.KS": "Hyosung TNC",
    "005810.KS": "Poongsan",
    "004430.KS": "Songwon Industrial",
    "003240.KS": "Taekwang Industrial",
    "248070.KS": "Solum",
    "001230.KS": "Dongkuk Steel Mill",
    "002960.KS": "Hankook Shell Oil",
    "009450.KS": "Kyungdong Navien",
    "120110.KS": "Kolon Industries",
    "002020.KS": "Kolon Corp",
    "036530.KS": "SNT Holdings",
    "064960.KS": "SNT Motiv",
    "213500.KS": "Hansol Paper",
    # ── KOSPI — Telecom / Media ──
    "032640.KS": "LG Uplus",
    "037560.KS": "LG HelloVision",
    # ── KOSPI — Financial ──
    "138930.KS": "BNK Financial",
    "175330.KS": "JB Financial",
    "139130.KS": "DGB Financial",
    "008930.KS": "Hanmi Science",
    "039490.KS": "Kiwoom Securities",
    "003540.KS": "Daishin Securities",
    "003690.KS": "Korean Reinsurance",
    "000370.KS": "Hanwha General Insurance",
    "088350.KS": "Hanwha Life Insurance",
    # ── KOSPI — Pharma / Bio ──
    "069620.KS": "Daewoong Pharmaceutical",
    "003850.KS": "Boryung",
    "185750.KS": "Chongkundang",
    "007570.KS": "Ilyang Pharmaceutical",
    "001060.KS": "JW Pharmaceutical",
    "271980.KS": "Jeil Pharmaceutical",
    "009290.KS": "Kwangdong Pharmaceutical",
    "004310.KS": "Hyundai Pharmaceutical",
    "145720.KS": "Dentium",
    # ── KOSPI — Construction ──
    "006360.KS": "GS E&C",
    "375500.KS": "DL E&C",
    "000210.KS": "DL Inc",
    "009410.KS": "Taeyang E&C",
    # ── KOSPI — SK Group affiliates ──
    "001740.KS": "SK Networks",
    "285130.KS": "SK Chemicals",
    "361610.KS": "SK IE Technology",
    "018670.KS": "SK Gas",
    "006120.KS": "SK Discovery",
    "210980.KS": "SK D&D",
    "011790.KS": "SKC",
    # ── KOSPI — LX / Conglomerate ──
    "108670.KS": "LX Hausys",
    "383800.KS": "LX Holdings",
    "001120.KS": "LX International",
    # ── KOSPI — Other large / mid-caps ──
    "001040.KS": "CJ Corp",
    "036580.KS": "FARMSCO",
    "267270.KS": "HD Hyundai Construction Equipment",
    "227840.KS": "Hyundai Corporation Holdings",
    "011760.KS": "Hyundai Corp",
    "000670.KS": "Youngpoong",
    "012750.KS": "S-1 Corp",
    "004000.KS": "LOTTE Fine Chemical",
    "001390.KS": "Korea Ginseng Corp",
    "088980.KS": "Macquarie Korea Infrastructure Fund",
    "006040.KS": "Dongwon Industries",
    "001800.KS": "Orion Holdings",
    "000320.KS": "Noroo Holdings",
    "123690.KS": "Hankook Cosmetics",
    "192650.KS": "Dreamtech",
    "005740.KS": "CrownHaiTai Holdings",
    "001250.KS": "GS Global",
    "007280.KS": "Korea Steel Shapes",
    # ── KOSDAQ — Top leaders ──
    "247540.KQ": "Ecopro BM",
    "086520.KQ": "Ecopro",
    "263750.KQ": "Pearl Abyss",
    "293490.KQ": "Kakao Games",
    "068760.KQ": "Celltrion Healthcare",
    "196170.KQ": "Alteogen",
    "145020.KQ": "Hugel",
    "041510.KQ": "SM Entertainment",
    "357780.KQ": "Soulbrain",
    "253450.KQ": "Studio Dragon",
    "035760.KQ": "CJ ENM",
    "095340.KQ": "ISC",
    "058470.KQ": "LEENO Industrial",
    "039030.KQ": "EO Technics",
    "328130.KQ": "Lunit",
    "067310.KQ": "Hana Micron",
    "141080.KQ": "LCB",
    # ── KOSDAQ — Biotech / Pharma ──
    "028300.KQ": "HLB",
    "298380.KQ": "ABL Bio",
    "950160.KQ": "Kolon TissueGene",
    "214370.KQ": "Caregen",
    "087010.KQ": "Peptron",
    "310210.KQ": "Voronoi",
    "140410.KQ": "Mezzion Pharma",
    "347850.KQ": "D&D Pharmatech",
    "214450.KQ": "PharmaResearch",
    "237690.KQ": "ST Pharm",
    "039200.KQ": "Oscotec",
    "085660.KQ": "Chabiotech",
    "048410.KQ": "Hyundai Bioscience",
    "082270.KQ": "GemVax & KAEL",
    "226950.KQ": "OliX Pharmaceuticals",
    "290650.KQ": "L&C Bio",
    "397030.KQ": "AprilBio",
    "195940.KQ": "HK inno.N",
    "086900.KQ": "Medy-Tox",
    "086450.KQ": "DongKook Pharmaceutical",
    "096530.KQ": "Seegene",
    "115180.KQ": "Qurient",
    "174900.KQ": "AbClon",
    "358570.KQ": "GI Innovation",
    "389470.KQ": "Inventage Lab",
    "376900.KQ": "ROKIT Healthcare",
    "475830.KQ": "Orum Therapeutics",
    "476060.KQ": "Onconic Therapeutics",
    "000250.KQ": "Sam Chun Dang Pharm",
    "234080.KQ": "JW Lifescience",
    "491000.KQ": "Livsmed",
    # ── KOSDAQ — Semiconductor / Electronics ──
    "403870.KQ": "HPSP",
    "240810.KQ": "Wonik IPS",
    "036930.KQ": "Jusung Engineering",
    "098460.KQ": "Koh Young Technology",
    "222800.KQ": "SIMMTECH",
    "036540.KQ": "SFA Semicon",
    "065350.KQ": "Shinsung Delta Tech",
    "084370.KQ": "Eugene Technology",
    "257720.KQ": "Silicon2",
    "101490.KQ": "S&S Tech",
    "043260.KQ": "Sungho Electronics",
    "080220.KQ": "Jeju Semiconductor",
    "218410.KQ": "RFHIC",
    "204270.KQ": "JNTC",
    "078600.KQ": "Daejoo Electronic Materials",
    "161580.KQ": "Philoptics",
    "183300.KQ": "KoMiCo",
    "166090.KQ": "Hana Materials",
    "171090.KQ": "Sunic System",
    "213420.KQ": "Duk San Neolux",
    "031980.KQ": "PSK Holdings",
    "319660.KQ": "PSK Inc",
    "131970.KQ": "Doosan Tesna",
    "348370.KQ": "Enchem",
    "440110.KQ": "FADU",
    "490470.KQ": "SemiFive",
    "437730.KQ": "Samhyun",
    "056190.KQ": "SFA Engineering",
    "089030.KQ": "Techwing",
    "417200.KQ": "LS Materials",
    "033100.KQ": "Cheryong Electric",
    "295310.KQ": "HVM",
    # ── KOSDAQ — Robotics ──
    "277810.KQ": "Rainbow Robotics",
    "108490.KQ": "ROBOTIS",
    "090710.KQ": "Hyulim Robot",
    "056080.KQ": "Yujin Robot",
    "348340.KQ": "Neuromeka",
    "466100.KQ": "CLOBOT",
    "388720.KQ": "Yuil Robotics",
    # ── KOSDAQ — Entertainment ──
    "035900.KQ": "JYP Entertainment",
    "122870.KQ": "YG Entertainment",
    "376300.KQ": "DEAR U",
    "112040.KQ": "Wemade",
    # ── KOSDAQ — Industrial / Materials ──
    "005290.KQ": "Dongjin Semichem",
    "083650.KQ": "BHI",
    "064760.KQ": "Tokai Carbon Korea",
    "030530.KQ": "Wonik Holdings",
    "036830.KQ": "Soulbrain Holdings",
    "038500.KQ": "Sampyo Cement",
    "003380.KQ": "Harim Holdings",
    "060370.KQ": "LS Marine Solution",
    "033500.KQ": "Dongsung FineTec",
    "006730.KQ": "Seobu T&D",
    "014620.KQ": "Sung Kwang Bend",
    "281740.KQ": "Lake Materials",
    "388210.KQ": "CMTX",
    # ── KOSDAQ — Other Tech / Services ──
    "214150.KQ": "CLASSYS",
    "140860.KQ": "Park Systems",
    "319400.KQ": "Hyundai Movex",
    "032820.KQ": "Woori Technology",
    "058610.KQ": "SPG",
    "178320.KQ": "Seojin System",
    "323280.KQ": "Taesung",
    "099320.KQ": "Satrec Initiative",
    "160190.KQ": "Higen Motor",
    "189300.KQ": "Intellian Technologies",
    "052400.KQ": "Kona I",
    "082920.KQ": "Vitzrocell",
    "241710.KQ": "Cosmecca Korea",
    "131290.KQ": "TSE",
    "095610.KQ": "TES",
    "137400.KQ": "People & Technology",
    "124500.KQ": "ITCEN Global",
    "100790.KQ": "Mirae Asset Venture Investment",
    "032190.KQ": "Daou Data",
    "445680.KQ": "Curiox Biosystems",
    "456160.KQ": "G2GBIO",
}
