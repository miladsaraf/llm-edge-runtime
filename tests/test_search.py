"""Unit tests for the keyless web-search helpers in skills.py (no network).

These pin the pure logic that keeps junk engine results away from the model:
query cleaning, intent classification, relevance scoring, Bing redirect
unwrapping, and the short-lived result cache.
"""
import base64
import time

import pytest

import llm_edge_runtime.skills as S


@pytest.fixture(autouse=True)
def _clear_search_cache():
    S._SEARCH_CACHE.clear()
    yield
    S._SEARCH_CACHE.clear()


# -- query cleaning ---------------------------------------------------------

def test_clean_search_query_strips_question_stems():
    assert S.clean_search_query("What is the capital of Australia?") == "capital of Australia"
    assert S.clean_search_query("@search What is the capital of Australia?") == "capital of Australia"
    # Pins current behavior: "tell me" is stripped, leaving "about the moon"
    # (PR3 removes the now-leading "about" as a follow-up fix).
    assert S.clean_search_query("Tell me about the moon") == "about the moon"
    assert S.clean_search_query("Keep  spaces   and   punctuation!!") == "Keep spaces and punctuation"


def test_clean_search_query_edges():
    assert S.clean_search_query("") == ""
    assert S.clean_search_query("   ") == ""
    # "won" is not an auxiliary verb in the strip list, so the subject stays.
    assert S.clean_search_query("Who won the 2024 Nobel Prize in Physics").startswith("Who won")
    assert len(S.clean_search_query("x" * 300)) == 180


def test_distinctive_terms():
    assert S._distinctive_terms("capital of Australia") == ["capital", "australia"]
    assert S._distinctive_terms("Python 3.15 release") == ["python", "3.15", "release"]
    # A bare year is kept only when nothing topical remains.
    assert S._distinctive_terms("2026") == ["2026"]
    assert S._distinctive_terms("what is the latest news") == []


# -- intent classification ----------------------------------------------------

def test_query_intent():
    assert S._query_intent("What is the capital of Australia?") == (False, True)
    assert S._query_intent("latest news in open-source AI") == (True, False)
    assert S._query_intent("What's the weather today?") == (True, False)
    # "How tall…" is neither in the definitional head-word list nor time-sensitive.
    assert S._query_intent("How tall is Mount Everest?") == (False, False)


def test_needs_auto_search():
    assert S.needs_auto_search("What's the weather today?")
    assert not S.needs_auto_search("Write a poem about the sea")
    assert not S.needs_auto_search("")
    assert not S.needs_auto_search("latest news " + "x" * 300)  # over the 300-char cap


# -- relevance scoring ----------------------------------------------------------

def test_matched_terms_word_boundaries():
    # "australia" must not match inside "australian".
    result = {"title": "Australian Capital Territory", "snippet": ""}
    assert S._matched_terms(["capital", "australia"], result) == 1
    result = {"title": "Capital of Australia", "snippet": "Canberra is the capital city"}
    assert S._matched_terms(["capital", "australia"], result) == 2
    assert S._matched_terms(["cat"], {"title": "capital gains tax", "snippet": ""}) == 0


def test_score_result_intent_weighting():
    wiki = {"title": "Canberra", "snippet": "Canberra is the capital of Australia",
            "url": "https://en.wikipedia.org/wiki/Canberra", "source": "wikipedia"}
    # snippet hits 2 + trusted host 2 + wikipedia/definitional 5
    assert S._score_result(["capital", "australia"], wiki, definitional=True) == 9

    news = dict(wiki, source="google-news")
    # Same hits, but news on a non-time-sensitive query is penalized: 2 + 2 - 4
    assert S._score_result(["capital", "australia"], news) == 0

    junk = {"title": "Finance column", "snippet": "markets rally", "url": "https://example.com/x"}
    assert S._score_result(["quantum", "computing"], junk) == 0

    # Title hits weigh 3x.
    titled = {"title": "Python release", "snippet": "", "url": "https://example.com/x"}
    assert S._score_result(["python"], titled) == 3


# -- Bing redirect unwrapping ---------------------------------------------------

def test_bing_target_unwraps_ck_links():
    target = "https://www.capital.com.tr/"
    enc = "a1" + base64.urlsafe_b64encode(target.encode()).decode().rstrip("=")
    href = f"https://www.bing.com/ck/a?u={enc}&amp;ntb=1"
    assert S._bing_target(href) == target


def test_bing_target_passthroughs():
    assert S._bing_target("https://example.com/page?a=1&amp;b=2") == "https://example.com/page?a=1&b=2"
    assert S._bing_target("https://www.bing.com/ck/a?u=https%3A%2F%2Fexample.com%2Fx") == "https://example.com/x"
    garbage = "https://www.bing.com/ck/a?u=a1!!!not-base64!!!"
    assert S._bing_target(garbage) == garbage


# -- result cache -----------------------------------------------------------------

def test_search_cache_hit_miss_and_expiry():
    S._cache_put("k", {"ok": True})
    assert S._cache_get("k") == {"ok": True}
    assert S._cache_get("missing") is None
    # Force-expire the entry: a get must miss and evict it.
    S._SEARCH_CACHE["k"] = (time.monotonic() - 121, {"ok": True})
    assert S._cache_get("k") is None
    assert "k" not in S._SEARCH_CACHE


def test_search_cache_clears_on_overflow():
    for i in range(40):
        S._cache_put(f"k{i}", {"i": i})
    assert len(S._SEARCH_CACHE) <= 34
    assert S._cache_get("k39") == {"i": 39}


# -- search_web over monkeypatched engines ---------------------------------------

def _stub_engines(monkeypatch, **overrides):
    empty = lambda q, n: []  # noqa: E731
    for name in ("_search_google_news", "_search_wikipedia", "_search_bing",
                 "_search_ddg_lite", "_search_ddg_html", "_search_brave"):
        monkeypatch.setattr(S, name, overrides.get(name, empty))


def test_search_web_filters_junk_general_web_hits(monkeypatch):
    junk = [{"title": "Capital gains tax rally", "snippet": "markets capital",
             "url": "https://example.com/finance"}]
    _stub_engines(monkeypatch, _search_bing=lambda q, n: junk)
    out = S.search_web("What is the capital of Australia?", 3)
    # One incidental term ("capital") is not a match for a general-web hit.
    assert out["ok"] is False
    assert out["error"] == "No relevant results found"


def test_search_web_returns_wikipedia_hit_and_caches(monkeypatch):
    calls = []

    def wiki(q, n):
        calls.append(q)
        return [{"title": "Canberra", "snippet": "Canberra is the capital of Australia",
                 "url": "https://en.wikipedia.org/wiki/Canberra", "source": "wikipedia"}]

    _stub_engines(monkeypatch, _search_wikipedia=wiki)
    out = S.search_web("What is the capital of Australia?", 3)
    assert out["ok"] is True
    assert out["engine"] == "wikipedia"
    assert out["results"][0]["title"] == "Canberra"
    assert out["text"].startswith('Web search results for "capital of Australia":')

    again = S.search_web("What is the capital of Australia?", 3)
    assert again == out
    assert len(calls) == 1  # second call served from the 120 s cache


def test_search_web_missing_query():
    out = S.search_web("   ")
    assert out["ok"] is False
    assert out["error"] == "Missing search query"
