"""Normalized prompt cache with sub-2ms lookups and thread-safe SQLite access.

Lookup cost is O(1) on a SHA-256 primary key over the normalized last-N
messages, so a hit costs one indexed SELECT regardless of cache size.
``tokens_saved`` accounting: every stored entry carries the estimated token
cost of prompt+reply; each subsequent hit reports exactly that amount, and
``stats()`` aggregates ``tokens_saved * (hit_count - 1)`` so the numbers always
reconcile.
"""
from __future__ import annotations

import hashlib
import re
import sqlite3
import threading
import time
from dataclasses import dataclass
from typing import Any, Optional

_SCHEMA = """
CREATE TABLE IF NOT EXISTS prompt_cache (
    cache_key TEXT PRIMARY KEY,
    model TEXT NOT NULL,
    prompt_preview TEXT NOT NULL,
    reply TEXT NOT NULL,
    reasoning TEXT NOT NULL DEFAULT '',
    tokens_saved INTEGER NOT NULL,
    hit_count INTEGER NOT NULL DEFAULT 1,
    created_at REAL NOT NULL,
    last_hit_at REAL NOT NULL
)
"""


# Generic refusals must never be cached: one bad generation would otherwise
# replay instantly on every repeat of the prompt (this is how a single
# "I don't know how to help you with that." poisoned a whole chat).
_BAD_REPLY_RE = re.compile(
    r"(don'?t|do not)\s+know\s+how\s+to\s+(?:help|create|build|do)\b|can'?t\s+help\s+(?:you\s+)?with\s+(?:that|this)",
    re.I,
)


def _is_bad_reply(reply: str) -> bool:
    return bool(reply and _BAD_REPLY_RE.search(reply))


@dataclass(frozen=True)
class CacheHit:
    reply: str
    reasoning: str
    tokens_saved: int
    hit_count: int


class PromptCache:
    """Thread-safe prompt cache. Pass ``db_path=':memory:'`` for ephemeral use."""

    def __init__(self, db_path: str = ":memory:", ttl_seconds: int = 86400 * 7) -> None:
        self.ttl_seconds = ttl_seconds
        self._lock = threading.RLock()
        self._conn = sqlite3.connect(db_path, check_same_thread=False, timeout=10.0)
        self._conn.execute("PRAGMA journal_mode=WAL")
        self._conn.execute("PRAGMA synchronous=NORMAL")
        self._conn.execute("PRAGMA busy_timeout=5000")
        with self._lock:
            self._conn.execute(_SCHEMA)
            self._conn.commit()
            self._purge_bad_replies()

    def _purge_bad_replies(self) -> None:
        """Drop any previously cached generic refusals (poisoned entries)."""
        try:
            rows = self._conn.execute("SELECT cache_key, reply FROM prompt_cache").fetchall()
        except sqlite3.Error:
            return
        bad = [key for key, reply in rows if _is_bad_reply(reply or "")]
        if bad:
            self._conn.executemany("DELETE FROM prompt_cache WHERE cache_key = ?", [(k,) for k in bad])
            self._conn.commit()

    @staticmethod
    def _normalize(messages: list[dict[str, Any]]) -> list[dict[str, str]]:
        out = []
        for m in messages:
            content = m.get("content", "")
            if isinstance(content, list):  # multimodal content parts -> text only
                content = " ".join(str(p.get("text", "")) for p in content if isinstance(p, dict) and p.get("type") == "text")
            out.append({"role": str(m.get("role", "user")), "content": re.sub(r"\s+", " ", str(content).strip().lower())})
        return out

    def make_key(self, model: str, messages: list[dict[str, Any]], temperature: float, memory_digest: str = "", skills_digest: str = "", thinking: str = "auto") -> str:
        norm = self._normalize(messages)
        return hashlib.sha256(f"{model}|{round(temperature, 2)}|{thinking}|{memory_digest}|{skills_digest}|{norm}".encode("utf-8")).hexdigest()

    def get(self, cache_key: str) -> Optional[CacheHit]:
        now = time.time()
        with self._lock:
            row = self._conn.execute(
                "SELECT reply, reasoning, tokens_saved, hit_count, created_at FROM prompt_cache WHERE cache_key = ?", (cache_key,)
            ).fetchone()
            if not row:
                return None
            if _is_bad_reply(row[0] or ""):
                self._conn.execute("DELETE FROM prompt_cache WHERE cache_key = ?", (cache_key,))
                self._conn.commit()
                return None
            if self.ttl_seconds > 0 and (now - row[4]) > self.ttl_seconds:
                self._conn.execute("DELETE FROM prompt_cache WHERE cache_key = ?", (cache_key,))
                self._conn.commit()
                return None
            nh = row[3] + 1
            self._conn.execute("UPDATE prompt_cache SET hit_count = ?, last_hit_at = ? WHERE cache_key = ?", (nh, now, cache_key))
            self._conn.commit()
            return CacheHit(row[0], row[1], row[2], nh)

    def put(self, cache_key: str, model: str, prompt_preview: str, reply: str, reasoning: str = "", tokens_saved: int = 0) -> None:
        if _is_bad_reply(reply or ""):
            return
        now = time.time()
        est = tokens_saved if tokens_saved > 0 else max(12, len((prompt_preview + " " + reply).split()) * 2)
        with self._lock:
            self._conn.execute(
                """INSERT INTO prompt_cache (cache_key, model, prompt_preview, reply, reasoning, tokens_saved, hit_count, created_at, last_hit_at)
                   VALUES (?, ?, ?, ?, ?, ?, 1, ?, ?)
                   ON CONFLICT(cache_key) DO UPDATE SET model=excluded.model, prompt_preview=excluded.prompt_preview,
                       reply=excluded.reply, reasoning=excluded.reasoning, tokens_saved=excluded.tokens_saved,
                       hit_count=1, created_at=excluded.created_at, last_hit_at=excluded.last_hit_at""",
                (cache_key, model, prompt_preview[:120], reply, reasoning, est, now, now),
            )
            self._conn.commit()
            self._prune_if_needed()

    def _prune_if_needed(self, limit: int = 2000) -> None:
        """Bound cache growth: drop the least-recently-used entries over the limit."""
        try:
            (count,) = self._conn.execute("SELECT COUNT(*) FROM prompt_cache").fetchone()
            if count > limit:
                self._conn.execute(
                    "DELETE FROM prompt_cache WHERE cache_key IN "
                    "(SELECT cache_key FROM prompt_cache ORDER BY last_hit_at ASC LIMIT ?)",
                    (count - limit + 100,))
                self._conn.commit()
        except sqlite3.Error:
            pass

    def stats(self) -> dict[str, Any]:
        with self._lock:
            e, h, s = self._conn.execute(
                "SELECT COUNT(*), COALESCE(SUM(hit_count - 1), 0), COALESCE(SUM(tokens_saved * (hit_count - 1)), 0) FROM prompt_cache"
            ).fetchone()
        return {"entries": int(e), "cache_hits": int(h), "tokens_saved": int(s)}

    def clear(self) -> int:
        with self._lock:
            cur = self._conn.execute("DELETE FROM prompt_cache")
            self._conn.commit()
            return cur.rowcount

    def close(self) -> None:
        with self._lock:
            self._conn.close()
