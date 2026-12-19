"""Unit tests for Phase 0: CycleMetrics, measured cache latencies, and cycle lock."""
from __future__ import annotations

import asyncio
import json
import time
from unittest.mock import AsyncMock, patch

from app.core.metrics import CycleMetrics
from app.services.cache_manager import CacheManager


def test_cycle_metrics_summary_format():
    m = CycleMetrics(cycle_id="abc12345")
    with m.measure("search"):
        time.sleep(0.01)
    m.search_jobs_raw = 40
    m.notification_jobs_raw = 5
    m.duplicates_removed = 12
    m.apply_attempts = 3
    m.apply_confirmed = 2
    m.apply_failed = 1
    m.record_failure("apply:TimeoutError")
    m.finalize_cache_delta({"hits": 10, "misses": 4}, {"hits": 15, "misses": 6})

    line = m.to_summary_line()
    assert line.startswith("[CYCLE_SUMMARY] ")
    data = json.loads(line.removeprefix("[CYCLE_SUMMARY] "))
    assert data["cycle_id"] == "abc12345"
    assert data["stages_ms"]["search"] >= 5.0
    assert data["discovery"]["duplicates_removed"] == 12
    assert data["apply"]["confirmed"] == 2
    assert data["apply"]["failed"] == 1
    assert data["cache"]["hits"] == 5
    assert data["cache"]["misses"] == 2
    assert data["failures_by_reason"]["apply:TimeoutError"] == 1


def test_cache_manager_uses_measured_latency_not_fixed_estimates(tmp_path):
    mgr = CacheManager.__new__(CacheManager)
    mgr._initialized = False
    mgr.__init__(db_path=str(tmp_path / "phase0_cache.db"))

    # Without any observed latency, time saved must be 0.0 (no fake constants)
    mgr.record_embedding_reused(count=2)
    mgr.record_duplicate_job_avoided(count=5)
    mgr.record_llm_saved(tokens=100)
    assert mgr.get_stats()["time_saved_ms"] == 0.0

    # Once real latency is observed, hits use measured average
    mgr.record_observed_latency("embedding", 40.0)
    mgr.record_observed_latency("embedding", 60.0)
    assert mgr.get_average_latency("embedding") == 50.0

    mgr.record_embedding_reused(count=3)
    assert mgr.get_stats()["time_saved_ms"] == 150.0


def test_job_hunter_agent_cycle_lock_prevents_overlap():
    from app.agents.job_hunter_agent import JobHunterAgent

    agent = JobHunterAgent.__new__(JobHunterAgent)
    agent._cycle_lock = asyncio.Lock()

    entered = asyncio.Event()
    release = asyncio.Event()

    async def slow_inner(metrics):
        entered.set()
        await release.wait()

    async def run():
        with patch.object(agent, "_run_cycle_inner", side_effect=slow_inner) as mock_inner, \
             patch("app.services.cache_manager.cache_manager.snapshot_counters", return_value={"hits": 0, "misses": 0}), \
             patch("app.services.llm_router.llm_router.get_call_totals", return_value={"calls": 0, "time_ms": 0.0}):
            t1 = asyncio.create_task(agent.run_cycle())
            await entered.wait()
            # Overlapping call must return immediately without invoking _run_cycle_inner
            await agent.run_cycle()
            assert mock_inner.call_count == 1
            release.set()
            await t1

    asyncio.run(run())
