"""
FastAPI dashboard — REST API for the AI Job Hunter.
Mounted by uvicorn via: app.api.main:app
"""
from __future__ import annotations

from pathlib import Path
from typing import Optional
from fastapi import FastAPI, Depends, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy.orm import Session
from sqlalchemy import func

from app.core.config import settings
from app.db.session import get_session
from app.db.models import Job, Application, SkillGap, ApplicationStatus

STATIC_DIR = Path(__file__).resolve().parent.parent / "static"
STATIC_DIR.mkdir(parents=True, exist_ok=True)

app = FastAPI(
    title="AI Job Hunter",
    version=settings.app.version,
    description="Autonomous job hunting agent dashboard",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

FRONTEND_DIST_DIR = Path(__file__).resolve().parent.parent.parent / "frontend" / "dist"
if (FRONTEND_DIST_DIR / "assets").is_dir():
    app.mount("/assets", StaticFiles(directory=str(FRONTEND_DIST_DIR / "assets")), name="assets")
app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")


# ── Frontend Dashboard ────────────────────────────────────────────────────────

@app.get("/", include_in_schema=False)
@app.get("/dashboard", include_in_schema=False)
def serve_dashboard():
    vite_index = FRONTEND_DIST_DIR / "index.html"
    if vite_index.exists():
        return FileResponse(str(vite_index))
    dashboard_file = STATIC_DIR / "dashboard.html"
    if not dashboard_file.exists():
        raise HTTPException(status_code=404, detail="Dashboard UI not found")
    return FileResponse(str(dashboard_file))


# ── Health ────────────────────────────────────────────────────────────────────

@app.get("/health", tags=["System"])
def health():
    return {"status": "ok", "app": settings.app.name, "version": settings.app.version}


# ── Jobs ──────────────────────────────────────────────────────────────────────

@app.get("/jobs", tags=["Jobs"])
def list_jobs(limit: int = 20, db: Session = Depends(get_session)):
    """Return top scored jobs."""
    jobs = (
        db.query(Job)
        .filter(Job.final_score.isnot(None))
        .order_by(Job.final_score.desc())
        .limit(limit)
        .all()
    )
    return [_job_dict(j) for j in jobs]


@app.get("/jobs/{job_id}", tags=["Jobs"])
def get_job(job_id: int, db: Session = Depends(get_session)):
    j = db.get(Job, job_id)
    if not j:
        raise HTTPException(status_code=404, detail="Job not found")
    return _job_dict(j)


# ── Stats ─────────────────────────────────────────────────────────────────────

@app.get("/stats", tags=["Analytics"])
def stats(db: Session = Depends(get_session)):
    """Application and job statistics."""
    total = db.query(Job).count()
    scored = db.query(Job).filter(Job.final_score.isnot(None)).count()
    alerted = db.query(Job).filter(Job.alert_sent == True).count()

    app_rows = (
        db.query(Application.status, func.count(Application.id))
        .group_by(Application.status)
        .all()
    )
    return {
        "total_jobs_tracked": total,
        "scored_jobs": scored,
        "alerts_sent": alerted,
        "applications": {s: c for s, c in app_rows},
    }


@app.get("/skillgaps", tags=["Analytics"])
def skillgaps(limit: int = 20, db: Session = Depends(get_session)):
    """Top skill gaps across all discovered jobs."""
    rows = (
        db.query(SkillGap.skill_name, func.count(SkillGap.id).label("cnt"))
        .group_by(SkillGap.skill_name)
        .order_by(func.count(SkillGap.id).desc())
        .limit(limit)
        .all()
    )
    return [{"skill": r.skill_name, "jobs_requiring": r.cnt} for r in rows]


# ── Applications ──────────────────────────────────────────────────────────────

@app.get("/applications", tags=["Applications"])
def list_applications(db: Session = Depends(get_session)):
    apps = db.query(Application).order_by(Application.applied_at.desc()).all()
    return [
        {
            "id": a.id,
            "job_id": a.job_id,
            "status": a.status,
            "applied_at": str(a.applied_at) if a.applied_at else None,
            "notes": a.notes,
        }
        for a in apps
    ]


@app.get("/applied-jobs", tags=["Applications"])
def list_applied_jobs(
    limit: int = Query(100, ge=1, le=500),
    min_score: Optional[float] = Query(None, ge=0, le=100),
):
    """Return enriched applied jobs list joined with job metadata and model summary."""
    from app.services.applied_jobs_service import applied_jobs_service
    return {
        "summary": applied_jobs_service.get_summary(),
        "jobs": applied_jobs_service.get_applied_jobs(limit=limit, min_score=min_score),
    }


@app.get("/applied-jobs/summary", tags=["Applications"])
def get_applied_jobs_summary():
    """Return summary statistics of applied jobs and active AI model quotas."""
    from app.services.applied_jobs_service import applied_jobs_service
    return applied_jobs_service.get_summary()


# ── Model Audit & Credit Usage ────────────────────────────────────────────────

@app.get("/audit/models", tags=["Model Audit"])
def get_model_audit_summary():
    """Return model credit and token usage summary (today, all-time, quotas, costs)."""
    from app.services.model_audit import model_audit
    return model_audit.get_summary()


@app.get("/audit/models/logs", tags=["Model Audit"])
def get_model_audit_logs(limit: int = 50):
    """Return the most recent model call audit records."""
    from app.services.model_audit import model_audit
    return model_audit.get_recent_logs(limit=limit)


# ── Cache & Performance Monitoring ────────────────────────────────────────────

@app.get("/cache/stats", tags=["Cache"])
def get_cache_stats():
    """Return centralized cache hit/miss rates, time saved, and token/embedding savings."""
    from app.services.cache_manager import cache_manager
    return cache_manager.get_stats()


@app.post("/cache/invalidate", tags=["Cache"])
def invalidate_cache(namespace: Optional[str] = None, cache_key: Optional[str] = None):
    """Invalidate cached entries by namespace/key or clear all."""
    from app.services.cache_manager import cache_manager
    removed = cache_manager.invalidate(namespace=namespace, cache_key=cache_key)
    return {"removed": removed, "namespace": namespace, "cache_key": cache_key}


# ── Hourly LLM Activity Summary ───────────────────────────────────────────────

@app.get("/summaries/hourly", tags=["Summaries"])
def get_hourly_summaries(limit: int = Query(10, ge=1, le=50)):
    """Return the most recent hourly LLM activity summaries (newest first)."""
    from app.services.hourly_summary import hourly_summary_service
    return hourly_summary_service.get_recent(limit=limit)


@app.post("/summaries/hourly/generate", tags=["Summaries"])
async def generate_hourly_summary_now(hours: int = Query(1, ge=1, le=24)):
    """Generate a fresh LLM summary for the last N hours immediately."""
    from app.services.hourly_summary import hourly_summary_service
    return await hourly_summary_service.generate_summary(hours=hours, send_telegram=False)


# ── Helpers ───────────────────────────────────────────────────────────────────

def _job_dict(j: Job) -> dict:
    return {
        "id": j.id,
        "title": j.title,
        "company": j.company,
        "location": j.location,
        "experience": f"{j.experience_min or 0}-{j.experience_max or 0} yrs",
        "required_skills": j.get_required_skills(),
        "scores": {
            "final": j.final_score,
            "resume_match": j.resume_match_score,
            "skill_match": j.skill_match_score,
            "location_match": j.location_match_score,
            "experience_match": j.experience_match_score,
            "company_reputation": j.company_reputation_score,
        },
        "apply_url": j.apply_url,
        "source": j.source,
        "posted_date": str(j.posted_date) if j.posted_date else None,
        "discovered_at": str(j.discovered_at) if j.discovered_at else None,
        "alert_sent": j.alert_sent,
    }
