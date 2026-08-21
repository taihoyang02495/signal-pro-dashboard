#!/usr/bin/env python3
"""
flips_history.py — turn a screening feed into the canonical `flips_<REF>.md`.

Answers `MESSAGE_to_code_flip_presenter_trigger.md` (Cowork → Code, 2026-06-16),
mechanism **(a) mechanical-in-fetcher**: the moment a fetch lands a NEW ref_date,
the tables can be generated deterministically from the feed markdown that was
just copied — no LLM, no new infra, no polling. The Cowork `daily-flip-presenter`
bridge currently polls at 07:30/08:30/09:30 HKT, so a flip can sit unseen for up
to ~90 minutes and the job emits 1–2 no-op notifications a day. Generating the
file at copy time removes both.

Why (a) and not (b): the "read" in a presented flip file is a judgement call, and
a headless agent run per fetch buys latency at the cost of a per-run spend and a
new failure mode on the critical path. The tables are the part that must be
there the instant data lands; the read is appended afterwards by Cowork/Chat.

**Input** — any feed file carrying the shared renderer's shapes:
  - the cloud digest / staging proposal (`lib.digest_renderer.render_digest`), and
  - the local digest / 0700 proposal (`scripts.daily_screening.render_section`).
Both emit the SAME `| Ticker | Name | Flip | Date | Price | Mkt Cap | Strategy |
Score |` summary table and the SAME `#### <TICKER> — <flip>` blocks with a
`**Signal stats**` section (PR #19/#22 parity), so one parser serves both. The
local feed simply has one table per bucket and no YAML frontmatter; rows are
merged across tables and de-duplicated by ticker.

**Output** — the 16-column default format recorded in SHARED_CONTEXT.md, split
into the two blocks the format specifies:
  Block A: Ticker · Company · Signal · Date · Price · Mkt Cap · Family ·
           Strategy · Score · Confidence
  Block B: Hit 5/10/20d · n / total n · Median α10d · Rev/EPS YoY · Fwd P/E ·
           Peers Fwd P/E
Fit is deliberately never surfaced. Cooling (SELL) flips render "—" across the
BUY-only stats, matching the engine's BUY-only hit/alpha definitions.

Parsing is defensive by design: this runs on the fetch path, so a field it
cannot read becomes "—" rather than an exception. A feed with no recognisable
flips yields an empty flip list, and the caller decides what to do about it.
"""

from __future__ import annotations

import re
from typing import Any

# The summary-table header both renderers emit. Matched loosely (cell text only)
# so the optional " Family | Conf |" stats columns don't break detection.
_TABLE_HDR_RE = re.compile(
    r"^\|\s*Ticker\s*\|\s*Name\s*\|\s*Flip\s*\|\s*Date\s*\|", re.I)
_SEP_ROW_RE = re.compile(r"^\|[\s\-:|]+\|$")
_FLIP_HDR_RE = re.compile(r"^####\s+(\S+)\s+—\s+(.+?)\s*$")

_FIELD_RES = {
    "family_line": re.compile(r"^-\s+\*Strategy family\*:\s*(.+?)\s*$"),
    "score_line": re.compile(r"^-\s+\*Signal strength \(score\)\*:\s*(.+?)\s*$"),
    "conf_line": re.compile(r"^-\s+\*Confidence \(composite[^)]*\)\*:\s*(.+?)\s*$"),
    "hit_line": re.compile(
        r"^-\s+\*Hit rate\*:\s*5d\s*(\S+)\s*·\s*10d\s*(\S+)\s*·\s*20d\s*(\S+)"),
    "sample_line": re.compile(
        r"^-\s+\*Sample\*:\s*n\s*(\S+)\s*/\s*total n\s*(\S+)"),
    "alpha_line": re.compile(
        r"^-\s+\*Median alpha 10d\*:\s*(\S+)\s*\(vs\s*([^)]+)\)"),
    "growth_line": re.compile(r"^-\s+\*Growth driver\*:\s*(.+?)\s*$"),
    "val_line": re.compile(r"^-\s+\*Valuation\*:\s*(.+?)\s*$"),
}

# "fwd P/E 12.3x (peers 18.4x, TTM 9.1x)" → the two multiples we surface.
_FWD_PE_RE = re.compile(r"fwd P/E\s*([\d.]+)x", re.I)
_PEER_PE_RE = re.compile(r"peers\s*([\d.]+)x", re.I)
# "Revenue growth +21.3% YoY; earnings growth +45.0% YoY"
_REV_RE = re.compile(r"revenue growth\s*([+-]?[\d.]+%)", re.I)
_EPS_RE = re.compile(r"earnings growth\s*([+-]?[\d.]+%)", re.I)

DASH = "—"


# ── Frontmatter ────────────────────────────────────────────────────────
def parse_frontmatter(md: str) -> dict[str, str]:
    """Read the leading `---` YAML block, if any. Flat key: value only."""
    lines = md.splitlines()
    if not lines or lines[0].strip() != "---":
        return {}
    out: dict[str, str] = {}
    for line in lines[1:]:
        if line.strip() == "---":
            break
        if ":" not in line:
            continue
        k, _, v = line.partition(":")
        out[k.strip()] = v.strip()
    return out


# ── Feed parsing ───────────────────────────────────────────────────────
def _split_cells(row: str) -> list[str]:
    cells = row.strip().strip("|").split("|")
    return [c.strip().strip("*").strip() for c in cells]


def _parse_tables(md: str) -> dict[str, dict[str, Any]]:
    """Every summary-table row in the document, keyed by ticker.

    The local feed emits one table per bucket (current / previously held / new),
    so rows are merged; the first occurrence of a ticker wins.
    """
    out: dict[str, dict[str, Any]] = {}
    lines = md.splitlines()
    i = 0
    while i < len(lines):
        if not _TABLE_HDR_RE.match(lines[i].strip()):
            i += 1
            continue
        header = _split_cells(lines[i])
        has_stats = any(c.lower() == "family" for c in header)
        i += 1
        if i < len(lines) and _SEP_ROW_RE.match(lines[i].strip()):
            i += 1
        while i < len(lines) and lines[i].strip().startswith("|"):
            cells = _split_cells(lines[i])
            i += 1
            if len(cells) < 8:
                continue
            ticker = cells[0]
            if not ticker or ticker in out:
                continue
            out[ticker] = {
                "ticker": ticker,
                "company": cells[1] or DASH,
                "flip": cells[2] or DASH,
                "date": cells[3] or DASH,
                "price": cells[4] or DASH,
                "mcap": cells[5] or DASH,
                "strategy": cells[6] or DASH,
                "score": cells[7] or DASH,
                "family": cells[8] if has_stats and len(cells) > 8 else None,
                "conf": cells[9] if has_stats and len(cells) > 9 else None,
            }
    return out


def _parse_blocks(md: str) -> dict[str, dict[str, Any]]:
    """Per-flip `#### TICKER — flip` sections, keyed by ticker."""
    out: dict[str, dict[str, Any]] = {}
    current: dict[str, Any] | None = None
    for raw in md.splitlines():
        line = raw.rstrip()
        m = _FLIP_HDR_RE.match(line)
        if m:
            ticker = m.group(1).strip("*` ")
            current = out.setdefault(ticker, {"ticker": ticker,
                                              "flip_label": m.group(2)})
            continue
        if current is None:
            continue
        # A new top-level section ends the block.
        if line.startswith("## ") or line.startswith("# "):
            current = None
            continue
        for key, rx in _FIELD_RES.items():
            mm = rx.match(line)
            if mm:
                current[key] = mm.groups() if len(mm.groups()) > 1 else mm.group(1)
                break
    return out


def _family_from_line(v: Any) -> str | None:
    """'volmom (S11 VolManaged Mom)' → 'volmom'."""
    if not isinstance(v, str):
        return None
    return v.split("(")[0].strip() or None


def _flip_destination(text: str) -> str | None:
    """The right-hand side of a 'FROM -> TO' flip string, upper-cased."""
    for arrow in ("→", "->"):
        if arrow in text:
            return text.split(arrow)[-1].strip().upper()
    return None


def _is_cooling(flip: str, flip_label: str) -> bool:
    """True when the flip's DESTINATION is SELL (momentum cooling).

    The destination decides, never a substring of the whole flip string: a
    genuine "SELL -> BUY" contains the word SELL on the LEFT of the arrow but
    is the most actionable BUY signal there is. Reading the whole string
    misclassified it as cooling, which blanked exactly the stats a reader
    most wants (observed live on JPM, 2026-08-19: conf 43%, n 46/220, all
    dashed out).
    """
    combined = f"{flip} {flip_label}".upper()
    # The renderer appends an explicit marker on SELL flips — trust it first.
    if "COOLING" in combined:
        return True
    for src in (flip, flip_label):
        dest = _flip_destination(str(src or "").upper())
        if dest:
            return dest.startswith("SELL")
    # No arrow to read (malformed feed) — fall back to the loose check rather
    # than silently calling an unknown flip actionable.
    return "SELL" in combined


def parse_flip_feed(md: str) -> dict[str, Any]:
    """Parse a screening feed into {ref_date, market, flips:[...]}.

    Never raises on malformed input: unreadable fields come back as None and
    are rendered as "—".
    """
    fm = parse_frontmatter(md)
    ref_date = fm.get("ref_date")
    market = fm.get("market")
    if not ref_date:
        m = re.search(r"^#\s+Daily Screening\s+—\s+(\d{4}-\d{2}-\d{2})", md, re.M)
        ref_date = m.group(1) if m else None
    if not market:
        m = re.search(r"market:\s*([A-Za-z]{2,3})\b", md)
        market = m.group(1).upper() if m else "US"

    tables = _parse_tables(md)
    blocks = _parse_blocks(md)

    flips: list[dict[str, Any]] = []
    for ticker in list(tables) + [t for t in blocks if t not in tables]:
        row = dict(tables.get(ticker) or {"ticker": ticker})
        blk = blocks.get(ticker) or {}
        flip_label = blk.get("flip_label", "")
        row.setdefault("company", DASH)
        row.setdefault("flip", flip_label or DASH)
        row.setdefault("date", ref_date or DASH)
        for k in ("price", "mcap", "strategy"):
            row.setdefault(k, DASH)

        row["cooling"] = _is_cooling(str(row.get("flip") or ""), flip_label)
        row["family"] = row.get("family") or _family_from_line(blk.get("family_line")) or DASH
        if not row.get("score") or row["score"] == DASH:
            row["score"] = blk.get("score_line") or DASH
        row["conf"] = row.get("conf") or blk.get("conf_line") or DASH

        hit = blk.get("hit_line")
        row["hit5"], row["hit10"], row["hit20"] = hit if hit else (None, None, None)
        sample = blk.get("sample_line")
        row["n"], row["total_n"] = sample if sample else (None, None)
        alpha = blk.get("alpha_line")
        row["alpha10"], row["bench"] = alpha if alpha else (None, None)

        val = blk.get("val_line") or ""
        m = _FWD_PE_RE.search(val)
        row["fwd_pe"] = f"{m.group(1)}x" if m else None
        m = _PEER_PE_RE.search(val)
        row["peer_pe"] = f"{m.group(1)}x" if m else None

        growth = blk.get("growth_line") or ""
        rev = _REV_RE.search(growth)
        eps = _EPS_RE.search(growth)
        if rev or eps:
            row["rev_eps"] = f"{rev.group(1) if rev else DASH} / {eps.group(1) if eps else DASH}"
        else:
            row["rev_eps"] = None
        flips.append(row)

    return {"ref_date": ref_date, "market": (market or "US").upper(), "flips": flips}


# ── Rendering ──────────────────────────────────────────────────────────
def _c(v: Any) -> str:
    """Cell value or the em-dash placeholder."""
    s = "" if v is None else str(v).strip()
    return s if s else DASH


def _buy_only(row: dict[str, Any], key: str) -> str:
    """BUY-only stats: cooling flips get "—", not a misleading number.

    hit and median alpha are defined over historical BUY signals only, so a
    momentum-cooling (SELL) flip has nothing to report there.
    """
    return DASH if row.get("cooling") else _c(row.get(key))


def render_flips_history(feed: dict[str, Any], *, generated_note: str = "") -> str:
    """Render the canonical `flips_<REF>.md` body (Block A + Block B).

    Matches the 16-column default format in SHARED_CONTEXT.md. Fit is never
    surfaced. Interchangeable with the Cowork bridge's output, so the two can
    coexist while the trigger is being verified.
    """
    ref_date = feed.get("ref_date") or DASH
    market = feed.get("market") or "US"
    flips = feed.get("flips") or []
    n_buy = sum(1 for f in flips if not f.get("cooling"))
    n_cool = len(flips) - n_buy

    bench = next((f.get("bench") for f in flips if f.get("bench")), None)

    out = [
        f"# Flips — {market} · ref {ref_date}",
        "",
        f"**{len(flips)} flip(s)** — {n_buy} BUY▲ / {n_cool} cooling▼"
        f"{f' · alpha benchmark {bench}' if bench else ''}",
        "",
    ]
    if generated_note:
        out += [f"_{generated_note}_", ""]
    if not flips:
        out += [f"**No flips on {ref_date}.**", ""]
        return "\n".join(out)

    out += [
        "## Block A — signal",
        "",
        "| Ticker | Company | Signal | Date | Price | Mkt Cap | Family | Strategy | Score | Confidence |",
        "|---|---|---|---|---:|---:|---|---|---:|---:|",
    ]
    for f in flips:
        arrow = "▼" if f.get("cooling") else "▲"
        out.append(
            f"| **{_c(f.get('ticker'))}** | {_c(f.get('company'))} | "
            f"{_c(f.get('flip'))} {arrow} | {_c(f.get('date'))} | "
            f"{_c(f.get('price'))} | {_c(f.get('mcap'))} | {_c(f.get('family'))} | "
            f"{_c(f.get('strategy'))} | {_c(f.get('score'))} | {_c(f.get('conf'))} |"
        )

    out += [
        "",
        "## Block B — signal quality + fundamentals",
        "",
        "| Ticker | Hit 5d | Hit 10d | Hit 20d | n / total n | Median α10d | Rev/EPS YoY | Fwd P/E | Peers Fwd P/E |",
        "|---|---:|---:|---:|---:|---:|---|---:|---:|",
    ]
    for f in flips:
        n, tot = f.get("n"), f.get("total_n")
        sample = DASH if f.get("cooling") or not (n or tot) else f"{_c(n)} / {_c(tot)}"
        out.append(
            f"| **{_c(f.get('ticker'))}** | {_buy_only(f, 'hit5')} | "
            f"{_buy_only(f, 'hit10')} | {_buy_only(f, 'hit20')} | {sample} | "
            f"{_buy_only(f, 'alpha10')} | {_c(f.get('rev_eps'))} | "
            f"{_c(f.get('fwd_pe'))} | {_c(f.get('peer_pe'))} |"
        )

    out += [
        "",
        "_hit = forward alpha vs index > 0 at that horizon; EB shrinkage K=12; "
        "n = qualifying BUY signals / total n = all BUY flips over the trailing "
        "audit window (~90d). Cooling (SELL) flips show \"—\" because hit and "
        "median alpha are defined for BUY signals only. Fit is intentionally "
        "omitted._",
        "",
        "_Tables generated mechanically at fetch time. The hardest-interpretation "
        "read is appended separately by Cowork/Chat._",
        "",
    ]
    return "\n".join(out)


def render_research_log_entries(feed: dict[str, Any]) -> str:
    """Thin `US/KR/TW_research_log.md` entries — signal data only.

    Deliberately carries NO fundamental analysis: that is Chat's Stage 2-4 work.
    Cooling flips are marked [INFORMATIONAL] per B12 (SELL flips are momentum
    exhaustion, not decline predictors).
    """
    ref_date = feed.get("ref_date") or DASH
    market = feed.get("market") or "US"
    flips = feed.get("flips") or []
    if not flips:
        return ""

    lines = [f"## Flips — {ref_date} ({market}, mechanical entry)", ""]
    for f in flips:
        tag = " [INFORMATIONAL]" if f.get("cooling") else ""
        stats = (
            DASH if f.get("cooling")
            else (f"conf {_c(f.get('conf'))} · hit10d {_c(f.get('hit10'))} · "
                  f"α10d {_c(f.get('alpha10'))} · n {_c(f.get('n'))}/{_c(f.get('total_n'))}")
        )
        lines.append(
            f"- **{_c(f.get('ticker'))}**{tag} — {_c(f.get('company'))} · "
            f"{_c(f.get('flip'))} @ {_c(f.get('price'))} · "
            f"{_c(f.get('family'))}/{_c(f.get('strategy'))} · score {_c(f.get('score'))} · "
            f"{stats}"
        )
    lines += ["", "_Signal data only — no fundamental analysis (Chat Stage 2-4)._", ""]
    return "\n".join(lines)
