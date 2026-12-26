"""Persistent scoped memory (global / project / pinned) with thread-safe SQLite."""
from __future__ import annotations

import hashlib
import re
import sqlite3
import threading
import time
from typing import Any, Optional

VALID_SCOPES = ("global", "project")  # kept for backwards compat; any string scope is accepted

# Auto-capture is deliberately conservative: only explicit "remember ..." and
# first-person identity facts, never free-form guesses, and never secrets.
_SECRET_RE = re.compile(
    r"(api[_-]?key|secret|passw|password|passwd|private key|-----begin|bearer\s+[a-z0-9._-]{16,}"
    r"|sk-[a-z0-9]{16,}|ghp_[a-z0-9]{20,}|akia[0-9a-z]{16}|xox[baprs]-)",
    re.I,
)
_PII_RE = re.compile(
    r"([\w.+-]+@[\w-]+\.[\w.-]+)"          # email
    r"|(\+?\d[\d\s().-]{7,}\d)"             # phone-like
    r"|(\b[a-z]{2}\d{2}[a-z0-9]{11,30}\b)"  # IBAN-like
    r"|(\b\d{3}-\d{2}-\d{4}\b)",            # SSN-like
    re.I,
)
_REMEMBER_RE = re.compile(r"^\s*(?:please\s+)?remember\s+(?:that\s+)?(.{3,240})$", re.I | re.S)
_MEMORY_STOPWORDS = {
    "the", "and", "for", "are", "you", "your", "what", "who", "how", "why", "when", "where",
    "does", "did", "can", "could", "would", "should", "about", "with", "this", "that", "there",
    "here", "have", "has", "was", "were", "from", "into", "not", "but", "all", "any", "one",
    "please", "tell", "give", "make", "know", "want", "need", "like", "just", "also", "them",
}
# Questions that imply "speak about me", used only when no fact matches directly.
_USER_CUE = re.compile(r"\b(i|me|my|mine|myself|name|remember|saved|save|prefer|preference|profile)\b", re.I)

NAME_RE = re.compile(r"^\s*(?:my|the user'?s?)\s+name\s+is\s+([A-Za-z][\w .'-]{0,60})$", re.I)
_CALL_ME_RE = re.compile(r"^\s*(?:please\s+)?call me\s+([A-Za-z][\w .'-]{0,60})$", re.I)
# "I'm Milad" — only a capitalized name (optionally two words) qualifies, so
# "I'm working on X" can never be mistaken for a name.
_IM_NAME_RE = re.compile(r"^\s*(?:[Ii]'m|[Ii] am|im)\s+([A-Z][a-zA-Z.'-]{1,30}(?:\s+[A-Z][a-zA-Z.'-]{1,30})?)\s*\.?\s*$")
_AGE_RE = re.compile(r"^\s*(?:[Ii]'m|[Ii] am|im)\s+(\d{1,3})(?:\s+years?\s+old)?\s*\.?\s*$")


def resolve_memory_scope(requested: Optional[str], project_scope: Optional[str]) -> str:
    """Map the client's auto-capture preference to a concrete scope.

    ``global`` stays global; ``project`` uses the chat's own project (falling
    back to global); any other non-empty string is taken as a named scope;
    missing values keep the historical behaviour for plain API clients.
    """
    req = (requested or "").strip()
    if req.lower() == "global":
        return "global"
    if req.lower() == "project":
        return (project_scope or "").strip().lower() or "global"
    if req:
        return req.lower()
    return (project_scope or "").strip().lower() or "global"
# Narrow, explicit self-recall questions. These are answered from the store
# instead of being generated, so a small model cannot invent a name.
_RECALL_RE = re.compile(
    r"^\s*(?:hey[, ]+)?(?:do you (?:know|remember) )?(?:what(?:'s| is) my name|who am i|"
    r"what do you (?:know|remember) about me)\s*[?.!]*\s*$"
    r"|^\s*(?:did you (?:save|remember)(?: this| that| it| me)?|you saved (?:this|that|it))\s*[?.!]*\s*$",
    re.I,
)


def clean_name_value(raw: Any) -> str:
    """Reduce a stored name to the name itself.

    Legacy rows contained whole clauses ("Alex and I prefer concise answers"),
    which a 1.5B model then repeated as the user's name. Only a short personal
    name survives; anything else returns ``""`` and is ignored.
    """
    text = str(raw or "").strip()
    text = re.sub(r"^(?:the user'?s? name is|my name is|name is|call me|i'?m|i am)\s+", "", text, flags=re.I)
    text = text.split("\n")[0]
    text = re.split(r"[,;]|\band\b|\bbut\b|\bwho\b|\bthat\b", text, maxsplit=1, flags=re.I)[0]
    text = text.strip(" .'\"“”")
    if not text or len(text) > 60:
        return ""
    words = text.split()
    if not 1 <= len(words) <= 4:
        return ""
    if not re.fullmatch(r"[A-Za-z][\w.'-]*(?:\s+[A-Za-z][\w.'-]*){0,3}", text):
        return ""
    banned = {"the", "user", "name", "is", "and", "who", "that", "i", "my", "a", "an"}
    if {w.lower().strip(".") for w in words} & banned:
        return ""
    return " ".join(w[:1].upper() + w[1:] if w.islower() else w for w in words)



def _memory_sentence(item: dict[str, Any]) -> str:
    value = str(item.get("value", "")).strip().rstrip(".")
    key = str(item.get("key", "")).strip().lower().replace("_", "-")
    if not value:
        return ""
    if value.lower().startswith("the user"):
        return value + "."
    if key in ("name", "user-name", "preferred-name"):
        return f"The user's name is {value}."
    if key in ("location", "city", "timezone"):
        return f"The user's {key} is {value}."
    if key.startswith("preference") or key in ("tone", "style"):
        return f"The user prefers {value}."
    pretty = key.replace("-", " ").strip() or "note"
    return f"The user's {pretty} is {value}."


def is_safe_memory_text(text: str) -> bool:
    """Reject secrets and personal identifiers before they reach the DB or prompt."""
    t = (text or "").strip()
    if not t or len(t) > 300:
        return False
    if _SECRET_RE.search(t) or _PII_RE.search(t):
        return False
    return True


def _second_person(sentence: str) -> str:
    """'The user prefers X.' -> 'you prefer X.' for direct recall answers."""
    text = (sentence or "").rstrip(".")
    pairs = (
        ("The user prefers", "you prefer"), ("The user works", "you work"),
        ("The user lives", "you live"), ("The user loves", "you love"),
        ("The user hates", "you hate"), ("The user has", "you have"),
        ("The user uses", "you use"), ("The user is", "you are"),
        ("the user prefers", "you prefer"), ("the user is", "you are"),
        ("the user lives", "you live"), ("the user works", "you work"),
        ("the user loves", "you love"), ("the user hates", "you hate"),
        ("the user has", "you have"), ("the user uses", "you use"),
    )
    for src, dst in pairs:
        if text.startswith(src):
            return dst + text[len(src):]
    if text.startswith("The user"):
        return "you" + text[len("The user"):]
    if text.startswith("the user"):
        return "you" + text[len("the user"):]
    return text


def _third_person(clause: str) -> str:
    c = clause.strip().rstrip(".")
    c = re.sub(r"^(?:my|mine)\b", "the user's", c, flags=re.I)
    c = re.sub(r"^i'?m\b", "the user is", c, flags=re.I)
    c = re.sub(r"^i\s+am\b", "the user is", c, flags=re.I)
    c = re.sub(r"^i\s+have\b", "the user has", c, flags=re.I)
    c = re.sub(r"^i\s+prefer\b", "the user prefers", c, flags=re.I)
    c = re.sub(r"^i\s+use\b", "the user uses", c, flags=re.I)
    c = re.sub(r"^i\s+like\b", "the user likes", c, flags=re.I)
    c = re.sub(r"^i\s+love\b", "the user loves", c, flags=re.I)
    c = re.sub(r"^i\s+hate\b", "the user hates", c, flags=re.I)
    c = re.sub(r"^i'?m\s+working\b", "the user is working", c, flags=re.I)
    c = re.sub(r"^i\s+am\s+working\b", "the user is working", c, flags=re.I)
    c = re.sub(r"^i\s+work\b", "the user works", c, flags=re.I)
    c = re.sub(r"^i\s+live\b", "the user lives", c, flags=re.I)
    c = re.sub(r"^i\b", "the user", c, flags=re.I)
    return c.strip()


_FILLER_RE = re.compile(r"^\s*(?:actually|please|so|and|well|hey)[,\s]+", re.I)
_PREFER_RE = re.compile(r"^i\s+(?:really\s+)?(prefer|like|love|hate)\s+(.+)$", re.I)
_USE_RE = re.compile(r"^i\s+(?:really\s+)?use\s+(.+)$", re.I)
_WORK_RE = re.compile(r"^(?:i\s+(?:work|am\s+working)|i'?m\s+working)\s+(?:as\s+|at\s+|on\s+)?(.+)$", re.I)
_OCCUPATION_RE = re.compile(r"^(?:i'?m|i\s+am)\s+(?:a|an)\s+(.+)$", re.I)
_LIVE_RE = re.compile(r"^i\s+(?:live|am\s+based)\s+in\s+(.+)$", re.I)
_HAVE_RE = re.compile(r"^i\s+have\s+(.+)$", re.I)
_CLAUSE_SPLIT_RE = re.compile(r"(?<=[.!?])\s+|;\s*|,\s+(?:and\s+)?(?=(?:i\s|my\s))|\s+and\s+(?=(?:i\s|my\s))", re.I)


def _strip_fillers(clause: str) -> str:
    c = clause.strip()
    for _ in range(3):
        nc = _FILLER_RE.sub("", c, count=1).strip()
        if nc == c:
            break
        c = nc
    return c


def _generic_clause_intent(clause: str) -> Optional[dict[str, str]]:
    """Key inference for a 'remember that ...' clause (existing behaviour)."""
    if not is_safe_memory_text(clause):
        return None
    value = _third_person(clause)
    words = re.findall(r"[a-z0-9']+", clause.lower())
    if any(w in ("prefer", "prefers", "like", "likes", "love", "loves", "preference") for w in words[:6]):
        key = "preference"
    elif any(w in ("work", "works", "working", "job") for w in words[:6]):
        key = "work"
    elif any(w in ("live", "lives", "based") for w in words[:6]):
        key = "location"
    else:
        key = "-".join(words[:4]) or "note"
    return {"key": key[:60], "value": value[:240]}


def _extract_clause(clause: str) -> Optional[dict[str, str]]:
    c = _strip_fillers(clause)
    if not c:
        return None
    am = _AGE_RE.match(c)
    if am:
        return {"key": "age", "value": f"the user is {am.group(1)} years old"}
    m = NAME_RE.match(c) or _CALL_ME_RE.match(c) or _IM_NAME_RE.match(c)
    if m:
        name = clean_name_value(m.group(1))
        return {"key": "name", "value": f"The user's name is {name}."} if name else None
    m = _REMEMBER_RE.match(c)
    if m:
        return _generic_clause_intent(m.group(1).strip())
    if _PREFER_RE.match(c):
        return _generic_clause_intent(c)
    m = _USE_RE.match(c)
    if m and is_safe_memory_text(c):
        return {"key": "tools", "value": _third_person(c)[:240]}
    if _WORK_RE.match(c) or _OCCUPATION_RE.match(c):
        got = _generic_clause_intent(c)
        if got:
            got["key"] = "work"
        return got
    if _LIVE_RE.match(c):
        got = _generic_clause_intent(c)
        if got:
            got["key"] = "location"
        return got
    if _HAVE_RE.match(c):
        return _generic_clause_intent(c)
    return None


def extract_memory_intents(text: str) -> list[dict[str, str]]:
    """Extract every explicit, safe fact from a message (up to three).

    Conservative by design: only named facts, preferences, work, location,
    tools, and 'remember that ...' statements — never free-form guesses.
    """
    raw = (text or "").strip()
    if not raw or len(raw) > 600:
        return []
    out: list[dict[str, str]] = []
    seen: set[str] = set()
    for clause in _CLAUSE_SPLIT_RE.split(raw):
        intent = _extract_clause(clause)
        if intent and intent["key"] not in seen:
            seen.add(intent["key"])
            out.append(intent)
        if len(out) >= 3:
            break
    return out


def extract_memory_intent(text: str) -> Optional[dict[str, str]]:
    """Backward-compatible single-fact extraction (first intent)."""
    items = extract_memory_intents(text)
    return items[0] if items else None


_SCHEMA = """
CREATE TABLE IF NOT EXISTS memories (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    scope TEXT NOT NULL DEFAULT 'global',
    key TEXT NOT NULL,
    value TEXT NOT NULL,
    pinned INTEGER NOT NULL DEFAULT 0,
    enabled INTEGER NOT NULL DEFAULT 1,
    updated_at REAL NOT NULL,
    UNIQUE(scope, key)
)
"""


class MemoryStore:
    """Thread-safe memory store. Scopes: ``global``, ``project`` (+ ``pinned`` flag)."""

    def __init__(self, db_path: str = ":memory:") -> None:
        self._lock = threading.RLock()
        self._conn = sqlite3.connect(db_path, check_same_thread=False, timeout=10.0)
        self._conn.execute("PRAGMA journal_mode=WAL")
        self._conn.execute("PRAGMA synchronous=NORMAL")
        self._conn.execute("PRAGMA busy_timeout=5000")
        with self._lock:
            self._conn.execute(_SCHEMA)
            self._conn.commit()
        self._migrate()

    @staticmethod
    def _norm_scope(scope: str) -> str:
        return (scope or "global").strip().lower()

    @staticmethod
    def _norm_key(key: str) -> str:
        return (key or "").strip().lower().replace("_", "-")

    @staticmethod
    def _is_name_key(key: str) -> bool:
        return MemoryStore._norm_key(key) in ("name", "user-name", "preferred-name", "display-name")

    def _migrate(self) -> None:
        """Normalize legacy rows so scopes and names cannot split in two.

        Early builds stored ``Global`` and ``global`` separately and could keep
        several ``name`` rows ("Alex", "Taylor", "Milad") at once. Duplicate
        scopes are merged (newest wins) and only one canonical name survives.
        """
        with self._lock:
            rows = self._conn.execute(
                "SELECT id, scope, key, value, pinned, updated_at FROM memories ORDER BY updated_at DESC, id DESC"
            ).fetchall()
            groups: dict[tuple[str, str], list[tuple[int, int]]] = {}
            for mid, scope, key, value, pinned, updated in rows:
                raw_scope = (scope or "").strip()
                ns, nk = self._norm_scope(scope), self._norm_key(key)
                if raw_scope and raw_scope.lower() != "global":
                    # Keep named project scopes distinct, just lowercased.
                    ns = raw_scope.lower()
                groups.setdefault((ns, nk), []).append((mid, 1 if pinned else 0))
            # Delete duplicates first so renaming a kept row cannot collide with
            # a row that still holds the normalized scope/key.
            for (ns, nk), members in groups.items():
                keep_id, keep_pinned = members[0]
                for mid, pinned in members[1:]:
                    self._conn.execute("DELETE FROM memories WHERE id = ?", (mid,))
                    if pinned:
                        self._conn.execute("UPDATE memories SET pinned = 1 WHERE id = ?", (keep_id,))
                self._conn.execute("UPDATE memories SET scope = ?, key = ? WHERE id = ?", (ns, nk, keep_id))

            # One canonical name. The global name is the person's name and wins
            # over legacy project-scoped copies; within global, newest wins.
            names = self._conn.execute(
                "SELECT id, value FROM memories WHERE LOWER(REPLACE(key, '_', '-')) IN ('name', 'user-name', 'preferred-name', 'display-name') "
                "ORDER BY CASE WHEN scope = 'global' THEN 0 ELSE 1 END, updated_at DESC, id DESC"
            ).fetchall()
            if names:
                keep_id, keep_value = names[0]
                for mid, _ in names[1:]:
                    self._conn.execute("DELETE FROM memories WHERE id = ?", (mid,))
                cleaned = clean_name_value(keep_value)
                if cleaned:
                    self._conn.execute(
                        "UPDATE memories SET scope = 'global', key = 'name', value = ? WHERE id = ?",
                        (f"The user's name is {cleaned}.", keep_id),
                    )
                else:
                    self._conn.execute("DELETE FROM memories WHERE id = ?", (keep_id,))
            self._conn.commit()

    def upsert(self, key: str, value: str, scope: str = "global", pinned: bool = False) -> int:
        now = time.time()
        ck, cv, cs = self._norm_key(key), value.strip(), self._norm_scope(scope)
        if not ck or not cv:
            raise ValueError("key and value must be non-empty")
        if self._is_name_key(ck):
            cleaned = clean_name_value(cv)
            if not cleaned:
                raise ValueError("name value is not a usable name")
            cv = f"The user's name is {cleaned}."
            ck = "name"
            # A person has one name: replace every older copy rather than
            # keeping a stale name in another scope.
            with self._lock:
                self._conn.execute(
                    "DELETE FROM memories WHERE LOWER(REPLACE(key, '_', '-')) IN ('name', 'user-name', 'preferred-name', 'display-name') AND NOT (scope = 'global' AND key = 'name')"
                )
                self._conn.execute(
                    """INSERT INTO memories (scope, key, value, pinned, enabled, updated_at) VALUES ('global', 'name', ?, ?, 1, ?)
                       ON CONFLICT(scope, key) DO UPDATE SET value=excluded.value, pinned=MAX(memories.pinned, excluded.pinned), enabled=1, updated_at=excluded.updated_at""",
                    (cv, 1 if pinned else 0, now),
                )
                self._conn.commit()
                row = self._conn.execute("SELECT id FROM memories WHERE scope = 'global' AND key = 'name'").fetchone()
                return int(row[0])
        with self._lock:
            self._conn.execute(
                """INSERT INTO memories (scope, key, value, pinned, enabled, updated_at) VALUES (?, ?, ?, ?, 1, ?)
                   ON CONFLICT(scope, key) DO UPDATE SET value=excluded.value, pinned=excluded.pinned, enabled=1, updated_at=excluded.updated_at""",
                (cs, ck, cv, 1 if pinned else 0, now),
            )
            self._conn.commit()
            row = self._conn.execute("SELECT id FROM memories WHERE scope = ? AND key = ?", (cs, ck)).fetchone()
            return int(row[0])

    def list_memories(self, scope: Optional[str] = None, enabled_only: bool = False, query: str = "", pinned_only: bool = False) -> list[dict[str, Any]]:
        sql, params = "SELECT id, scope, key, value, pinned, enabled, updated_at FROM memories WHERE 1=1", []
        if scope:
            sql += " AND scope = ?"
            params.append(self._norm_scope(scope))
        if enabled_only:
            sql += " AND enabled = 1"
        if pinned_only:
            sql += " AND pinned = 1"
        if query.strip():
            like = f"%{query.strip().lower()}%"
            sql += " AND (LOWER(key) LIKE ? OR LOWER(value) LIKE ?)"
            params.extend([like, like])
        sql += " ORDER BY pinned DESC, updated_at DESC"
        with self._lock:
            rows = self._conn.execute(sql, params).fetchall()
        return [{"id": r[0], "scope": r[1], "key": r[2], "value": r[3], "pinned": bool(r[4]), "enabled": bool(r[5]), "updated_at": r[6]} for r in rows]

    def update(self, memory_id: int, value: Optional[str] = None, pinned: Optional[bool] = None, enabled: Optional[bool] = None) -> bool:
        with self._lock:
            row = self._conn.execute("SELECT id FROM memories WHERE id = ?", (memory_id,)).fetchone()
            if not row:
                return False
            if value is not None:
                self._conn.execute("UPDATE memories SET value = ?, updated_at = ? WHERE id = ?", (value.strip(), time.time(), memory_id))
            if pinned is not None:
                self._conn.execute("UPDATE memories SET pinned = ? WHERE id = ?", (1 if pinned else 0, memory_id))
            if enabled is not None:
                self._conn.execute("UPDATE memories SET enabled = ? WHERE id = ?", (1 if enabled else 0, memory_id))
            self._conn.commit()
            return True

    def toggle(self, memory_id: int, enabled: bool) -> bool:
        return self.update(memory_id, enabled=enabled)

    def delete(self, memory_id: int) -> bool:
        with self._lock:
            cur = self._conn.execute("DELETE FROM memories WHERE id = ?", (memory_id,))
            self._conn.commit()
            return cur.rowcount > 0

    @staticmethod
    def _norm_project_scope(project_scope: Optional[str]) -> Optional[str]:
        return (project_scope or "").strip().lower() or None

    def _visible_memories(self, project_scope: Optional[str] = None) -> list[dict[str, Any]]:
        """Enabled global rows plus the current project, with the project value winning per key."""
        project = self._norm_project_scope(project_scope)
        best: dict[str, dict[str, Any]] = {}
        for it in self.list_memories(enabled_only=True):
            scope = self._norm_scope(it["scope"])
            if scope != "global" and scope != project:
                continue
            key = self._norm_key(it["key"])
            cur = best.get(key)
            if cur is None or (scope == project and self._norm_scope(cur["scope"]) != project):
                best[key] = it
        return list(best.values())

    def canonical_name(self, project_scope: Optional[str] = None) -> Optional[str]:
        """The single remembered name, project override first."""
        rows = self.list_memories(enabled_only=True)
        project = self._norm_project_scope(project_scope)
        scopes = [project] if project else []
        ordered: list[dict[str, Any]] = []
        for scope in scopes:
            ordered.extend(r for r in rows if self._norm_scope(r["scope"]) == scope)
        ordered.extend(r for r in rows if self._norm_scope(r["scope"]) == "global")
        for it in ordered:
            if self._is_name_key(it["key"]):
                name = clean_name_value(it["value"])
                if name:
                    return name
        return None

    def recall_answer(self, query: str, project_scope: Optional[str] = None) -> Optional[str]:
        """Answer explicit self-recall questions from storage, not generation.

        This is the one place where a 1.5B model reliably invents facts, so
        stored facts are returned verbatim instead of being paraphrased.
        """
        q = (query or "").strip()
        if not q or len(q) > 140 or not _RECALL_RE.match(q):
            return None
        name = self.canonical_name(project_scope)
        if re.search(r"\bwhat do you (?:know|remember) about me\b", q, re.I) or re.search(r"\b(did you (?:save|remember)|you saved)\b", q, re.I):
            facts: list[str] = []
            if name:
                facts.append(f"your name is {name}")
            for it in self._visible_memories(project_scope):
                if self._is_name_key(it["key"]):
                    continue
                sentence = _memory_sentence(it)
                if sentence:
                    facts.append(_second_person(sentence))
                if len(facts) >= 4:
                    break
            facts = list(dict.fromkeys(facts))[:4]
            if not facts:
                return None
            return "Here's what I know: " + "; ".join(facts) + "."
        if not name:
            return None
        return f"You're {name}."


    def render_system_block(self, max_items: int = 4, project_scope: Optional[str] = None, query: str = "") -> str:
        """Only the memories that matter for this turn, pinned first.

        A tiny model treats an unrelated fact list as the thing to talk about,
        so facts are gated on the newest user message. Rendered as sentences,
        not a bullet list, because a bare list at the end of a system prompt
        reads like the start of the reply.
        """
        # De-duplicate the same key across scopes: the project value wins, then
        # the newest (list order is pinned-first, then updated_at DESC).
        candidates = self._visible_memories(project_scope)

        q = (query or "").strip().lower()
        terms = [t for t in re.findall(r"[a-z0-9']{3,}", q) if t not in _MEMORY_STOPWORDS]

        def matches(it: dict[str, Any]) -> bool:
            hay = f"{it['key']} {it['value']}".lower()
            return any(t in hay for t in terms)

        chosen = [it for it in candidates if it["pinned"] or (terms and matches(it))]
        if not chosen and _USER_CUE.search(q):
            chosen = candidates[:2]
        chosen = chosen[:max_items]
        if not chosen:
            return ""
        facts = " ".join(_memory_sentence(i) for i in chosen)
        return (
            "Facts about the user, for context only (they describe the user, never you): " + facts +
            " Address the user as 'you' and never speak as them, adopt their name, or recite this list."
        )

    def digest(self, project_scope: Optional[str] = None, query: str = "") -> str:
        b = self.render_system_block(project_scope=project_scope, query=query)
        return hashlib.sha256(b.encode("utf-8")).hexdigest()[:12] if b else "none"

    def close(self) -> None:
        with self._lock:
            self._conn.close()
