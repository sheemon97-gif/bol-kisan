"""Keyword search over the real passages built from the government IPM packages."""

import os

from app.rag import local_search, search


def test_passages_exist_for_both_crops():
    docs, _, _ = local_search._index()
    crops = {r["crop"] for r, *_ in docs}
    assert {"paddy", "wheat"} <= crops and len(docs) > 50


def test_rice_query_returns_rice_passages_only():
    res = local_search.search("blast spots on leaves", "paddy")
    assert res and all(r["source_id"].startswith("niphm-rice-ipm") for r in res)


def test_wheat_rust_query_finds_disease_pages():
    res = local_search.search("yellow rust stripes on leaves", "wheat")
    assert res and "rust" in res[0]["text"].lower()


def test_nonsense_query_returns_nothing_so_bot_escalates():
    assert local_search.search("smartphone loan interest rate", "paddy") == []


def test_router_uses_local_search_without_database(monkeypatch):
    monkeypatch.delenv("DATABASE_URL", raising=False)
    assert search.search("stem borer dead heart", "", "paddy", "Bihar")
    assert os.getenv("DATABASE_URL") is None
