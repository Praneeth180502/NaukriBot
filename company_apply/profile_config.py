"""
User Profile Configuration for Company Portal Auto-Apply.

Priority order for profile loading:
  1. profile.json  (created by running: python -m company_apply.setup_wizard)
  2. Hardcoded defaults in ApplicantProfile below (fallback only)

Run the setup wizard once to create your profile:
    python -m company_apply.setup_wizard
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import List, Optional, Dict

# Where the setup wizard saves your profile
_WIZARD_PROFILE_PATH = Path(__file__).parent / "profile.json"


# ── Documents dataclass ───────────────────────────────────────────────────

@dataclass
class Documents:
    """
    File paths for every document the user might need to upload.
    Set to None if the document is not available — those uploads will be skipped.
    """
    resume:                 Optional[str] = None   # Primary resume / CV
    cover_letter:           Optional[str] = None   # Cover letter file (PDF/DOCX/TXT)
    marksheet_10th:         Optional[str] = None   # 10th grade marksheet
    marksheet_12th:         Optional[str] = None   # 12th grade / intermediate marksheet
    degree_certificate:     Optional[str] = None   # Degree / graduation certificate
    consolidated_marksheet: Optional[str] = None   # B.Tech consolidated marksheet
    semester_marksheets:    Optional[str] = None   # Semester-wise marksheets (combined PDF)
    aadhar:                 Optional[str] = None   # Aadhar card
    pan_card:               Optional[str] = None   # PAN card
    passport:               Optional[str] = None   # Passport
    offer_letter:           Optional[str] = None   # Previous employer offer letter
    experience_certificate: Optional[str] = None   # Experience certificate
    relieving_letter:       Optional[str] = None   # Relieving letter
    salary_slips:           Optional[str] = None   # Salary slips
    portfolio:              Optional[str] = None   # Portfolio PDF / work samples

    def get(self, doc_type: str) -> Optional[str]:
        """Return the path for a document type, or None if not available."""
        return getattr(self, doc_type, None)

    def exists(self, doc_type: str) -> bool:
        """Return True if the document path is set AND the file actually exists."""
        path = self.get(doc_type)
        return path is not None and Path(path).exists()

    def available(self) -> Dict[str, str]:
        """Return dict of {doc_type: path} for all documents that exist on disk."""
        result = {}
        for key, val in self.__dict__.items():
            if val and Path(val).exists():
                result[key] = val
        return result

    @classmethod
    def from_dict(cls, data: dict) -> "Documents":
        return cls(**{k: v for k, v in data.items() if k in cls.__dataclass_fields__})


@dataclass
class ApplicantProfile:
    """All personal data needed to fill company application forms."""

    # ── Identity ──────────────────────────────────────────────────────────
    first_name: str = "Praneeth"
    last_name: str = "Kumar"
    full_name: str = ""  # auto-built if empty
    email: str = "praneeth@example.com"
    phone: str = "+91-9876543210"
    phone_country_code: str = "+91"
    phone_number: str = "9876543210"  # without country code

    # ── Location ──────────────────────────────────────────────────────────
    current_city: str = "Hyderabad"
    current_state: str = "Telangana"
    country: str = "India"
    zip_code: str = "500001"
    address: str = "Hyderabad, Telangana, India"
    willing_to_relocate: bool = True

    # ── Professional ──────────────────────────────────────────────────────
    total_experience_years: float = 1.0
    current_company: str = ""
    current_title: str = "Software Developer"
    notice_period_days: int = 0  # 0 = immediate
    current_ctc_lpa: str = "4"
    expected_ctc_lpa: str = "6"
    linkedin_url: str = ""
    github_url: str = ""
    portfolio_url: str = ""

    # ── Education ─────────────────────────────────────────────────────────
    highest_degree: str = "B.Tech"
    degree_field: str = "Computer Science"
    university: str = ""
    graduation_year: str = "2024"

    # ── Resume & Documents ────────────────────────────────────────────────
    resume_path: str = "data/resume.pdf"    # shortcut — same as documents.resume
    cover_letter_path: str = ""             # shortcut — same as documents.cover_letter
    cover_letter: str = ""                  # cover letter body text (used if no file)
    documents: Documents = field(default_factory=Documents)

    # ── Skills ────────────────────────────────────────────────────────────
    primary_skills: List[str] = field(default_factory=lambda: [
        "Python", "JavaScript", "React", "FastAPI", "SQL",
    ])

    # ── Work Authorization ────────────────────────────────────────────────
    authorized_to_work: bool = True
    require_visa_sponsorship: bool = False

    # ── Diversity (optional — leave empty to skip) ────────────────────────
    gender: str = ""
    veteran_status: str = ""
    disability_status: str = ""
    ethnicity: str = ""

    # ── Preferred Answers ─────────────────────────────────────────────────
    willing_to_travel: bool = True
    willing_to_work_onsite: bool = True
    available_start_date: str = "Immediately"
    preferred_work_type: str = "Full-time"
    hear_about_source: str = "Job Portal"

    def __post_init__(self):
        if not self.full_name:
            self.full_name = f"{self.first_name} {self.last_name}".strip()

    def resume_exists(self) -> bool:
        return Path(self.resume_path).exists()


# ── Loaders ───────────────────────────────────────────────────────────────

def load_profile(data: dict | None = None) -> ApplicantProfile:
    """Create an ApplicantProfile from a dict. Returns defaults if None."""
    if data is None:
        return ApplicantProfile()

    # Extract and deserialise nested 'documents' dict separately
    raw = {k: v for k, v in data.items() if k in ApplicantProfile.__dataclass_fields__}
    if "documents" in data and isinstance(data["documents"], dict):
        raw["documents"] = Documents.from_dict(data["documents"])

    profile = ApplicantProfile(**raw)

    # Sync resume_path shortcut: prefer documents.resume if resume_path is still default
    if profile.documents.resume and profile.resume_path in ("data/resume.pdf", ""):
        profile.resume_path = profile.documents.resume

    # Sync cover_letter_path shortcut
    if profile.documents.cover_letter and not profile.cover_letter_path:
        profile.cover_letter_path = profile.documents.cover_letter

    return profile


def load_wizard_profile() -> ApplicantProfile:
    """
    Load profile saved by setup_wizard.py.
    If profile.json doesn't exist yet, launch the wizard automatically.
    """
    if _WIZARD_PROFILE_PATH.exists():
        try:
            data = json.loads(_WIZARD_PROFILE_PATH.read_text(encoding="utf-8"))
            return load_profile(data)
        except Exception as e:
            print(f"⚠  Could not read profile.json ({e}), using defaults.")
            return ApplicantProfile()
    else:
        print("\n⚠  No profile found. Running setup wizard...\n")
        _run_wizard_now()
        # After wizard completes, load the saved profile
        if _WIZARD_PROFILE_PATH.exists():
            data = json.loads(_WIZARD_PROFILE_PATH.read_text(encoding="utf-8"))
            return load_profile(data)
        return ApplicantProfile()


def _run_wizard_now():
    """Import and run the wizard inline (avoids circular import)."""
    try:
        from company_apply.setup_wizard import main as wizard_main
        wizard_main()
    except Exception as e:
        print(f"Wizard error: {e}")

