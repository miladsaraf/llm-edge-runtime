"""Thread-safe chat persistence (SQLite, WAL mode, one RLock around all I/O)."""
from __future__ import annotations

import json
import sqlite3
import threading
import time
import uuid
from typing import Any, Optional

_SCHEMA = """
CREATE TABLE IF NOT EXISTS chats (
    id TEXT PRIMARY KEY,
    title TEXT NOT NULL,
    project TEXT NOT NULL DEFAULT 'Global',
    pinned INTEGER NOT NULL DEFAULT 0,
    created_at REAL NOT NULL,
    updated_at REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS messages (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    chat_id TEXT NOT NULL,
    role TEXT NOT NULL,
    content TEXT NOT NULL,
    reasoning TEXT NOT NULL DEFAULT '',
    cached INTEGER NOT NULL DEFAULT 0,
    ttft_ms REAL NOT NULL DEFAULT 0.0,
    tokens_per_sec REAL NOT NULL DEFAULT 0.0,
    tokens_saved INTEGER NOT NULL DEFAULT 0,
    images TEXT NOT NULL DEFAULT '[]',
    tool_calls TEXT NOT NULL DEFAULT '',
    created_at REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_messages_chat ON messages(chat_id, id);
"""


class ChatStore:
    def __init__(self, db_path: str = ":memory:") -> None:
        self._lock = threading.RLock()
        self.db_path = db_path
        self._conn = sqlite3.connect(db_path, check_same_thread=False, timeout=10.0)
        self._conn.execute("PRAGMA journal_mode=WAL")
        self._conn.execute("PRAGMA synchronous=NORMAL")
        self._conn.execute("PRAGMA busy_timeout=5000")
        self._conn.execute("PRAGMA foreign_keys=ON")
        with self._lock:
            self._conn.executescript(_SCHEMA)
            chat_cols = {row[1] for row in self._conn.execute("PRAGMA table_info(chats)").fetchall()}
            if "pinned" not in chat_cols:  # pinned chats (migration)
                self._conn.execute("ALTER TABLE chats ADD COLUMN pinned INTEGER NOT NULL DEFAULT 0")
            cols = {row[1] for row in self._conn.execute("PRAGMA table_info(messages)").fetchall()}
            if "images" not in cols:  # migrate pre-vision databases in place
                self._conn.execute("ALTER TABLE messages ADD COLUMN images TEXT NOT NULL DEFAULT '[]'")
                cols.add("images")
            if "tool_calls" not in cols:  # persist tool calls (with results) for reload
                self._conn.execute("ALTER TABLE messages ADD COLUMN tool_calls TEXT NOT NULL DEFAULT ''")
            self._conn.commit()

    def create_chat(self, title: str = "New Chat", project: str = "Global") -> str:
        cid = uuid.uuid4().hex[:12]
        now = time.time()
        with self._lock:
            self._conn.execute(
                "INSERT INTO chats (id, title, project, created_at, updated_at) VALUES (?, ?, ?, ?, ?)",
                (cid, title.strip() or "New Chat", project.strip() or "Global", now, now),
            )
            self._conn.commit()
        return cid

    def count_messages(self, chat_id: str) -> int:
        with self._lock:
            row = self._conn.execute("SELECT COUNT(*) FROM messages WHERE chat_id = ?", (chat_id,)).fetchone()
        return int(row[0]) if row else 0

    def prune_empty_chats(self, keep_id: str = "") -> int:
        """Delete placeholder chats that never received a message.

        The UI creates a chat on first send, but abandoned or duplicated "New
        Chat" rows pile up in the sidebar. Keeping at most the active one makes
        the list reflect real conversations.
        """
        with self._lock:
            rows = self._conn.execute(
                "SELECT c.id FROM chats c LEFT JOIN messages m ON m.chat_id = c.id "
                "WHERE LOWER(c.title) IN ('new chat', 'new chat ', '') OR c.title IS NULL "
                "GROUP BY c.id HAVING COUNT(m.id) = 0"
            ).fetchall()
            removed = 0
            for (cid,) in rows:
                if cid and cid != keep_id:
                    self._conn.execute("DELETE FROM chats WHERE id = ?", (cid,))
                    removed += 1
            if removed:
                self._conn.commit()
        return removed

    def list_chats(self, query: str = "", project: str = "") -> list[dict[str, Any]]:
        q, p = query.strip().lower(), project.strip()
        sql = "SELECT DISTINCT c.id, c.title, c.project, c.created_at, c.updated_at, c.pinned FROM chats c LEFT JOIN messages m ON m.chat_id = c.id WHERE 1=1"
        params: list[Any] = []
        if p:
            sql += " AND c.project = ?"
            params.append(p)
        if q:
            like = f"%{q}%"
            sql += " AND (LOWER(c.title) LIKE ? OR LOWER(COALESCE(m.content, '')) LIKE ?)"
            params.extend([like, like])
        sql += " ORDER BY c.pinned DESC, c.updated_at DESC"
        with self._lock:
            rows = self._conn.execute(sql, params).fetchall()
        return [{"id": r[0], "title": r[1], "project": r[2], "created_at": r[3], "updated_at": r[4], "pinned": bool(r[5])} for r in rows]

    def get_chat(self, chat_id: str) -> Optional[dict[str, Any]]:
        with self._lock:
            row = self._conn.execute("SELECT id, title, project, created_at, updated_at, pinned FROM chats WHERE id = ?", (chat_id,)).fetchone()
        return {"id": row[0], "title": row[1], "project": row[2], "created_at": row[3], "updated_at": row[4], "pinned": bool(row[5])} if row else None

    def rename_chat(self, chat_id: str, title: str) -> bool:
        title = title.strip()
        if not title:
            return False
        with self._lock:
            cur = self._conn.execute("UPDATE chats SET title = ?, updated_at = ? WHERE id = ?", (title, time.time(), chat_id))
            self._conn.commit()
            return cur.rowcount > 0

    def set_pinned(self, chat_id: str, pinned: bool) -> bool:
        with self._lock:
            cur = self._conn.execute("UPDATE chats SET pinned = ? WHERE id = ?", (1 if pinned else 0, chat_id))
            self._conn.commit()
            return cur.rowcount > 0

    def rename_project(self, old: str, new: str) -> int:
        new = (new or "").strip()
        if not new:
            return 0
        with self._lock:
            cur = self._conn.execute("UPDATE chats SET project = ? WHERE project = ?", (new, old))
            self._conn.commit()
            return cur.rowcount

    def delete_project(self, name: str) -> int:
        """Move the project's chats back to Global (chats are kept)."""
        with self._lock:
            cur = self._conn.execute("UPDATE chats SET project = 'Global' WHERE project = ?", (name,))
            self._conn.commit()
            return cur.rowcount

    def set_project(self, chat_id: str, project: str) -> bool:
        project = project.strip() or "Global"
        with self._lock:
            cur = self._conn.execute("UPDATE chats SET project = ? WHERE id = ?", (project, chat_id))
            self._conn.commit()
            return cur.rowcount > 0

    def add_message(self, chat_id: str, role: str, content: str, reasoning: str = "", cached: bool = False, ttft_ms: float = 0.0, tokens_per_sec: float = 0.0, tokens_saved: int = 0, images: Optional[list[str]] = None, tool_calls: Optional[list[dict[str, Any]]] = None) -> None:
        now = time.time()
        with self._lock:
            self._conn.execute(
                "INSERT INTO messages (chat_id, role, content, reasoning, cached, ttft_ms, tokens_per_sec, tokens_saved, images, tool_calls, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (chat_id, role, content, reasoning, 1 if cached else 0, ttft_ms, tokens_per_sec, tokens_saved, json.dumps(images or []), json.dumps(tool_calls or []), now),
            )
            self._conn.execute("UPDATE chats SET updated_at = ? WHERE id = ?", (now, chat_id))
            self._conn.commit()

    def get_messages(self, chat_id: str) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT role, content, reasoning, cached, ttft_ms, tokens_per_sec, tokens_saved, images, created_at, tool_calls FROM messages WHERE chat_id = ? ORDER BY id ASC",
                (chat_id,),
            ).fetchall()
        out: list[dict[str, Any]] = []
        for r in rows:
            try:
                images = json.loads(r[7] or "[]")
            except (TypeError, ValueError):
                images = []
            item = {"role": r[0], "content": r[1], "reasoning": r[2], "cached": bool(r[3]), "ttft_ms": r[4], "tokens_per_sec": r[5], "tokens_saved": r[6], "created_at": r[8]}
            if images:
                item["images"] = images
            try:
                calls = json.loads(r[9] or "[]")
            except (TypeError, ValueError, IndexError):
                calls = []
            if calls:
                item["tool_calls"] = calls
            out.append(item)
        return out

    def truncate_after(self, chat_id: str, keep_count: int) -> int:
        """Delete messages from index ``keep_count`` (0-based) onward. Used by edit-and-resend."""
        with self._lock:
            ids = [r[0] for r in self._conn.execute("SELECT id FROM messages WHERE chat_id = ? ORDER BY id ASC", (chat_id,)).fetchall()]
            drop = ids[max(0, int(keep_count)):]
            if drop:
                self._conn.executemany("DELETE FROM messages WHERE id = ?", [(i,) for i in drop])
                self._conn.commit()
            return len(drop)

    def delete_last_message(self, chat_id: str, role: str = "assistant") -> bool:
        with self._lock:
            row = self._conn.execute("SELECT id FROM messages WHERE chat_id = ? AND role = ? ORDER BY id DESC LIMIT 1", (chat_id, role)).fetchone()
            if not row:
                return False
            self._conn.execute("DELETE FROM messages WHERE id = ?", (row[0],))
            self._conn.commit()
            return True

    def delete_chats(self, chat_ids: list[str]) -> int:
        deleted = 0
        for cid in chat_ids or []:
            if self.delete_chat(str(cid)):
                deleted += 1
        return deleted

    def delete_chat(self, chat_id: str) -> bool:
        with self._lock:
            self._conn.execute("DELETE FROM messages WHERE chat_id = ?", (chat_id,))
            cur = self._conn.execute("DELETE FROM chats WHERE id = ?", (chat_id,))
            self._conn.commit()
            return cur.rowcount > 0

    def close(self) -> None:
        with self._lock:
            self._conn.close()
