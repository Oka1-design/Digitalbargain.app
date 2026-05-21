"""
Database & Caching Module — SQLite backend.
Tables: platforms, search_logs, search_cache
"""

import hashlib
import json
import os
import sqlite3
from typing import Optional

DB_PATH = os.path.join(os.path.dirname(__file__), "bargain.db")


def _connect() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def init_db() -> None:
    with _connect() as conn:
        conn.executescript("""
            CREATE TABLE IF NOT EXISTS platforms (
                id         INTEGER PRIMARY KEY AUTOINCREMENT,
                name       TEXT    UNIQUE NOT NULL,
                slug       TEXT    UNIQUE NOT NULL,
                enabled    INTEGER NOT NULL DEFAULT 1,
                created_at TEXT    NOT NULL
            );
            CREATE TABLE IF NOT EXISTS search_logs (
                id                INTEGER PRIMARY KEY AUTOINCREMENT,
                query             TEXT    NOT NULL,
                result_count      INTEGER NOT NULL DEFAULT 0,
                cheapest_price    INTEGER,
                cheapest_platform TEXT,
                user_email        TEXT,
                cached            INTEGER NOT NULL DEFAULT 0,
                created_at        TEXT    NOT NULL
            );
            CREATE TABLE IF NOT EXISTS search_cache (
                cache_key         TEXT PRIMARY KEY,
                query             TEXT NOT NULL,
                results           TEXT NOT NULL,
                result_count      INTEGER NOT NULL DEFAULT 0,
                cheapest_price    INTEGER,
                cheapest_platform TEXT,
                created_at        TEXT NOT NULL,
                expires_at        TEXT NOT NULL
            );
            INSERT OR IGNORE INTO platforms (name, slug, enabled, created_at) VALUES
                ('Jumia Kenya', 'jumia',      1, datetime('now')),
                ('Kilimall',    'kilimall',   1, datetime('now')),
                ('Amazon',      'amazon',     1, datetime('now')),
                ('AliExpress',  'aliexpress', 1, datetime('now'));
        """)


def _cache_key(query: str) -> str:
    return hashlib.md5(query.lower().strip().encode()).hexdigest()


def get_cached(query: str) -> Optional[dict]:
    key = _cache_key(query)
    with _connect() as conn:
        row = conn.execute(
            "SELECT * FROM search_cache WHERE cache_key = ? AND expires_at > datetime('now')",
            (key,),
        ).fetchone()
        if row:
            return {
                "results": json.loads(row["results"]),
                "result_count": row["result_count"],
                "cheapest_price": row["cheapest_price"],
                "cheapest_platform": row["cheapest_platform"],
            }
    return None


def set_cache(query: str, results: list, ttl_minutes: int = 60) -> None:
    key = _cache_key(query)
    cheapest = min(results, key=lambda x: x["price"]) if results else None
    with _connect() as conn:
        conn.execute(
            """INSERT OR REPLACE INTO search_cache
               (cache_key, query, results, result_count, cheapest_price, cheapest_platform,
                created_at, expires_at)
               VALUES (?, ?, ?, ?, ?, ?, datetime('now'),
                       datetime('now', ? || ' minutes'))""",
            (
                key,
                query,
                json.dumps(results),
                len(results),
                cheapest["price"] if cheapest else None,
                cheapest["platform"] if cheapest else None,
                str(ttl_minutes),
            ),
        )


def log_search(
    query: str,
    result_count: int,
    cheapest_price: Optional[int],
    cheapest_platform: Optional[str],
    user_email: Optional[str] = None,
    cached: bool = False,
) -> None:
    with _connect() as conn:
        conn.execute(
            """INSERT INTO search_logs
               (query, result_count, cheapest_price, cheapest_platform,
                user_email, cached, created_at)
               VALUES (?, ?, ?, ?, ?, ?, datetime('now'))""",
            (query, result_count, cheapest_price, cheapest_platform,
             user_email, int(cached)),
        )


def get_search_logs(limit: int = 100) -> list:
    with _connect() as conn:
        rows = conn.execute(
            "SELECT * FROM search_logs ORDER BY created_at DESC LIMIT ?",
            (limit,),
        ).fetchall()
        return [dict(r) for r in rows]


def get_stats() -> dict:
    with _connect() as conn:
        total = conn.execute("SELECT COUNT(*) FROM search_logs").fetchone()[0]
        cached_hits = conn.execute(
            "SELECT COUNT(*) FROM search_logs WHERE cached = 1"
        ).fetchone()[0]
        unique = conn.execute(
            "SELECT COUNT(DISTINCT LOWER(query)) FROM search_logs"
        ).fetchone()[0]
        active = conn.execute(
            "SELECT COUNT(*) FROM platforms WHERE enabled = 1"
        ).fetchone()[0]
        return {
            "total_searches": total,
            "cached_hits": cached_hits,
            "unique_queries": unique,
            "active_platforms": active,
        }


def get_platforms() -> list:
    with _connect() as conn:
        rows = conn.execute("SELECT * FROM platforms ORDER BY name").fetchall()
        return [dict(r) for r in rows]


def toggle_platform(slug: str) -> bool:
    with _connect() as conn:
        row = conn.execute(
            "SELECT enabled FROM platforms WHERE slug = ?", (slug,)
        ).fetchone()
        if not row:
            return False
        conn.execute(
            "UPDATE platforms SET enabled = ? WHERE slug = ?",
            (0 if row["enabled"] else 1, slug),
        )
        return True


def clear_cache() -> int:
    with _connect() as conn:
        cur = conn.execute("DELETE FROM search_cache")
        return cur.rowcount
