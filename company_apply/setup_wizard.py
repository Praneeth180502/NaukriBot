"""
Interactive Setup Wizard
Runs once in the terminal and collects all user details needed to fill
company application forms. Saves answers to profile.json.

Run with:
    python -m company_apply.setup_wizard
"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path
from typing import Any, Optional

PROFILE_PATH = Path(__file__).parent / "profile.json"


# ── ANSI colours (works on Windows 10+ terminals) ────────────────────────

class C:
    RESET   = "\033[0m"
    BOLD    = "\033[1m"
    CYAN    = "\033[96m"
    GREEN   = "\033[92m"
    YELLOW  = "\033[93m"
    RED     = "\033[91m"
    DIM     = "\033[2m"
    BLUE    = "\033[94m"


def _h(text: str) -> str:
    """Header style."""
    return f"{C.BOLD}{C.CYAN}{text}{C.RESET}"


def _q(text: str) -> str:
    """Question style."""
    return f"{C.BOLD}{text}{C.RESET}"


def _hint(text: str) -> str:
    """Hint / example style."""
    return f"{C.DIM}  {text}{C.RESET}"


def _ok(text: str) -> str:
    return f"{C.GREEN}✔  {text}{C.RESET}"


def _warn(text: str) -> str:
    return f"{C.YELLOW}⚠  {text}{C.RESET}"


# ── Input helpers ─────────────────────────────────────────────────────────

def ask(
    prompt: str,
    default: str = "",
    hint: str = "",
    required: bool = False,
    secret: bool = False,
) -> str:
    """Prompt the user for a string value."""
    default_label = f"  [{C.DIM}default: {default}{C.RESET}]" if default else ""
    if hint:
        print(_hint(hint))
    while True:
        try:
            if secret:
                import getpass
                value = getpass.getpass(f"  {_q(prompt)}{default_label}: ").strip()
            else:
                value = input(f"  {_q(prompt)}{default_label}: ").strip()
        except (EOFError, KeyboardInterrupt):
            print("\nSetup cancelled.")
            sys.exit(0)

        if not value and default:
            return default
        if not value and required:
            print(f"  {C.RED}This field is required.{C.RESET}")
            continue
        return value


def ask_yn(prompt: str, default: bool = True) -> bool:
    """Yes/No question."""
    label = "(Y/n)" if default else "(y/N)"
    default_str = "Y" if default else "N"
    ans = ask(prompt, default=default_str).lower()
    return ans in ("y", "yes", "1", "true")


def ask_int(prompt: str, default: int = 0, hint: str = "") -> int:
    """Integer question."""
    while True:
        raw = ask(prompt, default=str(default), hint=hint)
        try:
            return int(raw)
        except ValueError:
            print(f"  {C.RED}Please enter a whole number.{C.RESET}")


def ask_float(prompt: str, default: float = 0.0, hint: str = "") -> float:
    """Float question."""
    while True:
        raw = ask(prompt, default=str(default), hint=hint)
        try:
            return float(raw)
        except ValueError:
            print(f"  {C.RED}Please enter a number (e.g. 1.5).{C.RESET}")


def ask_choice(prompt: str, choices: list[str], default: str = "") -> str:
    """Pick from a numbered list."""
    print(f"  {_q(prompt)}")
    for i, c in enumerate(choices, 1):
        marker = f"{C.GREEN}►{C.RESET}" if c == default else " "
        print(f"    {marker} {i}. {c}")
    while True:
        raw = ask(f"Enter number (1-{len(choices)})", default=str(choices.index(default) + 1) if default in choices else "1")
        try:
            idx = int(raw) - 1
            if 0 <= idx < len(choices):
                return choices[idx]
        except ValueError:
            pass
        print(f"  {C.RED}Please enter a number between 1 and {len(choices)}.{C.RESET}")


def section(title: str):
    print(f"\n{C.BOLD}{C.BLUE}{'─' * 55}{C.RESET}")
    print(f"{C.BOLD}{C.BLUE}  {title}{C.RESET}")
    print(f"{C.BOLD}{C.BLUE}{'─' * 55}{C.RESET}")


# ── Wizard ────────────────────────────────────────────────────────────────

def run_wizard(existing: dict | None = None) -> dict:
    """
    Run the interactive setup wizard.
    If `existing` is provided, uses those values as defaults (edit mode).
    Returns the completed profile dict.
    """
    e = existing or {}

    os.system("cls" if os.name == "nt" else "clear")
    print(f"""
{C.BOLD}{C.CYAN}╔══════════════════════════════════════════════════════╗
║     Company Auto-Apply — Profile Setup Wizard        ║
║  Your details are saved locally and never shared.    ║
╚══════════════════════════════════════════════════════╝{C.RESET}
""")
    print("  Answer each question. Press Enter to keep the default value.\n")

    profile: dict[str, Any] = {}

    # ── Identity ─────────────────────────────────────────────────────────
    section("1 / 7  ·  Personal Details")

    profile["first_name"] = ask(
        "First name", default=e.get("first_name", ""), required=True,
    )
    profile["last_name"] = ask(
        "Last name", default=e.get("last_name", ""), required=True,
    )
    profile["full_name"] = f"{profile['first_name']} {profile['last_name']}"

    profile["email"] = ask(
        "Email address", default=e.get("email", ""), required=True,
        hint="This will be used as your login/contact email on application forms",
    )
    profile["phone"] = ask(
        "Mobile number (with country code)",
        default=e.get("phone", "+91-"),
        hint="Example: +91-9876543210",
    )
    # Split country code + number
    phone_raw = profile["phone"].replace(" ", "")
    if phone_raw.startswith("+"):
        profile["phone_country_code"] = "+" + phone_raw.split("-")[0].lstrip("+") if "-" in phone_raw else "+91"
        profile["phone_number"] = phone_raw.split("-")[-1] if "-" in phone_raw else phone_raw.lstrip("+91")
    else:
        profile["phone_country_code"] = "+91"
        profile["phone_number"] = phone_raw

    # ── Location ─────────────────────────────────────────────────────────
    section("2 / 7  ·  Location")

    profile["current_city"] = ask(
        "Current city", default=e.get("current_city", "Hyderabad"),
    )
    profile["current_state"] = ask(
        "Current state", default=e.get("current_state", "Telangana"),
    )
    profile["country"] = ask(
        "Country", default=e.get("country", "India"),
    )
    profile["zip_code"] = ask(
        "PIN / ZIP code", default=e.get("zip_code", ""),
    )
    profile["address"] = ask(
        "Full address (optional)", default=e.get("address", ""),
        hint="Used for address fields on forms",
    )
    profile["willing_to_relocate"] = ask_yn(
        "Willing to relocate?", default=e.get("willing_to_relocate", True),
    )

    # ── Professional ─────────────────────────────────────────────────────
    section("3 / 7  ·  Professional Details")

    profile["total_experience_years"] = ask_float(
        "Total years of experience",
        default=e.get("total_experience_years", 0.0),
        hint="Examples: 0 (fresher), 1.5, 2, 3",
    )
    profile["current_company"] = ask(
        "Current company (leave empty if unemployed / fresher)",
        default=e.get("current_company", ""),
    )
    profile["current_title"] = ask(
        "Current job title / designation",
        default=e.get("current_title", "Software Developer"),
    )
    profile["notice_period_days"] = ask_int(
        "Notice period (in days, 0 = immediate)",
        default=e.get("notice_period_days", 0),
        hint="0 means you can join immediately",
    )
    profile["current_ctc_lpa"] = ask(
        "Current CTC (in LPA, e.g. 4)",
        default=str(e.get("current_ctc_lpa", "0")),
    )
    profile["expected_ctc_lpa"] = ask(
        "Expected CTC (in LPA, e.g. 6)",
        default=str(e.get("expected_ctc_lpa", "")),
    )
    profile["available_start_date"] = ask(
        "Available to start from",
        default=e.get("available_start_date", "Immediately"),
        hint="Examples: Immediately, 2 weeks, 1 month",
    )

    # ── Online Profiles ───────────────────────────────────────────────────
    section("4 / 7  ·  Online Profiles (optional)")

    profile["linkedin_url"] = ask(
        "LinkedIn profile URL",
        default=e.get("linkedin_url", ""),
        hint="https://www.linkedin.com/in/yourname",
    )
    profile["github_url"] = ask(
        "GitHub profile URL",
        default=e.get("github_url", ""),
        hint="https://github.com/yourusername",
    )
    profile["portfolio_url"] = ask(
        "Portfolio / personal website URL",
        default=e.get("portfolio_url", ""),
    )

    # ── Education ─────────────────────────────────────────────────────────
    section("5 / 7  ·  Education")

    profile["highest_degree"] = ask_choice(
        "Highest degree",
        choices=["B.Tech / B.E.", "B.Sc", "BCA", "MCA", "M.Tech / M.E.", "MBA", "M.Sc", "PhD", "Diploma", "12th / Intermediate"],
        default=e.get("highest_degree", "B.Tech / B.E."),
    )
    profile["degree_field"] = ask(
        "Field / branch of study",
        default=e.get("degree_field", "Computer Science"),
        hint="E.g. Computer Science, Electronics, Information Technology",
    )
    profile["university"] = ask(
        "University / college name",
        default=e.get("university", ""),
    )
    profile["graduation_year"] = ask(
        "Year of graduation / passing",
        default=e.get("graduation_year", "2024"),
    )

    # ── Resume ────────────────────────────────────────────────────────────
    section("6 / 7  ·  Resume")

    while True:
        resume_path = ask(
            "Path to your resume PDF",
            default=e.get("resume_path", "data/resume.pdf"),
            hint="Relative or absolute path to your PDF file",
        )
        if Path(resume_path).exists():
            print(_ok(f"Resume found: {resume_path}"))
            profile["resume_path"] = resume_path
            break
        else:
            print(_warn(f"File not found: {resume_path}"))
            skip = ask_yn("Skip for now and continue?", default=False)
            if skip:
                profile["resume_path"] = resume_path
                break

    profile["cover_letter"] = ask(
        "Cover letter text (optional, leave empty to skip)",
        default=e.get("cover_letter", ""),
        hint="A short paragraph about yourself. Leave empty to skip cover letter fields.",
    )

    # ── Work Authorization & Diversity ─────────────────────────────────────
    section("7 / 7  ·  Work Authorization & Diversity")

    profile["authorized_to_work"] = ask_yn(
        "Are you legally authorized to work in India?",
        default=e.get("authorized_to_work", True),
    )
    profile["require_visa_sponsorship"] = ask_yn(
        "Do you require visa sponsorship?",
        default=e.get("require_visa_sponsorship", False),
    )
    profile["willing_to_travel"] = ask_yn(
        "Willing to travel for work?",
        default=e.get("willing_to_travel", True),
    )
    profile["preferred_work_type"] = ask_choice(
        "Preferred work type",
        choices=["Full-time", "Part-time", "Contract", "Internship"],
        default=e.get("preferred_work_type", "Full-time"),
    )

    print(f"\n  {C.DIM}The following diversity fields are optional and used only when forms ask.{C.RESET}")
    fill_diversity = ask_yn("Fill in diversity fields (EEO)?", default=False)
    if fill_diversity:
        profile["gender"] = ask_choice(
            "Gender",
            choices=["Male", "Female", "Non-binary", "Prefer not to say"],
            default=e.get("gender", "Prefer not to say"),
        )
        profile["veteran_status"] = ask_choice(
            "Veteran status",
            choices=["No", "Yes", "Prefer not to say"],
            default=e.get("veteran_status", "No"),
        )
        profile["disability_status"] = ask_choice(
            "Disability status",
            choices=["No", "Yes", "Prefer not to say"],
            default=e.get("disability_status", "No"),
        )
    else:
        profile.setdefault("gender", e.get("gender", "Prefer not to say"))
        profile.setdefault("veteran_status", e.get("veteran_status", "Prefer not to say"))
        profile.setdefault("disability_status", e.get("disability_status", "Prefer not to say"))

    # Misc defaults
    profile["ethnicity"] = e.get("ethnicity", "Prefer not to say")
    profile["hear_about_source"] = e.get("hear_about_source", "Job Portal")
    profile["primary_skills"] = e.get("primary_skills", [])

    # ── Skills ────────────────────────────────────────────────────────────
    print()
    skills_raw = ask(
        "Your top skills (comma-separated)",
        default=", ".join(e.get("primary_skills", [])) or "Python, JavaScript",
        hint="E.g. Python, React, FastAPI, SQL, Docker",
    )
    profile["primary_skills"] = [s.strip() for s in skills_raw.split(",") if s.strip()]

    return profile


# ── Save / Load ───────────────────────────────────────────────────────────

def save_profile(profile: dict):
    PROFILE_PATH.parent.mkdir(parents=True, exist_ok=True)
    PROFILE_PATH.write_text(json.dumps(profile, indent=2, ensure_ascii=False), encoding="utf-8")


def load_profile() -> dict | None:
    if PROFILE_PATH.exists():
        try:
            return json.loads(PROFILE_PATH.read_text(encoding="utf-8"))
        except Exception:
            return None
    return None


# ── Review before saving ──────────────────────────────────────────────────

def review_and_confirm(profile: dict) -> bool:
    print(f"\n{_h('  ─── Review your profile ───')}\n")
    rows = [
        ("Name",             profile.get("full_name", "")),
        ("Email",            profile.get("email", "")),
        ("Phone",            profile.get("phone", "")),
        ("City",             profile.get("current_city", "")),
        ("Experience",       f"{profile.get('total_experience_years', 0)} years"),
        ("Current company",  profile.get("current_company", "(none)") or "(none/fresher)"),
        ("Notice period",    f"{profile.get('notice_period_days', 0)} days"),
        ("Current CTC",      f"{profile.get('current_ctc_lpa', '?')} LPA"),
        ("Expected CTC",     f"{profile.get('expected_ctc_lpa', '?')} LPA"),
        ("Degree",           profile.get("highest_degree", "")),
        ("Graduation year",  profile.get("graduation_year", "")),
        ("Resume",           profile.get("resume_path", "")),
        ("LinkedIn",         profile.get("linkedin_url", "") or "(not set)"),
        ("GitHub",           profile.get("github_url", "") or "(not set)"),
        ("Skills",           ", ".join(profile.get("primary_skills", []))),
    ]
    for label, value in rows:
        print(f"  {C.BOLD}{label:20s}{C.RESET} {value}")
    print()
    return ask_yn("Save this profile?", default=True)


# ── Entry point ───────────────────────────────────────────────────────────

def main():
    existing = load_profile()
    if existing:
        print(f"\n{_warn('Existing profile found at:')} {PROFILE_PATH}")
        edit = ask_yn("Edit / update your existing profile?", default=True)
        if not edit:
            print(_ok("Using existing profile. Exiting."))
            return

    profile = run_wizard(existing)

    if review_and_confirm(profile):
        save_profile(profile)
        print(f"\n{_ok(f'Profile saved to: {PROFILE_PATH}')}")
        print(f"\n  {C.DIM}Run your first apply with:{C.RESET}")
        print(f"  {C.CYAN}python -m company_apply.run --url \"<company career URL>\"{C.RESET}\n")
    else:
        print("\n  Profile not saved. Run setup again when ready.\n")


if __name__ == "__main__":
    main()
