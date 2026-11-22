"""
Model Credit & Token Audit Service.

Tracks every LLM / AI model call, token consumption, latency, and estimated credit costs.
Provides persistent audit logging to data/logs/model_credit_audit.jsonl and runtime metrics.
"""
from __future__ import annotations

import json
import threading
from datetime import datetime, timezone, date
from pathlib import Path
from typing import Any, Dict, List, Optional
from dataclasses import dataclass, field, asdict

from app.core.logging import logger


# Official pricing reference (USD per million tokens) & free tier limits
PROVIDER_METRICS = {
    "gemini": {
        "name": "Google Gemini 2.0 Flash",
        "default_model": "gemini-2.0-flash",
        "daily_free_requests": 1500,
        "input_cost_per_million": 0.10,    # $0.10 / 1M input tokens
        "output_cost_per_million": 0.40,   # $0.40 / 1M output tokens
        "currency": "USD",
    },
    "groq": {
        "name": "Groq Llama 3.1 8B Instant",
        "default_model": "llama-3.1-8b-instant",
        "daily_free_requests": 14400,
        "input_cost_per_million": 0.05,    # $0.05 / 1M input tokens
        "output_cost_per_million": 0.08,   # $0.08 / 1M output tokens
        "currency": "USD",
    },
    "rule_based": {
        "name": "Rule-based Logic (Local)",
        "default_model": "none",
        "daily_free_requests": 999999999,
        "input_cost_per_million": 0.0,
        "output_cost_per_million": 0.0,
        "currency": "USD",
    },
}


@dataclass
class ModelAuditEntry:
    timestamp: str
    task: str
    provider: str
    model: str
    prompt_tokens: int = 0
    completion_tokens: int = 0
    total_tokens: int = 0
    latency_ms: float = 0.0
    cost_usd: float = 0.0
    success: bool = True
    error: Optional[str] = None

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


class ModelAuditService:
    _instance: Optional["ModelAuditService"] = None

    def __new__(cls, *args, **kwargs):
        if cls._instance is None:
            cls._instance = super().__new__(cls)
            cls._instance._initialized = False
        return cls._instance

    def __init__(self, log_path: str = "data/logs/model_credit_audit.jsonl"):
        if getattr(self, "_initialized", False):
            return
        self._path = Path(log_path)
        self._lock = threading.Lock()
        self._initialized = True
        try:
            self._path.parent.mkdir(parents=True, exist_ok=True)
        except Exception as e:
            logger.debug(f"[ModelAudit] Could not create log dir: {e}")

    @staticmethod
    def estimate_cost(provider: str, prompt_tokens: int, completion_tokens: int) -> float:
        """Calculate theoretical retail cost in USD (even if on free tier)."""
        info = PROVIDER_METRICS.get(provider.lower())
        if not info:
            return 0.0
        in_cost = (prompt_tokens / 1_000_000) * info.get("input_cost_per_million", 0.0)
        out_cost = (completion_tokens / 1_000_000) * info.get("output_cost_per_million", 0.0)
        return round(in_cost + out_cost, 6)

    def record_call(
        self,
        task: str,
        provider: str,
        model: str,
        prompt_tokens: int = 0,
        completion_tokens: int = 0,
        latency_ms: float = 0.0,
        success: bool = True,
        error: Optional[str] = None,
    ) -> ModelAuditEntry:
        """Record an LLM call event to the persistent JSONL audit log."""
        total_tokens = prompt_tokens + completion_tokens
        cost_usd = self.estimate_cost(provider, prompt_tokens, completion_tokens)
        now_iso = datetime.now(timezone.utc).isoformat()

        entry = ModelAuditEntry(
            timestamp=now_iso,
            task=task,
            provider=provider.lower(),
            model=model,
            prompt_tokens=prompt_tokens,
            completion_tokens=completion_tokens,
            total_tokens=total_tokens,
            latency_ms=round(latency_ms, 2),
            cost_usd=cost_usd,
            success=success,
            error=error,
        )

        with self._lock:
            try:
                with open(self._path, "a", encoding="utf-8") as f:
                    f.write(json.dumps(entry.to_dict(), ensure_ascii=False) + "\n")
            except Exception as e:
                logger.warning(f"[ModelAudit] Failed to append audit log: {e}")

        logger.debug(
            f"[ModelAudit] Logged {provider}/{model} for task={task}: "
            f"{total_tokens} tokens, {latency_ms:.1f}ms, cost=${cost_usd:.5f}"
        )
        return entry

    def read_entries(self) -> List[Dict[str, Any]]:
        """Read all raw entries from disk."""
        if not self._path.exists():
            return []
        entries = []
        with self._lock:
            try:
                with open(self._path, "r", encoding="utf-8") as f:
                    for line in f:
                        line = line.strip()
                        if line:
                            try:
                                entries.append(json.loads(line))
                            except Exception:
                                continue
            except Exception as e:
                logger.error(f"[ModelAudit] Failed to read audit logs: {e}")
        return entries

    def get_summary(self, target_date: Optional[str] = None) -> Dict[str, Any]:
        """
        Get aggregated statistics for today or a specific date (YYYY-MM-DD),
        as well as all-time totals.
        """
        today_str = target_date or datetime.now(timezone.utc).strftime("%Y-%m-%d")
        all_entries = self.read_entries()

        today_entries = [
            e for e in all_entries
            if str(e.get("timestamp", ""))[:10] == today_str
        ]

        def aggregate(entries_list: List[Dict[str, Any]]) -> Dict[str, Any]:
            by_provider: Dict[str, Dict[str, Any]] = {
                "gemini": {
                    "calls": 0, "success": 0, "failed": 0,
                    "prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0,
                    "cost_usd": 0.0, "total_latency_ms": 0.0
                },
                "groq": {
                    "calls": 0, "success": 0, "failed": 0,
                    "prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0,
                    "cost_usd": 0.0, "total_latency_ms": 0.0
                },
                "rule_based": {
                    "calls": 0, "success": 0, "failed": 0,
                    "prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0,
                    "cost_usd": 0.0, "total_latency_ms": 0.0
                },
            }
            by_task: Dict[str, int] = {}
            total_cost = 0.0
            total_tokens = 0
            total_calls = len(entries_list)

            for e in entries_list:
                prov = e.get("provider", "rule_based").lower()
                if prov not in by_provider:
                    by_provider[prov] = {
                        "calls": 0, "success": 0, "failed": 0,
                        "prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0,
                        "cost_usd": 0.0, "total_latency_ms": 0.0
                    }
                p_dict = by_provider[prov]
                p_dict["calls"] += 1
                if e.get("success", True):
                    p_dict["success"] += 1
                else:
                    p_dict["failed"] += 1

                pt = e.get("prompt_tokens", 0) or 0
                ct = e.get("completion_tokens", 0) or 0
                tt = e.get("total_tokens", 0) or (pt + ct)
                c_usd = e.get("cost_usd", 0.0) or 0.0
                lat = e.get("latency_ms", 0.0) or 0.0

                p_dict["prompt_tokens"] += pt
                p_dict["completion_tokens"] += ct
                p_dict["total_tokens"] += tt
                p_dict["cost_usd"] += c_usd
                p_dict["total_latency_ms"] += lat

                total_cost += c_usd
                total_tokens += tt

                task = e.get("task", "general")
                by_task[task] = by_task.get(task, 0) + 1

            # Format averages
            for prov, p_dict in by_provider.items():
                calls = p_dict["calls"]
                p_dict["avg_latency_ms"] = round(p_dict["total_latency_ms"] / calls, 1) if calls > 0 else 0.0
                p_dict["cost_usd"] = round(p_dict["cost_usd"], 5)
                # Quota calculation
                limit = PROVIDER_METRICS.get(prov, {}).get("daily_free_requests", 0)
                p_dict["daily_free_limit"] = limit
                p_dict["quota_used_pct"] = round((calls / limit) * 100, 2) if limit > 0 else 0.0
                p_dict["remaining_requests"] = max(0, limit - calls) if limit > 0 else 0

            return {
                "total_calls": total_calls,
                "total_tokens": total_tokens,
                "total_cost_usd": round(total_cost, 5),
                "by_provider": by_provider,
                "by_task": by_task,
            }

        today_stats = aggregate(today_entries)
        all_time_stats = aggregate(all_entries)

        return {
            "date": today_str,
            "today": today_stats,
            "all_time": all_time_stats,
            "quota_status": {
                "gemini": {
                    "used_today": today_stats["by_provider"]["gemini"]["calls"],
                    "free_limit": 1500,
                    "remaining": today_stats["by_provider"]["gemini"]["remaining_requests"],
                    "used_pct": today_stats["by_provider"]["gemini"]["quota_used_pct"],
                },
                "groq": {
                    "used_today": today_stats["by_provider"]["groq"]["calls"],
                    "free_limit": 14400,
                    "remaining": today_stats["by_provider"]["groq"]["remaining_requests"],
                    "used_pct": today_stats["by_provider"]["groq"]["quota_used_pct"],
                },
            },
        }

    def get_recent_logs(self, limit: int = 50) -> List[Dict[str, Any]]:
        """Return the most recent N log entries."""
        all_entries = self.read_entries()
        return list(reversed(all_entries[-limit:]))

    def format_telegram_summary(self) -> str:
        """Format a clean, readable Telegram markdown report."""
        summary = self.get_summary()
        today = summary["today"]
        g_quota = summary["quota_status"]["gemini"]
        q_quota = summary["quota_status"]["groq"]

        lines = [
            "💳 *AI Model Credits & Token Audit*\n",
            f"📅 *Date:* `{summary['date']}`",
            f"⚡ *Total Calls Today:* {today['total_calls']}",
            f"🔤 *Total Tokens Today:* {today['total_tokens']:,}",
            f"💵 *Estimated Cost Value:* `${today['total_cost_usd']:.4f}` _(All Free Tier)_\n",
            "📊 *Daily Quota Usage:*",
            f"• *Google Gemini 2.0 Flash:*",
            f"   Used: `{g_quota['used_today']}` / `{g_quota['free_limit']}` reqs ({g_quota['used_pct']}%)",
            f"   Remaining: `{g_quota['remaining']}` reqs free",
            f"• *Groq Llama 3.1 8B:*",
            f"   Used: `{q_quota['used_today']}` / `{q_quota['free_limit']}` reqs ({q_quota['used_pct']}%)",
            f"   Remaining: `{q_quota['remaining']}` reqs free",
            "",
            "📈 *All-Time Statistics:*",
            f"• All-Time Calls: `{summary['all_time']['total_calls']}`",
            f"• All-Time Tokens: `{summary['all_time']['total_tokens']:,}`",
            f"• Theoretical Value: `${summary['all_time']['total_cost_usd']:.4f}`",
        ]
        return "\n".join(lines)


# Singleton instance
model_audit = ModelAuditService()
