"""
Sliding-window rate limiter for guardrailed actions.

Each named "bucket" (e.g. "llm", "login_attempt", "telegram_send") has an
optional per-minute / per-hour / per-day budget. `acquire()` raises a
GuardrailViolation when a budget is exhausted, so callers can back off
instead of hammering an endpoint (Telegram floods, account lockouts,
runaway loops).

Usage counters are persisted to a small JSON file so budgets survive a
restart (rough, best-effort — resets are still calendar-window based).
"""
from __future__ import annotations

import json
import threading
import time
from pathlib import Path
from typing import Dict, Optional

from app.guardrails._log import logger
from app.guardrails.base import GuardrailViolation, Severity

# window name -> seconds
_WINDOWS = {"minute": 60, "hour": 3600, "day": 86400}

# Sensible defaults; config `guardrails.rate_limits` overrides/merges these.
DEFAULT_LIMITS: Dict[str, Dict[str, int]] = {
    "llm":            {"minute": 30, "day": 1000},
    "login_attempt":  {"hour": 3},
    "scrape_page":    {"minute": 30, "hour": 300},
    "telegram_send":  {"minute": 20, "day": 500},
    "telegram_command": {"minute": 30},
    "auto_apply":     {"hour": 30, "day": 200},
}


class RateLimiter:
    def __init__(self, limits: Optional[Dict[str, Dict[str, int]]] = None, state_path: Optional[str] = None):
        merged = {k: dict(v) for k, v in DEFAULT_LIMITS.items()}
        for bucket, spec in (limits or {}).items():
            merged.setdefault(bucket, {})
            merged[bucket].update(spec or {})
        self._limits = merged
        self._state_path = Path(state_path) if state_path else None
        self._hits: Dict[str, list] = {}  # bucket -> [timestamps]
        self._lock = threading.Lock()
        self._load()

    def acquire(self, bucket: str, cost: int = 1) -> None:
        """Record a hit. Raises GuardrailViolation if over budget."""
        spec = self._limits.get(bucket)
        if not spec:
            return  # unconfigured bucket = unlimited
        now = time.time()
        with self._lock:
            hits = self._hits.setdefault(bucket, [])
            # prune timestamps older than the largest configured window
            max_win = max(_WINDOWS[w] for w in spec if w in _WINDOWS)
            hits[:] = [t for t in hits if now - t < max_win]
            for window, limit in spec.items():
                secs = _WINDOWS.get(window)
                if secs is None:
                    continue
                recent = sum(1 for t in hits if now - t < secs)
                if recent + cost > limit:
                    raise GuardrailViolation(
                        "rate_limited",
                        f"Rate limit exceeded for '{bucket}' ({window}: {limit})",
                        Severity.MEDIUM,
                        {"bucket": bucket, "window": window, "limit": limit},
                    )
            for _ in range(cost):
                hits.append(now)
            self._persist()

    def all_usage(self) -> Dict[str, int]:
        """Snapshot of recent hit counts per bucket (over the largest window)."""
        now = time.time()
        out: Dict[str, int] = {}
        with self._lock:
            for bucket, spec in self._limits.items():
                hits = self._hits.get(bucket, [])
                windows = [_WINDOWS[w] for w in spec if w in _WINDOWS]
                span = max(windows) if windows else 60
                out[bucket] = sum(1 for t in hits if now - t < span)
        return out

    def usage(self, bucket: str, window: str = "minute") -> int:
        now = time.time()
        secs = _WINDOWS.get(window, 60)
        with self._lock:
            return sum(1 for t in self._hits.get(bucket, []) if now - t < secs)

    # ── persistence (best-effort) ────────────────────────────────────────
    def _persist(self) -> None:
        if not self._state_path:
            return
        try:
            self._state_path.parent.mkdir(parents=True, exist_ok=True)
            snap = {b: list(h) for b, h in self._hits.items()}
            self._state_path.write_text(json.dumps(snap), encoding="utf-8")
        except Exception as e:  # pragma: no cover
            logger.debug(f"[rate_limiter] persist failed: {e}")

    def _load(self) -> None:
        if not self._state_path or not self._state_path.exists():
            return
        try:
            data = json.loads(self._state_path.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                self._hits = {k: list(v) for k, v in data.items()}
        except Exception as e:  # pragma: no cover
            logger.debug(f"[rate_limiter] load failed: {e}")
