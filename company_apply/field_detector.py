"""
Field Detector
Scans a web page for form fields and classifies what each field is asking for
using keyword matching on labels, placeholders, names, and aria attributes.
No AI model — pure rule-based detection.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from enum import Enum
from typing import List, Optional


class FieldType(Enum):
    """What kind of information a form field is asking for."""
    # Identity
    FIRST_NAME = "first_name"
    LAST_NAME = "last_name"
    FULL_NAME = "full_name"
    EMAIL = "email"
    PHONE = "phone"
    PHONE_COUNTRY_CODE = "phone_country_code"

    # Location
    CITY = "city"
    STATE = "state"
    COUNTRY = "country"
    ZIP_CODE = "zip_code"
    ADDRESS = "address"

    # Professional
    CURRENT_COMPANY = "current_company"
    CURRENT_TITLE = "current_title"
    EXPERIENCE_YEARS = "experience_years"
    LINKEDIN = "linkedin"
    GITHUB = "github"
    PORTFOLIO = "portfolio"
    WEBSITE = "website"
    NOTICE_PERIOD = "notice_period"
    CURRENT_CTC = "current_ctc"
    EXPECTED_CTC = "expected_ctc"

    # Education
    DEGREE = "degree"
    DEGREE_FIELD = "degree_field"
    UNIVERSITY = "university"
    GRADUATION_YEAR = "graduation_year"

    # Resume / Cover Letter
    RESUME_UPLOAD = "resume_upload"
    COVER_LETTER = "cover_letter"
    COVER_LETTER_UPLOAD = "cover_letter_upload"

    # Work Authorization
    AUTHORIZED_TO_WORK = "authorized_to_work"
    VISA_SPONSORSHIP = "visa_sponsorship"

    # Diversity (EEO)
    GENDER = "gender"
    VETERAN_STATUS = "veteran_status"
    DISABILITY_STATUS = "disability_status"
    ETHNICITY = "ethnicity"

    # Misc
    WILLING_TO_RELOCATE = "willing_to_relocate"
    AVAILABLE_START_DATE = "available_start_date"
    WORK_TYPE = "work_type"
    HEAR_ABOUT = "hear_about"
    SALARY_EXPECTATION = "salary_expectation"
    SKILLS = "skills"

    UNKNOWN = "unknown"


@dataclass
class DetectedField:
    """A form field found on the page with its classification."""
    field_type: FieldType
    element_selector: str       # CSS selector to target this element
    element_tag: str            # input, select, textarea, file
    input_type: str             # text, email, tel, file, number, etc.
    label_text: str             # the label text found
    placeholder: str            # placeholder attribute
    name_attr: str              # name attribute
    id_attr: str                # id attribute
    is_required: bool           # required attribute / asterisk
    confidence: float           # 0.0 - 1.0
    current_value: str = ""     # pre-filled value if any
    options: List[str] = field(default_factory=list)  # for select/radio


# ── Keyword → FieldType mapping ──────────────────────────────────────────
# Order matters: more specific patterns first to avoid false positives.

_FIELD_RULES: list[tuple[FieldType, list[str]]] = [
    # Resume / file upload
    (FieldType.RESUME_UPLOAD, [
        "resume", "cv", "curriculum vitae", "upload resume", "attach resume",
        "upload cv", "attach cv",
    ]),
    (FieldType.COVER_LETTER_UPLOAD, [
        "cover letter upload", "attach cover letter", "upload cover letter",
    ]),
    (FieldType.COVER_LETTER, [
        "cover letter", "coverletter",
    ]),

    # Identity — order matters: first_name before full_name
    (FieldType.FIRST_NAME, [
        "first name", "first_name", "firstname", "given name", "fname",
    ]),
    (FieldType.LAST_NAME, [
        "last name", "last_name", "lastname", "family name", "surname", "lname",
    ]),
    (FieldType.FULL_NAME, [
        "full name", "full_name", "fullname", "your name", "candidate name",
        "applicant name", "legal name",
    ]),
    (FieldType.EMAIL, [
        "email", "e-mail", "email address", "e-mail address",
    ]),
    (FieldType.PHONE_COUNTRY_CODE, [
        "country code", "phone code", "dialing code",
    ]),
    (FieldType.PHONE, [
        "phone", "mobile", "telephone", "contact number", "phone number",
        "cell", "mobile number",
    ]),

    # Location
    (FieldType.ADDRESS, [
        "address", "street address", "mailing address", "street",
    ]),
    (FieldType.CITY, [
        "city", "current city", "town",
    ]),
    (FieldType.STATE, [
        "state", "province", "region",
    ]),
    (FieldType.ZIP_CODE, [
        "zip", "zip code", "zipcode", "postal code", "postalcode", "pincode", "pin code",
    ]),
    (FieldType.COUNTRY, [
        "country", "nation",
    ]),

    # Professional — specific patterns first
    (FieldType.LINKEDIN, [
        "linkedin", "linked in", "linkedin url", "linkedin profile",
    ]),
    (FieldType.GITHUB, [
        "github", "git hub", "github url", "github profile",
    ]),
    (FieldType.PORTFOLIO, [
        "portfolio", "portfolio url", "portfolio link", "personal website",
        "work samples",
    ]),
    (FieldType.WEBSITE, [
        "website", "web site", "personal site", "url", "blog",
    ]),
    (FieldType.CURRENT_COMPANY, [
        "current company", "current employer", "present company",
        "company name", "employer",
    ]),
    (FieldType.CURRENT_TITLE, [
        "current title", "job title", "current role", "current designation",
        "current position", "designation",
    ]),
    (FieldType.NOTICE_PERIOD, [
        "notice period", "notice_period", "noticeperiod",
    ]),
    (FieldType.CURRENT_CTC, [
        "current ctc", "current salary", "current compensation",
        "present ctc", "present salary", "current_ctc",
    ]),
    (FieldType.EXPECTED_CTC, [
        "expected ctc", "expected salary", "desired salary",
        "expected compensation", "salary expectation", "expected_ctc",
    ]),
    (FieldType.SALARY_EXPECTATION, [
        "salary", "compensation", "pay", "ctc", "lpa", "package",
    ]),
    (FieldType.EXPERIENCE_YEARS, [
        "experience", "years of experience", "total experience",
        "work experience", "exp", "yrs",
    ]),

    # Education
    (FieldType.DEGREE, [
        "degree", "highest degree", "qualification", "education level",
    ]),
    (FieldType.DEGREE_FIELD, [
        "field of study", "major", "specialization", "branch",
        "area of study", "concentration",
    ]),
    (FieldType.UNIVERSITY, [
        "university", "college", "school", "institution", "alma mater",
    ]),
    (FieldType.GRADUATION_YEAR, [
        "graduation year", "year of graduation", "grad year",
        "passing year", "year of passing", "completion year",
    ]),

    # Work Authorization
    (FieldType.AUTHORIZED_TO_WORK, [
        "authorized to work", "work authorization", "legally authorized",
        "right to work", "eligible to work", "work permit",
    ]),
    (FieldType.VISA_SPONSORSHIP, [
        "visa sponsorship", "sponsorship", "require visa",
        "need sponsorship", "immigration sponsorship",
    ]),

    # Diversity / EEO
    (FieldType.GENDER, [
        "gender", "sex", "gender identity",
    ]),
    (FieldType.VETERAN_STATUS, [
        "veteran", "military", "armed forces",
    ]),
    (FieldType.DISABILITY_STATUS, [
        "disability", "disabled", "handicap", "differently abled",
    ]),
    (FieldType.ETHNICITY, [
        "ethnicity", "race", "ethnic background",
    ]),

    # Misc
    (FieldType.WILLING_TO_RELOCATE, [
        "relocate", "relocation", "willing to relocate", "open to relocation",
    ]),
    (FieldType.AVAILABLE_START_DATE, [
        "start date", "available from", "earliest start", "joining date",
        "date of joining", "availability",
    ]),
    (FieldType.WORK_TYPE, [
        "work type", "employment type", "full time", "full-time",
        "part time", "contract",
    ]),
    (FieldType.HEAR_ABOUT, [
        "how did you hear", "hear about", "source", "referral",
        "how did you find", "where did you hear",
    ]),
    (FieldType.SKILLS, [
        "skills", "key skills", "technical skills", "core competencies",
    ]),
]


def classify_field(
    label: str = "",
    placeholder: str = "",
    name_attr: str = "",
    id_attr: str = "",
    input_type: str = "",
    aria_label: str = "",
) -> tuple[FieldType, float]:
    """
    Classify a single form field based on its metadata.
    Returns (FieldType, confidence).
    """
    # Combine all signals into one searchable string
    combined = " ".join([
        label.lower(),
        placeholder.lower(),
        name_attr.lower().replace("_", " ").replace("-", " "),
        id_attr.lower().replace("_", " ").replace("-", " "),
        aria_label.lower(),
    ])

    # Quick input-type shortcuts
    if input_type == "email":
        return FieldType.EMAIL, 0.95
    if input_type == "tel":
        return FieldType.PHONE, 0.90
    if input_type == "file":
        # Determine if it's resume or cover letter
        if any(kw in combined for kw in ["cover letter", "coverletter"]):
            return FieldType.COVER_LETTER_UPLOAD, 0.90
        return FieldType.RESUME_UPLOAD, 0.90
    if input_type == "url":
        # Try to narrow down
        if "linkedin" in combined:
            return FieldType.LINKEDIN, 0.90
        if "github" in combined:
            return FieldType.GITHUB, 0.90
        if "portfolio" in combined:
            return FieldType.PORTFOLIO, 0.90
        return FieldType.WEBSITE, 0.70

    # Walk through rules
    for field_type, keywords in _FIELD_RULES:
        for kw in keywords:
            if kw in combined:
                # Higher confidence if keyword is in the label (most reliable signal)
                confidence = 0.90 if kw in label.lower() else 0.75
                return field_type, confidence

    return FieldType.UNKNOWN, 0.0


def build_selector(tag: str, id_attr: str, name_attr: str, idx: int) -> str:
    """Build a CSS selector to uniquely target this element."""
    if id_attr:
        return f"#{id_attr}"
    if name_attr:
        return f"{tag}[name='{name_attr}']"
    return f"{tag}:nth-of-type({idx + 1})"
