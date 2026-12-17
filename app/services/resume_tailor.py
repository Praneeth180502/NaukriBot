"""
Resume Tailor Service.

Analyzes a job description (JD) against the candidate's verified resume_data.json:
  - If the existing resume already matches well (>= threshold), keeps it as-is.
  - Otherwise, uses LLMRouter to tailor ONLY the headline, summary, and skill
    category ordering while strictly preserving all factual details (companies,
    dates, titles, bullets, projects, education, certifications, contact info).
  - Renders the tailored resume to an ATS-friendly PDF via Jinja2 + Playwright.
"""
from __future__ import annotations

import copy
import json
import re
from pathlib import Path
from typing import Any, Dict, List, Optional

from jinja2 import Template

from app.core.config import settings
from app.core.logging import logger
from app.services.cache_manager import cache_manager, sha256_text
from app.services.llm_router import llm_router


RESUME_DATA_PATH = Path("user_data/resume_data.json")
RESUME_TEMPLATE_PATH = Path("app/templates/resume.html")
TAILORED_OUTPUT_DIR = Path("data/cache/tailored_resumes")


class ResumeTailor:
    """Tailors resume summary/headline/skill-order to a JD without altering facts."""

    def __init__(
        self,
        data_path: Path = RESUME_DATA_PATH,
        template_path: Path = RESUME_TEMPLATE_PATH,
        match_threshold: float = 75.0,
    ):
        self.data_path = Path(data_path)
        self.template_path = Path(template_path)
        self.match_threshold = match_threshold

    def load_resume_data(self) -> Dict[str, Any]:
        if not self.data_path.exists():
            raise FileNotFoundError(f"Resume data not found: {self.data_path}")
        return json.loads(self.data_path.read_text(encoding="utf-8"))

    def should_tailor(self, jd_text: str, current_score: Optional[float] = None) -> bool:
        """Return True if tailoring is warranted; False if existing resume is already strong."""
        if not jd_text or len(jd_text.strip()) < 50:
            return False
        if current_score is not None and current_score >= self.match_threshold:
            logger.info(
                f"[ResumeTailor] Existing resume score {current_score:.1f} >= {self.match_threshold}; "
                "using existing resume."
            )
            return False
        return True

    async def tailor_for_jd(
        self,
        jd_text: str,
        job_title: str = "",
        current_score: Optional[float] = None,
    ) -> Optional[Dict[str, Any]]:
        """
        Return tailored resume_data dict, or None if tailoring is not needed.
        Never modifies factual fields (companies, dates, degrees, contact, projects).
        """
        if not self.should_tailor(jd_text, current_score=current_score):
            return None

        base_data = self.load_resume_data()
        cache_key = sha256_text(f"{job_title}|{jd_text[:4000]}|{settings.cache.prompt_version}")
        cached = cache_manager.get("resume_tailor", cache_key)
        if cached is not None:
            try:
                return json.loads(cached["value"].decode("utf-8"))
            except Exception:
                pass

        skill_categories = list(base_data.get("skills", {}).keys())
        prompt = (
            "You are a factual resume editor. Tailor ONLY the headline, professional summary, "
            "and skill category ordering for the target job description.\n\n"
            "STRICT RULES:\n"
            "1. Do NOT invent any skills, tools, companies, dates, or achievements.\n"
            "2. Only reference technologies and experience present in the candidate's data.\n"
            "3. Return ONLY valid JSON with keys: \"headline\", \"summary\", \"skill_order\".\n\n"
            f"Target Job Title: {job_title}\n"
            f"Job Description:\n{jd_text[:3000]}\n\n"
            f"Candidate Current Headline: {base_data.get('headline', '')}\n"
            f"Candidate Current Summary: {base_data.get('summary', '')}\n"
            f"Candidate Skill Categories: {json.dumps(skill_categories)}\n"
            f"Candidate Skills: {json.dumps(base_data.get('skills', {}))}\n"
        )

        response = await llm_router.complete(
            prompt=prompt,
            system="You are a precise, factual resume tailoring assistant. Output valid JSON only.",
            task="resume_tailor",
            temperature=0.0,
        )

        tailored = copy.deepcopy(base_data)
        if response.success and response.text:
            parsed = self._parse_llm_json(response.text)
            if parsed:
                if isinstance(parsed.get("headline"), str) and parsed["headline"].strip():
                    tailored["headline"] = parsed["headline"].strip()[:160]
                if isinstance(parsed.get("summary"), str) and len(parsed["summary"].strip()) > 40:
                    tailored["summary"] = parsed["summary"].strip()[:800]
                if isinstance(parsed.get("skill_order"), list):
                    tailored["skills"] = self._reorder_skills(
                        base_data.get("skills", {}),
                        parsed["skill_order"],
                    )

        cache_manager.set(
            "resume_tailor",
            cache_key,
            json.dumps(tailored, ensure_ascii=False).encode("utf-8"),
            ttl_seconds=settings.cache.llm_response_ttl_seconds,
            content_hash=cache_key,
        )
        return tailored

    @staticmethod
    def _parse_llm_json(raw: str) -> Optional[Dict[str, Any]]:
        cleaned = raw.strip()
        cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned)
        cleaned = re.sub(r"\s*```$", "", cleaned)
        try:
            data = json.loads(cleaned)
            return data if isinstance(data, dict) else None
        except Exception:
            match = re.search(r"\{.*\}", cleaned, re.DOTALL)
            if match:
                try:
                    data = json.loads(match.group(0))
                    return data if isinstance(data, dict) else None
                except Exception:
                    return None
        return None

    @staticmethod
    def _reorder_skills(
        skills: Dict[str, List[str]],
        preferred_order: List[str],
    ) -> Dict[str, List[str]]:
        """Reorder existing skill categories without adding or removing any."""
        reordered: Dict[str, List[str]] = {}
        for cat in preferred_order:
            if cat in skills and cat not in reordered:
                reordered[cat] = skills[cat]
        for cat, items in skills.items():
            if cat not in reordered:
                reordered[cat] = items
        return reordered

    def render_html(self, resume_data: Dict[str, Any]) -> str:
        if not self.template_path.exists():
            raise FileNotFoundError(f"Resume template not found: {self.template_path}")
        template = Template(self.template_path.read_text(encoding="utf-8"))
        return template.render(**resume_data)

    async def render_pdf(
        self,
        resume_data: Dict[str, Any],
        output_path: Optional[Path] = None,
        page=None,
    ) -> Path:
        """Render tailored resume HTML to PDF using Playwright."""
        TAILORED_OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
        out = Path(output_path) if output_path else (TAILORED_OUTPUT_DIR / "Praneeth_Reddy_Ankey_Tailored.pdf")
        html = self.render_html(resume_data)

        if page is not None:
            await page.set_content(html, wait_until="load")
            await page.pdf(path=str(out), format="A4", print_background=True)
            return out

        from playwright.async_api import async_playwright

        async with async_playwright() as p:
            browser = await p.chromium.launch(headless=True)
            try:
                tmp_page = await browser.new_page()
                await tmp_page.set_content(html, wait_until="load")
                await tmp_page.pdf(path=str(out), format="A4", print_background=True)
            finally:
                await browser.close()
        return out


resume_tailor = ResumeTailor()
