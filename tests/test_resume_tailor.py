"""Unit tests for ResumeTailor service (decision gate, factual guardrails, HTML/PDF)."""
from __future__ import annotations

import asyncio
from unittest.mock import AsyncMock, patch

from app.services.llm_router import LLMResponse
from app.services.resume_tailor import ResumeTailor


def test_should_tailor_respects_threshold():
    tailor = ResumeTailor(match_threshold=75.0)
    assert tailor.should_tailor("Short", current_score=50.0) is False
    long_jd = "Looking for an AI Engineer with FastAPI, LangChain, and RAG experience." * 2
    assert tailor.should_tailor(long_jd, current_score=80.0) is False
    assert tailor.should_tailor(long_jd, current_score=60.0) is True


def test_tailor_preserves_factual_fields(tmp_path):
    tailor = ResumeTailor(match_threshold=75.0)
    base = tailor.load_resume_data()
    long_jd = "We need a Python FastAPI Backend & Agentic AI Engineer with RAG experience."

    llm_json = (
        '{"headline": "Agentic AI & Python FastAPI Engineer", '
        '"summary": "AI Engineer specializing in FastAPI, RAG pipelines, and agentic AI workflows.", '
        '"skill_order": ["Backend Development", "AI & Generative AI"]}'
    )
    mock_resp = LLMResponse(text=llm_json, provider="gemini", model="gemini-2.0-flash", success=True)

    with patch("app.services.resume_tailor.llm_router.complete", new=AsyncMock(return_value=mock_resp)), \
         patch("app.services.resume_tailor.cache_manager.get", return_value=None), \
         patch("app.services.resume_tailor.cache_manager.set"):
        tailored = asyncio.run(tailor.tailor_for_jd(long_jd, job_title="AI Engineer", current_score=60.0))

    assert tailored is not None
    assert tailored["headline"] == "Agentic AI & Python FastAPI Engineer"
    # Factual fields must be 100% unchanged
    assert tailored["name"] == base["name"]
    assert tailored["email"] == base["email"]
    assert tailored["experience"] == base["experience"]
    assert tailored["education"] == base["education"]
    assert tailored["projects"] == base["projects"]
    assert tailored["certifications"] == base["certifications"]
    # Skill categories reordered, none lost
    assert list(tailored["skills"].keys())[:2] == ["Backend Development", "AI & Generative AI"]
    assert set(tailored["skills"].keys()) == set(base["skills"].keys())


def test_render_html_and_pdf(tmp_path):
    tailor = ResumeTailor()
    data = tailor.load_resume_data()
    html = tailor.render_html(data)
    assert "Praneeth Reddy Ankey" in html
    assert "Digimaxx AI Solutions" in html

    out_pdf = tmp_path / "tailored.pdf"
    pdf_path = asyncio.run(tailor.render_pdf(data, output_path=out_pdf))
    assert pdf_path.exists()
    assert pdf_path.stat().st_size > 5000
