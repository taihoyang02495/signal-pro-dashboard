# research/ — Signal Pro Screening Improvement Program

Research-first program to fix selection bias, measure real signal edge, and
calibrate the digest score. Plan + decision docs live in
`INVESTMENTS/specs/signal-pro-program/` (Chat/Cowork-visible); code and
results live here. Nothing in this directory is deployed; `data/` is
gitignored and regenerable.

| Study | Code | Output | Status |
|---|---|---|---|
| A1 — live flip forward-return audit | `audit/forward_returns_audit.py` | `results/live_audit_<date>.md` + summary CSV | ✅ 2026-06-12 (US+KR, 1,046 flips) |
| A2 — historical mechanism replay (2y) | `audit/replay_champion.py` + `audit/replay_analysis.py` | `results/a2_replay_analysis.md` | ✅ 2026-06-12 (38k obs; selection layer ≈ random; ensemble > champion) |
| A3 — strategy correlation map | (falls out of A2) | `results/a3_strategy_correlation.csv` | ✅ 2026-06-12 (eff. N = 10.4 of 12) |
| 1b — method briefs | `methods/BRIEFS.md` | specs `02b-method-briefs.md` | ✅ 2026-06-12 (12 techniques; B7/B10 rejected) |
| 1c — decision document (Gate 1) | — | specs `03-decision-document.md` | ✅ 2026-06-12 — AWAITING USER SIGN-OFF |

## Reproducing A1

```bash
/usr/bin/python3 research/audit/forward_returns_audit.py            # full (downloads prices)
/usr/bin/python3 research/audit/forward_returns_audit.py --no-fetch # cache-only, byte-deterministic
```

Reads the local Signal Pro Batch SQLite (US+KR flips since 2026-01-12) —
no cloud credentials needed. TW requires a read-only Turso token (pending).
