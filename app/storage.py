"""SQLite persistence for nodes, test runs and results."""
from __future__ import annotations

import json
import sqlite3
import threading
import time

from .profile import DATA_DIR

DB_PATH = DATA_DIR / "tester.db"
_lock = threading.Lock()

SCHEMA = """
CREATE TABLE IF NOT EXISTS nodes (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    address TEXT NOT NULL UNIQUE,
    location TEXT DEFAULT '',
    notes TEXT DEFAULT ''
);
CREATE TABLE IF NOT EXISTS runs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    started REAL, finished REAL,
    status TEXT, operator TEXT, notes TEXT,
    profile_name TEXT, profile_yaml TEXT,
    node_ids TEXT, summary TEXT
);
CREATE TABLE IF NOT EXISTS results (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id INTEGER, node_id INTEGER, node_name TEXT, address TEXT,
    step TEXT, item TEXT, status TEXT, expected TEXT, actual TEXT, message TEXT,
    ts REAL
);
CREATE INDEX IF NOT EXISTS idx_results_run ON results(run_id);
CREATE TABLE IF NOT EXISTS case_results (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id INTEGER, node_id INTEGER, node_name TEXT, address TEXT,
    cycle INTEGER, idx INTEGER, name TEXT, status TEXT,
    detail TEXT, trace TEXT, ts REAL
);
CREATE INDEX IF NOT EXISTS idx_cases_run ON case_results(run_id);
"""


def _conn() -> sqlite3.Connection:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    c = sqlite3.connect(DB_PATH, check_same_thread=False)
    c.row_factory = sqlite3.Row
    return c


_db: sqlite3.Connection | None = None


def db() -> sqlite3.Connection:
    global _db
    if _db is None:
        _db = _conn()
        _db.executescript(SCHEMA)
        _db.commit()
    return _db


def q(sql: str, args=(), one=False):
    with _lock:
        cur = db().execute(sql, args)
        rows = [dict(r) for r in cur.fetchall()]
        db().commit()
        if one:
            return rows[0] if rows else None
        return rows


def execute(sql: str, args=()) -> int:
    with _lock:
        cur = db().execute(sql, args)
        db().commit()
        return cur.lastrowid


# ---- nodes ---------------------------------------------------------------

def list_nodes():
    return q("SELECT * FROM nodes ORDER BY name COLLATE NOCASE, id")


def add_node(name: str, address: str, location: str = "", notes: str = "") -> int:
    return execute("INSERT INTO nodes(name, address, location, notes) VALUES (?,?,?,?) "
                   "ON CONFLICT(address) DO UPDATE SET name=excluded.name, location=excluded.location, "
                   "notes=excluded.notes", (name, address, location, notes))


def update_node(node_id: int, name: str, address: str, location: str, notes: str):
    execute("UPDATE nodes SET name=?, address=?, location=?, notes=? WHERE id=?",
            (name, address, location, notes, node_id))


def delete_node(node_id: int):
    execute("DELETE FROM nodes WHERE id=?", (node_id,))


def get_nodes(ids: list[int]):
    if not ids:
        return []
    marks = ",".join("?" * len(ids))
    return q(f"SELECT * FROM nodes WHERE id IN ({marks}) ORDER BY name COLLATE NOCASE", ids)


# ---- runs ----------------------------------------------------------------

def create_run(operator, notes, profile_name, profile_yaml, node_ids) -> int:
    return execute("INSERT INTO runs(started, status, operator, notes, profile_name, profile_yaml, node_ids)"
                   " VALUES (?,?,?,?,?,?,?)",
                   (time.time(), "running", operator, notes, profile_name, profile_yaml,
                    json.dumps(node_ids)))


def finish_run(run_id: int, status: str, summary: dict):
    execute("UPDATE runs SET finished=?, status=?, summary=? WHERE id=?",
            (time.time(), status, json.dumps(summary), run_id))


def add_result(run_id, node, step, item, status, expected="", actual="", message=""):
    execute("INSERT INTO results(run_id, node_id, node_name, address, step, item, status, expected,"
            " actual, message, ts) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
            (run_id, node["id"], node["name"], node["address"], step, item, status,
             str(expected), str(actual), message, time.time()))


def list_runs(limit=100):
    rows = q("SELECT id, started, finished, status, operator, notes, profile_name, node_ids, summary "
             "FROM runs ORDER BY id DESC LIMIT ?", (limit,))
    for r in rows:
        r["node_ids"] = json.loads(r["node_ids"] or "[]")
        r["summary"] = json.loads(r["summary"] or "{}")
    return rows


def get_run(run_id: int):
    r = q("SELECT * FROM runs WHERE id=?", (run_id,), one=True)
    if r:
        r["node_ids"] = json.loads(r["node_ids"] or "[]")
        r["summary"] = json.loads(r["summary"] or "{}")
    return r


def get_results(run_id: int, only_problems=False):
    sql = "SELECT * FROM results WHERE run_id=?"
    if only_problems:
        sql += " AND status IN ('FAIL','WARN')"
    return q(sql + " ORDER BY node_name COLLATE NOCASE, id", (run_id,))


def mark_interrupted_runs():
    execute("UPDATE runs SET status='interrupted', finished=? WHERE status='running'", (time.time(),))


# ---- test cases (burn-in) ---------------------------------------------------------

def add_case(run_id, node, cycle, idx, name, status, detail: dict, trace: dict) -> int:
    return execute("INSERT INTO case_results(run_id, node_id, node_name, address, cycle, idx, name, status,"
                   " detail, trace, ts) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                   (run_id, node["id"], node["name"], node["address"], cycle, idx, name, status,
                    json.dumps(detail), json.dumps(trace), time.time()))


def get_cases(run_id: int, with_trace=False, case_id=None):
    cols = "id, run_id, node_id, node_name, address, cycle, idx, name, status, detail, ts" + (", trace" if with_trace else "")
    sql = f"SELECT {cols} FROM case_results WHERE run_id=?"
    args = [run_id]
    if case_id is not None:
        sql += " AND id=?"
        args.append(case_id)
    rows = q(sql + " ORDER BY node_name COLLATE NOCASE, node_id, cycle, idx", args)
    for r in rows:
        r["detail"] = json.loads(r["detail"] or "{}")
        if with_trace:
            r["trace"] = json.loads(r["trace"] or "{}")
    return rows
