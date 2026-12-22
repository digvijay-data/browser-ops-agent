"""What the agent remembers between runs: selectors, wording learned from people, finished work and an audit trail."""

from __future__ import annotations

import hashlib
import json
import sqlite3
import threading
from datetime import UTC, datetime
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS selectors(portal TEXT, scope TEXT, concept TEXT, selector TEXT, label TEXT, updated TEXT, PRIMARY KEY(portal, scope, concept));
CREATE TABLE IF NOT EXISTS wording(portal TEXT, concept TEXT, text TEXT, learned TEXT, PRIMARY KEY(portal, concept, text));
CREATE TABLE IF NOT EXISTS ledger(key TEXT PRIMARY KEY, workflow TEXT, status TEXT, reference TEXT, updated TEXT);
CREATE TABLE IF NOT EXISTS audit(seq INTEGER PRIMARY KEY, run TEXT, at TEXT, event TEXT, data TEXT, prev TEXT, hash TEXT);
"""


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="milliseconds")


def _digest(*parts) -> str:
    return hashlib.sha256("\x1f".join(str(p) for p in parts).encode()).hexdigest()


class Memory:
    def __init__(self, path: str | Path = ":memory:"):
        if str(path) != ":memory:":
            Path(path).parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(str(path), check_same_thread=False)
        self.db.executescript(SCHEMA)
        self.lock = threading.RLock()

    # selectors
    def recorded(self, portal: str, scope: str) -> dict[str, dict]:
        with self.lock:
            rows = self.db.execute("SELECT concept, selector, label FROM selectors WHERE portal=? AND scope=?", (portal, scope)).fetchall()
        return {c: {"selector": s, "label": label} for c, s, label in rows}

    def record(self, portal: str, scope: str, concept: str, selector: str, label: str) -> None:
        with self.lock, self.db:
            self.db.execute("INSERT OR REPLACE INTO selectors VALUES(?,?,?,?,?,?)", (portal, scope, concept, selector, label, _now()))

    # wording taught by an operator
    def learned(self, portal: str) -> dict[str, list[str]]:
        out: dict[str, list[str]] = {}
        with self.lock:
            for c, t in self.db.execute("SELECT concept, text FROM wording WHERE portal=?", (portal,)):
                out.setdefault(c, []).append(t)
        return out

    def learn(self, portal: str, concept: str, text: str) -> None:
        with self.lock, self.db:
            self.db.execute("INSERT OR IGNORE INTO wording VALUES(?,?,?,?)", (portal, concept, text, _now()))

    # ledger of submitted work
    def finished(self, key: str) -> dict | None:
        with self.lock:
            row = self.db.execute("SELECT status, reference FROM ledger WHERE key=?", (key,)).fetchone()
        return {"status": row[0], "reference": row[1]} if row else None

    def mark(self, key: str, workflow: str, status: str, reference: str = "") -> None:
        with self.lock, self.db:
            self.db.execute("INSERT OR REPLACE INTO ledger VALUES(?,?,?,?,?)", (key, workflow, status, reference, _now()))

    # audit trail: each row carries the hash of the one before it
    def audit(self, run: str, event: str, data: dict) -> None:
        with self.lock, self.db:
            last = self.db.execute("SELECT hash FROM audit ORDER BY seq DESC LIMIT 1").fetchone()
            prev, at, body = last[0] if last else "", _now(), json.dumps(data, ensure_ascii=False, sort_keys=True, default=str)
            self.db.execute("INSERT INTO audit(run, at, event, data, prev, hash) VALUES(?,?,?,?,?,?)",
                            (run, at, event, body, prev, _digest(prev, run, at, event, body)))

    def audit_rows(self, limit: int = 200) -> list[dict]:
        with self.lock:
            rows = self.db.execute("SELECT seq, run, at, event, data, hash FROM audit ORDER BY seq DESC LIMIT ?", (limit,)).fetchall()
        return [dict(zip(("seq", "run", "at", "event", "data", "hash"), (*r[:4], json.loads(r[4]), r[5]), strict=True)) for r in rows]

    def verify_audit(self) -> int | None:
        """Return the first broken row, or None when the chain is intact."""
        prev = ""
        with self.lock:
            for seq, run, at, event, body, p, h in self.db.execute("SELECT seq, run, at, event, data, prev, hash FROM audit ORDER BY seq"):
                if p != prev or h != _digest(prev, run, at, event, body):
                    return seq
                prev = h
        return None
