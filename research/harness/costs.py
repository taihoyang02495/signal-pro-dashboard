"""Per-market friction + index-proxy constants — single source for the
harness, evaluator, and (Phase 3) the production selection layer.

Rates verified 2026-06-12:
  US: commission 0.10%/side (IBKR-tier assumption), no transfer tax.
  KR: commission 0.10%/side + 0.20% sell-side tax (2026 uniform rate:
      KOSPI 0.05% STT + 0.15% agri special tax; KOSDAQ 0.20%).
  TW: commission 0.10%/side + 0.30% securities transaction tax on sells.
"""

ROUND_TRIP_COST = {"US": 0.0020, "KR": 0.0040, "TW": 0.0050}

INDEX_PROXY = {"US": "^GSPC", "KR": "^KS11", "TW": "^TWII"}

HORIZONS_D = [1, 5, 10, 20]   # trading-day forward horizons
