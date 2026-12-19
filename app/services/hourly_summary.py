"""
Hourly LLM Summary Service.

Aggregates the last hour of job discovery, applications, cache stats, and
model usage from SQLite, sends it to LLMRouter (Gemini 3.8 Flash -> Groq
GPT-OSS 20B -> rule-based), persists the summary to
data/logs/hourly_summaries.jsonl, and optionally forwards it to Telegram.
"""
from __future__ import annotations

import json
import threading
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

from app.core.logging import logger
from app.db.models import Application, Job
from app.db.session import session_scope
from app.services.cache_manager import cache_manager
from app.services.llm_router import llm_router
from app.services.model_audit import model_audit


SUMMARY_LOG_PATH = Path("data/logs/hourly_summaries.jsonl")


class HourlySummaryService:
    """Generates, stores, and retrieves hourly LLM activity summaries."""

    def __init__(self, log_path: Path = SUMMARY_LOG_PATH):
        self._path = Path(log_path)
        self._lock = threading.Lock()
        self._path.parent.mkdir(parents=True, exist_ok=True)

    def collect_window_stats(self, hours: int = 1) -> Dict[str, Any]:
        cutoff = datetime.utcnow() - timedelta(hours=hours)
        with session_scope() as db:
            discovered = (
                db.query(Job)
                .filter(Job.discovered_at >= cutoff)
                .order_by(Job.final_score.desc().nullslast())
                .all()
            )
            apps = (
                db.query(Application, Job)
                .join(Job, Application.job_id == Job.id)
                .filter(Application.applied_at >= cutoff)
                .order_by(Application.applied_at.desc())
                .all()
            )

            applied_list = [
                {
                    "title": job.title,
                    "company": job.company,
                    "location": job.location,
                    "score": round(job.final_score, 1) if job.final_score is not None else None,
                    "status": app.status,
                    "applied_at": str(app.applied_at) if app.applied_at else None,
                }
                for app, job in apps
            ]
            top_discovered = [
                {
                    "title": j.title,
                    "company": j.company,
                    "location": j.location,
                    "score": round(j.final_score, 1) if j.final_score is not None else None,
                }
                for j in discovered[:10]
            ]

            total_jobs_all_time = db.query(Job).count()
            total_apps_all_time = db.query(Application).count()

        return {
            "window_hours": hours,
            "generated_at": datetime.now(timezone.utc).isoformat(),
            "discovered_last_window": len(discovered),
            "applied_last_window": len(applied_list),
            "applied_jobs": applied_list,
            "top_discovered_jobs": top_discovered,
            "total_jobs_all_time": total_jobs_all_time,
            "total_apps_all_time": total_apps_all_time,
            "cache": cache_manager.get_stats(),
            "model_audit_today": model_audit.get_summary().get("today", {}),
        }

    def _build_prompt(self, snapshot: Dict[str, Any]) -> str:
        return (
            f"Summarize the last {snapshot['window_hours']} hour(s) of NaukriBot job-hunting activity "
            "clearly and concisely in 4-6 short bullet points.\n\n"
            "Cover:\n"
            "1. Jobs discovered & applied in the last hour (list company + role names if any).\n"
            "2. Notable high-scoring jobs found.\n"
            "3. Cache efficiency (hits, misses, hit rate) & LLM usage.\n"
            "4. Overall pipeline totals and one practical observation.\n\n"
            "Use ONLY the factual data below; do not invent numbers.\n\n"
            f"DATA:\n{json.dumps(snapshot, indent=2, default=str)}"
        )

    def _fallback_summary(self, snapshot: Dict[str, Any]) -> str:
        c = snapshot.get("cache", {})
        applied_lines = ", ".join(
            f"{a['title']} @ {a['company']}" for a in snapshot.get("applied_jobs", [])[:5]
        ) or "none"
        return (
            f"- Discovered (last {snapshot['window_hours']}h): {snapshot['discovered_last_window']} jobs\n"
            f"- Applied (last {snapshot['window_hours']}h): {snapshot['applied_last_window']} ({applied_lines})\n"
            f"- All-time totals: {snapshot['total_jobs_all_time']} jobs tracked, {snapshot['total_apps_all_time']} applications\n"
            f"- Cache: {c.get('total_hits', 0)} hits / {c.get('total_misses', 0)} misses ({c.get('hit_rate_pct', 0)}% hit rate)"
        )

    async def generate_summary(
        self,
        hours: int = 1,
        send_telegram: bool = False,
    ) -> Dict[str, Any]:
        snapshot = self.collect_window_stats(hours=hours)
        prompt = self._build_prompt(snapshot)
        fallback = self._fallback_summary(snapshot)

        resp = await llm_router.complete(
            prompt=prompt,
            system=(
                "You are an assistant summarizing automated job-application telemetry. "
                "Be concise, accurate, and stick strictly to the provided data."
            ),
            task="hourly_summary",
            rule_based_fallback=fallback,
            temperature=0.0,
        )

        record = {
            "timestamp": snapshot["generated_at"],
            "window_hours": hours,
            "summary": resp.text,
            "provider": resp.provider,
            "model": resp.model,
            "tokens_used": resp.tokens_used,
            "latency_ms": resp.latency_ms,
            "discovered_count": snapshot["discovered_last_window"],
            "applied_count": snapshot["applied_last_window"],
            "applied_jobs": snapshot["applied_jobs"],
        }

        with self._lock:
            with open(self._path, "a", encoding="utf-8") as f:
                f.write(json.dumps(record, ensure_ascii=False) + "\n")

        logger.info(
            f"[HourlySummary] Generated via {resp.provider}/{resp.model} "
            f"({resp.tokens_used} tokens, applied={record['applied_count']})"
        )

        if send_telegram:
            try:
                from app.services.telegram_service import TelegramService
                tg = TelegramService()
                await tg.send_message(f"🕐 *Hourly NaukriBot Summary*\n\n{resp.text}")
            except Exception as e:
                logger.warning(f"[HourlySummary] Telegram send failed: {e}")

        return record

    def get_recent(self, limit: int = 10) -> List[Dict[str, Any]]:
        if not self._path.exists():
            return []
        entries: List[Dict[str, Any]] = []
        with self._lock:
            with open(self._path, "r", encoding="utf-8") as f:
                for line in f:
                    line = line.strip()
                    if not line:
                        continue
                    try:
                        entries.append(json.loads(line))
                    except Exception:
                        continue
        entries.reverse()
        return entries[:limit]


hourly_summary_service = HourlySummaryService()
