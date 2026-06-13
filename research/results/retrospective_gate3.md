# Retrospective Gate-3 — v2 vs v1 on historical flips (NOT the live shadow)

Source: real inflection_events (US/KR local Jan-Jun, TW cloud). v2 forward
returns measured from EMISSION date (KR +2 trading-day persistence delay).
IN-SAMPLE on v2 params; same regime as design data. See caveats in answer.

| Market | v1 flips | v2 flips | volume kept | v1 whipsaw≤3d | v2 whipsaw≤3d | target | v1 BUY rel-hit | v2 BUY rel-hit |
|---|---|---|---|---|---|---|---|---|
| US | 554 | 554 | 100% | 7.9% | 7.9% | ≤4% | 59.1% (n=259) | 59.1% (n=259) |
| KR | 492 | 326 | 66% | 37.2% | 9.9% | ≤13% | 40.1% (n=227) | 33.1% (n=118) |
| TW | 122 | 122 | 100% | 23.8% | 23.8% | ≤8% | 59.6% (n=47) | 59.6% (n=47) |

## Retrospective verdict (per §4 targets)
- **US** (passthrough): v2≡v1 by construction (volume 100%, whipsaw 7.9%) — confirms the no-regression guarantee holds.
- **KR**: whipsaw 37%→10% (target ≤13%: PASS) · volume 66% (PASS) · precision 40%→33% (REGRESSED)
- **TW** (passthrough): v2≡v1 by construction (volume 100%, whipsaw 23.8%) — confirms the no-regression guarantee holds.
