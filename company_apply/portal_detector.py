"""
Portal Detector
Identifies which career portal platform a company website uses
(Workday, Greenhouse, Lever, SmartRecruiters, BambooHR, or generic).
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from enum import Enum
from typing import Optional


class PortalType(Enum):
    WORKDAY = "workday"
    GREENHOUSE = "greenhouse"
    LEVER = "lever"
    SMARTRECRUITERS = "smartrecruiters"
    BAMBOOHR = "bamboohr"
    ICIMS = "icims"
    TALEO = "taleo"
    SUCCESSFACTORS = "successfactors"
    GENERIC = "generic"


@dataclass
class PortalInfo:
    portal_type: PortalType
    confidence: float  # 0.0 - 1.0
    detected_by: str   # what signal matched


# ── URL-based detection patterns ─────────────────────────────────────────

_URL_PATTERNS: list[tuple[PortalType, re.Pattern, str]] = [
    (PortalType.WORKDAY,         re.compile(r"myworkdayjobs\.com|workday\.com|wd[0-9]+\.myworkday", re.I), "URL contains workday domain"),
    (PortalType.GREENHOUSE,      re.compile(r"greenhouse\.io|boards\.greenhouse", re.I),                    "URL contains greenhouse domain"),
    (PortalType.LEVER,           re.compile(r"lever\.co|jobs\.lever", re.I),                                "URL contains lever domain"),
    (PortalType.SMARTRECRUITERS, re.compile(r"smartrecruiters\.com|jobs\.smartrecruiters", re.I),            "URL contains smartrecruiters domain"),
    (PortalType.BAMBOOHR,        re.compile(r"bamboohr\.com", re.I),                                        "URL contains bamboohr domain"),
    (PortalType.ICIMS,           re.compile(r"icims\.com|careers-.*\.icims", re.I),                         "URL contains icims domain"),
    (PortalType.TALEO,           re.compile(r"taleo\.net|oracle.*cloud.*recruit", re.I),                    "URL contains taleo domain"),
    (PortalType.SUCCESSFACTORS,  re.compile(r"successfactors\.com|sap.*career", re.I),                     "URL contains successfactors domain"),
]


def detect_from_url(url: str) -> Optional[PortalInfo]:
    """Try to detect the portal type purely from the URL."""
    for portal_type, pattern, reason in _URL_PATTERNS:
        if pattern.search(url):
            return PortalInfo(
                portal_type=portal_type,
                confidence=0.95,
                detected_by=reason,
            )
    return None


# ── Page-content-based detection patterns ────────────────────────────────

_PAGE_SIGNALS: list[tuple[PortalType, list[str], str]] = [
    (PortalType.WORKDAY, [
        "wd-popup", "workday", "WDAY", "wday_app", "data-automation-id",
    ], "Page contains Workday DOM markers"),

    (PortalType.GREENHOUSE, [
        "greenhouse", "grnhse", "data-mapped", "gh_jid", "application_form",
    ], "Page contains Greenhouse DOM markers"),

    (PortalType.LEVER, [
        "lever-jobs-container", "lever-application", "lever.co",
        "postings-group", "posting-apply",
    ], "Page contains Lever DOM markers"),

    (PortalType.SMARTRECRUITERS, [
        "smartrecruiters", "smrtr", "st-apply-form",
    ], "Page contains SmartRecruiters DOM markers"),

    (PortalType.BAMBOOHR, [
        "BambooHR", "bamboohr", "fab-Field",
    ], "Page contains BambooHR DOM markers"),

    (PortalType.ICIMS, [
        "icims", "iCIMS", "icims_", "icimsApply",
    ], "Page contains iCIMS DOM markers"),
]


def detect_from_page_content(page_html: str) -> Optional[PortalInfo]:
    """Detect portal type from the page's HTML source or DOM text."""
    html_lower = page_html.lower()
    for portal_type, signals, reason in _PAGE_SIGNALS:
        matches = sum(1 for s in signals if s.lower() in html_lower)
        if matches >= 2:
            return PortalInfo(
                portal_type=portal_type,
                confidence=min(0.9, 0.5 + matches * 0.15),
                detected_by=reason,
            )
    return None


def detect_portal(url: str, page_html: str = "") -> PortalInfo:
    """
    Main entry point. Tries URL detection first, then falls back to page content.
    Returns GENERIC if nothing matches.
    """
    result = detect_from_url(url)
    if result:
        return result

    if page_html:
        result = detect_from_page_content(page_html)
        if result:
            return result

    return PortalInfo(
        portal_type=PortalType.GENERIC,
        confidence=0.0,
        detected_by="No known portal detected — using generic handler",
    )
