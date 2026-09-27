"""
A local SQLite file behind lib.turso_db's one HTTP call, for tests.

Replacing only _execute_pipeline means every function above it — the collector,
the pager, the rewrite guard, the gap filler — runs its own SQL unchanged.
"""

import os
import sqlite3
import tempfile


def _from_arg(a):
    t = a.get("type")
    if t == "null":
        return None
    if t == "integer":
        return int(a["value"])
    if t == "float":
        return float(a["value"])
    return a.get("value")


def _to_cell(v):
    if v is None:
        return {"type": "null"}
    if isinstance(v, int):
        return {"type": "integer", "value": str(v)}
    if isinstance(v, float):
        return {"type": "float", "value": v}
    return {"type": "text", "value": str(v)}


def pipeline(db):
    def run(requests_list):
        con = sqlite3.connect(db)
        out = []
        try:
            for req in requests_list:
                if req["type"] == "close":
                    out.append({"type": "ok", "response": {"type": "close"}})
                    continue
                stmt = req["stmt"]
                try:
                    cur = con.execute(stmt["sql"], [_from_arg(a) for a in stmt.get("args", [])])
                    rows = cur.fetchall() if cur.description else []
                    con.commit()
                    out.append({"type": "ok", "response": {"type": "execute", "result": {
                        "cols": [{"name": d[0]} for d in (cur.description or [])],
                        "rows": [[_to_cell(v) for v in r] for r in rows],
                        "affected_row_count": max(cur.rowcount, 0),
                        "last_insert_rowid": str(cur.lastrowid) if cur.lastrowid else None}}})
                except sqlite3.Error as e:
                    out.append({"type": "error", "error": {"message": str(e)}})
        finally:
            con.close()
        return {"results": out}
    return run


def attach(turso_db_module):
    """Point lib.turso_db at a fresh SQLite file; returns its path."""
    db = os.path.join(tempfile.mkdtemp(), "turso.db")
    turso_db_module._execute_pipeline = pipeline(db)
    return db
