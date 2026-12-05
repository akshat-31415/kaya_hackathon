"""SQLite run store at $KAYA_HOME/runs/runs.sqlite: tables `runs` and `steps` (plan.md section 8 item 8)."""
from __future__ import annotations

import json
import sqlite3
import time
from contextlib import closing

from kaya.engine import config

_SCHEMA = """
CREATE TABLE IF NOT EXISTS runs (run_id TEXT PRIMARY KEY, specialist TEXT, status TEXT, created_at TEXT,
                                 input_json TEXT, envelope_json TEXT);
CREATE TABLE IF NOT EXISTS steps (run_id TEXT, idx INTEGER, ts TEXT, kind TEXT, data_json TEXT);
CREATE INDEX IF NOT EXISTS steps_run ON steps(run_id);
"""


def _db() -> sqlite3.Connection:
    con = sqlite3.connect(config.runs_dir() / "runs.sqlite", timeout=30)
    con.executescript(_SCHEMA)
    return con


def add_step(run_id: str, idx: int, kind: str, data: dict) -> None:
    """Append one step (request summary, tool call, tool result, usage...) to a run's log."""
    with closing(_db()) as con, con:
        con.execute("INSERT INTO steps VALUES (?,?,?,?,?)",
                    (run_id, idx, time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), kind,
                     json.dumps(data, default=str)[:20000]))


def save_run(run_id: str, specialist: str, status: str, created_at: str, input_data: dict | None,
             envelope: dict) -> None:
    """Store (or replace) the final envelope of a run."""
    with closing(_db()) as con, con:
        con.execute("INSERT OR REPLACE INTO runs VALUES (?,?,?,?,?,?)",
                    (run_id, specialist, status, created_at, json.dumps(input_data, default=str),
                     json.dumps(envelope, default=str)))


def get_run(run_id: str) -> dict | None:
    """The envelope of a run plus its steps, or None if unknown."""
    with closing(_db()) as con:
        row = con.execute("SELECT specialist, status, created_at, input_json, envelope_json FROM runs WHERE run_id=?",
                          (run_id,)).fetchone()
        if not row:
            return None
        steps = con.execute("SELECT idx, ts, kind, data_json FROM steps WHERE run_id=? ORDER BY idx", (run_id,)).fetchall()
    return {"run_id": run_id, "specialist": row[0], "status": row[1], "created_at": row[2],
            "input": json.loads(row[3] or "null"), "envelope": json.loads(row[4] or "null"),
            "steps": [{"idx": s[0], "ts": s[1], "kind": s[2], "data": json.loads(s[3])} for s in steps]}
