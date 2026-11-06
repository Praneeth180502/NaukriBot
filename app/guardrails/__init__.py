"""
app.guardrails — stdlib-only safety layer.

Public API:
    from app.guardrails import get_pipeline, guardrail
    from app.guardrails import GuardrailViolation, Severity, ScanReport
"""
from __future__ import annotations

from app.guardrails.base import GuardrailViolation, Severity, Validation
from app.guardrails.decorators import guardrail
from app.guardrails.job_safety_scanner import (
    ApplicationQuestionGuard,
    JobSafetyScanner,
    QuestionDecision,
    ScanReport,
)
from app.guardrails.pii_redactor import PIIRedactor, RedactionResult
from app.guardrails.pipeline import GuardrailPipeline, get_pipeline, reset_pipeline

__all__ = [
    "get_pipeline",
    "reset_pipeline",
    "GuardrailPipeline",
    "guardrail",
    "GuardrailViolation",
    "Severity",
    "Validation",
    "ScanReport",
    "JobSafetyScanner",
    "ApplicationQuestionGuard",
    "QuestionDecision",
    "PIIRedactor",
    "RedactionResult",
]
