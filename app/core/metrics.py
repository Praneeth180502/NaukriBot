"""
Structured per-cycle metrics and stage timing for JobHunterAgent.
"""
from __future__ import annotations

import json
import time
from contextlib import contextmanager
from dataclasses import dataclass, field
from typing import Any, Dict


@dataclass
class CycleMetrics:
    cycle_id: str
    stage_ms: Dict[str, float] = field(default_factory=dict)
    search_jobs_raw: int = 0
    notification_jobs_raw: int = 0
    duplicates_removed: int = 0
    blocked_by_guardrail: int = 0
    filtered_by_experience: int = 0
    persisted_jobs: int = 0
    scored_jobs: int = 0
    jd_fetches: int = 0
    llm_calls: int = 0
    llm_time_ms: float = 0.0
    apply_attempts: int = 0
    apply_confirmed: int = 0
    apply_uncertain: int = 0
    apply_failed: int = 0
    failures_by_reason: Dict[str, int] = field(default_factory=dict)
    cache_hits: int = 0
    cache_misses: int = 0
    skipped_reason: str = ""
    _started_at: float = field(default_factory=time.perf_counter, repr=False)

    @contextmanager
    def measure(self, stage: str):
        t0 = time.perf_counter()
        try:
            yield
        finally:
            elapsed_ms = (time.perf_counter() - t0) * 1000.0
            self.stage_ms[stage] = round(self.stage_ms.get(stage, 0.0) + elapsed_ms, 2)

    def record_failure(self, reason: str) -> None:
        key = reason.strip() or "unknown"
        self.failures_by_reason[key] = self.failures_by_reason.get(key, 0) + 1

    def finalize_cache_delta(self, before: Dict[str, int], after: Dict[str, int]) -> None:
        self.cache_hits = max(0, after.get("hits", 0) - before.get("hits", 0))
        self.cache_misses = max(0, after.get("misses", 0) - before.get("misses", 0))

    def to_dict(self) -> Dict[str, Any]:
        total_ms = round((time.perf_counter() - self._started_at) * 1000.0, 2)
        return {
            "cycle_id": self.cycle_id,
            "total_ms": total_ms,
            "skipped_reason": self.skipped_reason or None,
            "stages_ms": dict(self.stage_ms),
            "discovery": {
                "search_raw": self.search_jobs_raw,
                "notifications_raw": self.notification_jobs_raw,
                "duplicates_removed": self.duplicates_removed,
                "blocked_by_guardrail": self.blocked_by_guardrail,
                "filtered_by_experience": self.filtered_by_experience,
                "persisted": self.persisted_jobs,
                "scored": self.scored_jobs,
                "jd_fetches": self.jd_fetches,
            },
            "llm": {
                "calls": self.llm_calls,
                "time_ms": round(self.llm_time_ms, 2),
            },
            "apply": {
                "attempts": self.apply_attempts,
                "confirmed": self.apply_confirmed,
                "uncertain": self.apply_uncertain,
                "failed": self.apply_failed,
            },
            "cache": {
                "hits": self.cache_hits,
                "misses": self.cache_misses,
            },
            "failures_by_reason": dict(self.failures_by_reason),
        }

    def to_summary_line(self) -> str:
        return f"[CYCLE_SUMMARY] {json.dumps(self.to_dict(), sort_keys=True)}"
