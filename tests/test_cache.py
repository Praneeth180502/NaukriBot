"""Unit and integration tests for centralized caching and performance monitoring."""
from __future__ import annotations

import asyncio
import threading
import time
from unittest.mock import AsyncMock, MagicMock, patch

import numpy as np
import pytest

from app.services.cache_manager import CacheManager, normalize_job_url, sha256_text


@pytest.fixture
def temp_cache(tmp_path):
    db_file = tmp_path / "test_cache.db"
    mgr = CacheManager.__new__(CacheManager)
    mgr._initialized = False
    mgr.__init__(db_path=str(db_file))
    yield mgr


def test_cache_set_get_and_ttl_expiration(temp_cache):
    temp_cache.set("job_description", "job-1", b"Python FastAPI role", ttl_seconds=60, content_hash=sha256_text("Python FastAPI role"))
    hit = temp_cache.get("job_description", "job-1")
    assert hit is not None
    assert hit["value"] == b"Python FastAPI role"

    # Expired entry
    temp_cache.set("job_description", "job-expired", b"old", ttl_seconds=1)
    time.sleep(1.1)
    assert temp_cache.get("job_description", "job-expired") is None

    stats = temp_cache.get_stats()
    assert stats["total_hits"] == 1
    assert stats["total_misses"] == 1
    assert stats["hit_rate_pct"] == 50.0


def test_cache_invalidation(temp_cache):
    temp_cache.set("scraping", "k1", b"v1", ttl_seconds=60)
    temp_cache.set("scraping", "k2", b"v2", ttl_seconds=60)
    temp_cache.set("embedding", "e1", b"v3", ttl_seconds=60)

    assert temp_cache.invalidate("scraping", "k1") == 1
    assert temp_cache.get("scraping", "k1") is None
    assert temp_cache.get("scraping", "k2") is not None

    assert temp_cache.invalidate("scraping") == 1
    assert temp_cache.get("embedding", "e1") is not None

    assert temp_cache.invalidate() == 1
    assert temp_cache.get("embedding", "e1") is None


def test_single_flight_prevents_concurrent_duplicate_work(temp_cache):
    calls = 0

    def worker():
        nonlocal calls
        with temp_cache.single_flight("embedding", "same-key"):
            if temp_cache.get("embedding", "same-key") is None:
                calls += 1
                time.sleep(0.05)
                temp_cache.set("embedding", "same-key", b"vec", ttl_seconds=60)

    threads = [threading.Thread(target=worker) for _ in range(5)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    assert calls == 1


def test_url_normalization():
    u1 = "https://www.naukri.com/job-listings-ai-engineer-123/?src=jobsearchDesk&xp=1"
    u2 = "https://www.naukri.com/job-listings-ai-engineer-123"
    assert normalize_job_url(u1) == normalize_job_url(u2)


def test_embedding_engine_reuses_cached_vectors(temp_cache):
    from app.services.embedding_engine import EmbeddingEngine

    engine = EmbeddingEngine()
    fake_model = MagicMock()
    fake_model.encode.return_value = np.ones((1, 384), dtype=np.float32)

    with patch("app.services.cache_manager.cache_manager", temp_cache):
        engine._model = fake_model
        v1 = engine.encode(["Senior AI Engineer FastAPI"])
        v2 = engine.encode(["Senior AI Engineer FastAPI"])

    assert fake_model.encode.call_count == 1
    assert np.allclose(v1, v2)
    assert temp_cache.get_stats()["embeddings_reused"] == 1


def test_llm_router_caches_successful_and_skips_failed(temp_cache):
    from app.services.llm_router import LLMResponse, LLMRouter

    router = LLMRouter()
    ok_resp = LLMResponse(
        text="0",
        provider="gemini",
        model="gemini-2.0-flash",
        success=True,
        prompt_tokens=100,
        completion_tokens=5,
        tokens_used=105,
        latency_ms=250.0,
    )
    mock_caller = AsyncMock(return_value=ok_resp)
    router._providers = [("gemini", mock_caller)]

    with patch("app.services.cache_manager.cache_manager", temp_cache), \
         patch("app.services.llm_router.model_audit"):
        r1 = asyncio.run(router.complete("Pick option", task="test_cache"))
        r2 = asyncio.run(router.complete("Pick option", task="test_cache"))

    assert mock_caller.call_count == 1
    assert r1.text == "0"
    assert r2.text == "0"
    stats = temp_cache.get_stats()
    assert stats["llm_calls_avoided"] == 1
    assert stats["tokens_saved"] == 105

    # Failed responses must never be cached
    fail_caller = AsyncMock(side_effect=RuntimeError("API down"))
    router._providers = [("gemini", fail_caller)]
    with patch("app.services.cache_manager.cache_manager", temp_cache), \
         patch("app.services.llm_router.model_audit"):
        r3 = asyncio.run(router.complete("Failing prompt", task="test_fail"))
        r4 = asyncio.run(router.complete("Failing prompt", task="test_fail"))
    assert r3.provider == "rule_based"
    assert r4.provider == "rule_based"
    assert fail_caller.call_count == 2
