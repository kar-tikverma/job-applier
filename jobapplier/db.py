from __future__ import annotations

import sqlite3
from contextlib import contextmanager
from dataclasses import dataclass

from .config import DATA_DIR

DB_PATH = DATA_DIR / "jobs.db"

# status: new -> skipped | queued -> applied | failed
SCHEMA = """
CREATE TABLE IF NOT EXISTS jobs (
    id TEXT PRIMARY KEY,            -- "<ats>:<company>:<job_id>"
    ats TEXT NOT NULL,
    company TEXT NOT NULL,
    title TEXT NOT NULL,
    location TEXT,
    url TEXT NOT NULL,
    description TEXT,
    status TEXT NOT NULL DEFAULT 'new',
    score INTEGER,
    reason TEXT,
    cover_letter TEXT,
    notes TEXT,
    discovered_at TEXT DEFAULT CURRENT_TIMESTAMP,
    applied_at TEXT
);
"""


@dataclass
class Job:
    id: str
    ats: str
    company: str
    title: str
    location: str
    url: str
    description: str


@contextmanager
def conn():
    c = sqlite3.connect(DB_PATH)
    c.row_factory = sqlite3.Row
    c.executescript(SCHEMA)
    try:
        yield c
        c.commit()
    finally:
        c.close()


def insert_new(jobs: list[Job]) -> int:
    added = 0
    with conn() as c:
        for j in jobs:
            # Only the exact ATS job ID is a duplicate. Different requisitions
            # may intentionally share the same company, title and location.
            cur = c.execute(
                "INSERT OR IGNORE INTO jobs (id, ats, company, title, location, url, description) "
                "VALUES (?,?,?,?,?,?,?)",
                (j.id, j.ats, j.company, j.title, j.location, j.url, j.description),
            )
            added += cur.rowcount
    return added


def fetch(status: str, limit: int | None = None, order: str = "discovered_at") -> list[sqlite3.Row]:
    with conn() as c:
        q = f"SELECT * FROM jobs WHERE status=? ORDER BY {order}"
        if limit:
            q += f" LIMIT {int(limit)}"
        return c.execute(q, (status,)).fetchall()


def update(job_id: str, **fields) -> None:
    cols = ", ".join(f"{k}=?" for k in fields)
    with conn() as c:
        c.execute(f"UPDATE jobs SET {cols} WHERE id=?", (*fields.values(), job_id))


def stats() -> dict[str, int]:
    with conn() as c:
        rows = c.execute("SELECT status, COUNT(*) n FROM jobs GROUP BY status").fetchall()
    return {r["status"]: r["n"] for r in rows}
