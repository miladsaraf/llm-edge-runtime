"""Prompt cache edge cases: multimodal keys, TTL expiry, poisoned rows."""
import sqlite3
import time

from llm_edge_runtime.cache import PromptCache


def test_multimodal_content_normalizes_to_text_key():
    cache = PromptCache()
    try:
        multimodal = [{
            "role": "user",
            "content": [
                {"type": "text", "text": "What is in this image?"},
                {"type": "image_url", "image_url": {"url": "data:image/png;base64,AAAA"}},
                {"type": "text", "text": "Be brief."},
            ],
        }]
        plain = [{"role": "user", "content": "What is in this image? Be brief."}]
        # Non-text parts are dropped and text parts join in order, so a
        # multimodal turn and its plain-text equivalent share one cache key.
        assert cache.make_key("m", multimodal, 0.5) == cache.make_key("m", plain, 0.5)
    finally:
        cache.close()


def test_get_purges_bad_reply_rows(tmp_path):
    db = tmp_path / "cache.db"
    cache = PromptCache(str(db))
    try:
        key = cache.make_key("m", [{"role": "user", "content": "hi"}], 0.0)
        cache.put(key, "m", "hi", "a perfectly good reply")
        assert cache.get(key) is not None

        # Simulate a poisoned row written before the put() guard existed:
        # rewrite the stored reply directly, bypassing PromptCache.put.
        conn = sqlite3.connect(db)
        conn.execute(
            "UPDATE prompt_cache SET reply = ? WHERE cache_key = ?",
            ("I don't know how to help you with that.", key),
        )
        conn.commit()
        conn.close()

        # A bad reply must never be served: get() drops the row instead.
        assert cache.get(key) is None
        assert cache.stats()["entries"] == 0
    finally:
        cache.close()


def test_get_expires_entries_after_ttl(tmp_path):
    db = tmp_path / "cache.db"
    cache = PromptCache(str(db), ttl_seconds=60)
    try:
        key = cache.make_key("m", [{"role": "user", "content": "hi"}], 0.0)
        cache.put(key, "m", "hi", "hello")
        assert cache.get(key) is not None

        conn = sqlite3.connect(db)
        conn.execute(
            "UPDATE prompt_cache SET created_at = ? WHERE cache_key = ?",
            (time.time() - 3600, key),
        )
        conn.commit()
        conn.close()

        assert cache.get(key) is None
        assert cache.stats()["entries"] == 0
    finally:
        cache.close()


def test_put_refreshes_existing_entry_ttl_and_hit_count(tmp_path):
    db = tmp_path / "cache.db"
    cache = PromptCache(str(db), ttl_seconds=60)
    try:
        key = cache.make_key("m", [{"role": "user", "content": "hi"}], 0.0)
        cache.put(key, "m", "hi", "old reply")
        assert cache.get(key) is not None

        conn = sqlite3.connect(db)
        conn.execute(
            "UPDATE prompt_cache SET created_at = ? WHERE cache_key = ?",
            (time.time() - 3600, key),
        )
        conn.commit()
        conn.close()

        # Re-putting a key must refresh its expiry and reset stale hit counts.
        cache.put(key, "m", "hi", "new reply")
        hit = cache.get(key)
        assert hit is not None and hit.reply == "new reply"
        assert hit.hit_count == 2
        assert cache.stats() == {"entries": 1, "cache_hits": 1, "tokens_saved": hit.tokens_saved}
    finally:
        cache.close()


def test_clear_and_close(tmp_path):
    cache = PromptCache(str(tmp_path / "cache.db"))
    for text in ("one", "two"):
        key = cache.make_key("m", [{"role": "user", "content": text}], 0.0)
        cache.put(key, "m", text, f"reply to {text}")
    assert cache.stats()["entries"] == 2
    assert cache.clear() == 2
    assert cache.clear() == 0
    assert cache.stats()["entries"] == 0
    cache.close()
