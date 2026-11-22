"""
Applied Jobs Analytics Service.

Analyzes applications recorded in the database, including:
- Total jobs applied
- Models / methods involved (Gemini, Groq, Chatbot, Direct Apply)
- Breakdown by date / timeframe
- Top companies and roles applied to
- Match score distributions
"""
from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional
from sqlalchemy import func, desc

from app.db.models import Application, Job, ApplicationStatus
from app.db.session import session_scope
from app.services.model_audit import model_audit


class AppliedJobsService:

    @staticmethod
    def get_applied_jobs(limit: int = 100, min_score: Optional[float] = None) -> List[Dict[str, Any]]:
        """Return detailed list of applied jobs with joined Job data."""
        with session_scope() as db:
            query = (
                db.query(Application, Job)
                .join(Job, Application.job_id == Job.id)
                .filter(Application.status == ApplicationStatus.APPLIED)
            )
            if min_score is not None:
                query = query.filter(Job.final_score >= min_score)

            rows = query.order_by(desc(Application.applied_at)).limit(limit).all()

            results = []
            for app, job in rows:
                # Infer model / application channel from notes or recent audit
                applied_by = "Direct Auto-Apply"
                if app.notes:
                    if "gemini" in app.notes.lower():
                        applied_by = "Gemini 2.0 Flash"
                    elif "groq" in app.notes.lower() or "llama" in app.notes.lower():
                        applied_by = "Groq Llama 3.1"
                    elif "notification" in app.notes.lower():
                        applied_by = "Naukri Notification"
                    elif "direct" in app.notes.lower():
                        applied_by = "Naukri Direct Apply"
                    else:
                        applied_by = app.notes

                results.append({
                    "application_id": app.id,
                    "job_id": job.id,
                    "title": job.title or "Unknown Role",
                    "company": job.company or "Unknown Company",
                    "location": job.location or "Unknown Location",
                    "applied_at": app.applied_at.strftime("%Y-%m-%d %H:%M:%S") if app.applied_at else "Unknown",
                    "applied_date": app.applied_at.strftime("%Y-%m-%d") if app.applied_at else "Unknown",
                    "final_score": round(job.final_score or 0.0, 1),
                    "resume_match": round(job.resume_match_score or 0.0, 1),
                    "skill_match": round(job.skill_match_score or 0.0, 1),
                    "location_match": round(job.location_match_score or 0.0, 1),
                    "experience_match": round(job.experience_match_score or 0.0, 1),
                    "applied_by": applied_by,
                    "notes": app.notes or "",
                    "apply_url": job.apply_url or "",
                    "required_skills": job.get_required_skills()[:5],
                })
            return results

    @classmethod
    def get_summary(cls) -> Dict[str, Any]:
        """Comprehensive breakdown of model applications."""
        with session_scope() as db:
            total_applied = (
                db.query(Application)
                .filter(Application.status == ApplicationStatus.APPLIED)
                .count()
            )

            # Date boundaries
            now = datetime.utcnow()
            today_start = now.replace(hour=0, minute=0, second=0, microsecond=0)
            week_start = today_start - timedelta(days=7)
            month_start = today_start - timedelta(days=30)

            today_applied = (
                db.query(Application)
                .filter(Application.status == ApplicationStatus.APPLIED, Application.applied_at >= today_start)
                .count()
            )
            week_applied = (
                db.query(Application)
                .filter(Application.status == ApplicationStatus.APPLIED, Application.applied_at >= week_start)
                .count()
            )
            month_applied = (
                db.query(Application)
                .filter(Application.status == ApplicationStatus.APPLIED, Application.applied_at >= month_start)
                .count()
            )

            # Average score of applied jobs
            avg_score = (
                db.query(func.avg(Job.final_score))
                .join(Application, Application.job_id == Job.id)
                .filter(Application.status == ApplicationStatus.APPLIED)
                .scalar()
            ) or 0.0

            # Score brackets
            high_match = (
                db.query(Application)
                .join(Job, Application.job_id == Job.id)
                .filter(Application.status == ApplicationStatus.APPLIED, Job.final_score >= 70)
                .count()
            )
            mid_match = (
                db.query(Application)
                .join(Job, Application.job_id == Job.id)
                .filter(Application.status == ApplicationStatus.APPLIED, Job.final_score >= 50, Job.final_score < 70)
                .count()
            )

            # Top companies applied to
            top_companies = (
                db.query(Job.company, func.count(Application.id).label("cnt"))
                .join(Application, Application.job_id == Job.id)
                .filter(Application.status == ApplicationStatus.APPLIED, Job.company.isnot(None))
                .group_by(Job.company)
                .order_by(desc("cnt"))
                .limit(10)
                .all()
            )

            # Applications by note / method
            notes_breakdown = (
                db.query(Application.notes, func.count(Application.id).label("cnt"))
                .filter(Application.status == ApplicationStatus.APPLIED)
                .group_by(Application.notes)
                .order_by(desc("cnt"))
                .all()
            )

            # AI Model audit stats integration
            audit_summary = model_audit.get_summary()

        return {
            "total_applied": total_applied,
            "today_applied": today_applied,
            "this_week_applied": week_applied,
            "this_month_applied": month_applied,
            "avg_match_score": round(avg_score, 1),
            "high_match_count": high_match,
            "mid_match_count": mid_match,
            "top_companies": [{"company": c, "applications": cnt} for c, cnt in top_companies],
            "method_breakdown": [{"method": n or "Direct Apply", "count": cnt} for n, cnt in notes_breakdown],
            "ai_models": {
                "active_primary": "Gemini 2.0 Flash (Google)",
                "active_fallback": "Llama 3.1 8B Instant (Groq)",
                "screening_chatbot_solver": "LLM Router with Input/Output Guardrails",
                "today_model_calls": audit_summary["today"]["total_calls"],
                "today_model_tokens": audit_summary["today"]["total_tokens"],
                "gemini_quota": audit_summary["quota_status"]["gemini"],
                "groq_quota": audit_summary["quota_status"]["groq"],
            },
        }


applied_jobs_service = AppliedJobsService()
