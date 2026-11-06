"""
GuardrailPipeline: the one object the rest of the app talks to.

    from app.guardrails import get_pipeline
    g = get_pipeline()

    g.scan_job(...)                  -> ScanReport     (before storing / alerting on a job)
    g.prepare_for_ai(text, "job")    -> safe text      (before embedding / any LLM)
    g.prepare_resume_for_ai(text)    -> safe text
    g.check_outgoing(text)           -> safe text      (before Telegram)
    g.questions.screen(question)     -> QuestionDecision
    g.questions.screen_answer(ans)   -> ans or raises
"""
from __future__ import annotations

import re
from types import SimpleNamespace
from typing import Iterable, Optional

from app.guardrails._log import logger
from app.guardrails.audit import AuditLog
from app.guardrails.base import GuardrailViolation, Severity
from app.guardrails.content_filter import ContentFilter
from app.guardrails.job_safety_scanner import ApplicationQuestionGuard, JobSafetyScanner, ScanReport
from app.guardrails.output_validator import OutputValidator
from app.guardrails.pii_redactor import PIIRedactor
from app.guardrails.rate_limiter import RateLimiter


def _load_config():
    try:
        from app.core.config import settings
        return settings.guardrails
    except Exception:
        return SimpleNamespace(
            enabled=True, block_threshold=60, warn_threshold=25, max_text_chars=8000,
            allowed_apply_domains=["naukri.com"], extra_blocked_terms=[], rate_limits={},
            audit_log_path="data/logs/guardrail_audit.jsonl", state_path="data/cache/rate_limits.json",
        )


class GuardrailPipeline:
    def __init__(self, config=None, *, redactor: Optional[PIIRedactor] = None, limiter: Optional[RateLimiter] = None):
        cfg = config or _load_config()
        self.cfg = cfg
        self.enabled = bool(cfg.enabled)
        self.redactor = redactor or PIIRedactor.from_environment()
        self.limiter = limiter or RateLimiter(limits=cfg.rate_limits or None, state_path=cfg.state_path)
        self.validator = OutputValidator(cfg.allowed_apply_domains, self.redactor)
        self.filter = ContentFilter(cfg.max_text_chars, cfg.extra_blocked_terms)
        self.scanner = JobSafetyScanner(cfg.block_threshold, cfg.warn_threshold, self.redactor)
        self.questions = ApplicationQuestionGuard(self.scanner, self.redactor)
        self.audit = AuditLog(cfg.audit_log_path, self.redactor)

    # ── jobs ─────────────────────────────────────────────────────────────
    def scan_job(self, title: str = "", company: str = "", description: str = "", skills: Iterable[str] = ()) -> ScanReport:
        if not self.enabled:
            return ScanReport()
        report = self.scanner.scan_job(title, company, description, skills)
        if report.verdict != "safe":
            sev = Severity.HIGH if report.blocked else Severity.MEDIUM
            self.audit.record(
                "job_scan", sev, f"{report.verdict.upper()}: {title} @ {company}",
                risk=report.risk_score, categories=sorted(report.categories),
                findings=[f"{f.category}: {f.excerpt}" for f in report.findings],
            )
            log = logger.warning
            log(f"[guardrail] job {report.verdict.upper()} '{title}' @ {company}: {report.summary()} (risk {report.risk_score})")
        return report

    # ── inputs to AI ─────────────────────────────────────────────────────
    def prepare_for_ai(self, text: str, kind: str = "job", *, rate: Optional[str] = None, extra_terms: Iterable[str] = ()) -> str:
        """Scan -> neutralize injections -> normalize -> redact PII/secrets -> (optional) rate-limit."""
        if not self.enabled:
            return text or ""
        raw = text or ""
        if kind == "job":
            report = self.scanner.scan_text(raw)
            if report.blocked:
                self.audit.record("unsafe_ai_input", Severity.HIGH, "Blocked job text before AI", categories=sorted(report.categories))
                exc = GuardrailViolation("unsafe_input", f"Job text blocked: {report.summary()}", Severity.HIGH,
                                         {"categories": sorted(report.categories)})
                exc.audited = True
                raise exc
        else:
            report = self.scanner.scan_text(raw, only={"prompt_injection", "obfuscation"})
            if report.has("prompt_injection"):
                self.audit.record("injection_in_" + kind, Severity.MEDIUM, "Injection-like text neutralized", categories=sorted(report.categories))

        cleaned = self.scanner.neutralize_injection(raw)
        cleaned = self.filter.normalize(cleaned)
        cleaned = self.redactor.redact_text(cleaned, extra_terms=extra_terms)
        if rate:
            self.limiter.acquire(rate)
        return cleaned

    def prepare_resume_for_ai(self, text: str, name: Optional[str] = None, *, rate: Optional[str] = None) -> str:
        terms = [name] if name else []
        if name and " " in name:
            terms += [p for p in name.split() if len(p) >= 3]
        return self.prepare_for_ai(text, "resume", rate=rate, extra_terms=terms)

    # ── outputs ──────────────────────────────────────────────────────────
    def check_outgoing(self, text: str, *, rate: Optional[str] = "telegram_send") -> str:
        """Everything sent to Telegram passes through here: secrets stripped, profanity masked, capped."""
        if not self.enabled:
            return text or ""
        raw = text or ""
        # Tripwire: markdown escapes ("ghp\\_abc") can hide a secret from the regexes. If removing the
        # escapes reveals one, we cannot safely redact in place, so we refuse to send (fail closed).
        unescaped = re.sub(r"\\([_*\[\]()~`>#+\-=|{}.!])", r"\1", raw)
        if unescaped != raw and self.redactor.contains_secret(unescaped) and not self.redactor.contains_secret(raw):
            exc = GuardrailViolation("outgoing_escaped_secret",
                                     "Secret hidden by markdown escaping in outgoing message; not sent", Severity.CRITICAL)
            self.audit.record(exc.rule, exc.severity, exc.message)
            exc.audited = True
            raise exc
        if self.redactor.contains_secret(raw):
            self.audit.record("outgoing_secret_stripped", Severity.CRITICAL, "Secret found in outgoing message and removed")
            logger.error("[guardrail] secret detected in outgoing message: stripped")
        cleaned = self.redactor.redact_text(raw, redact_pii=False)
        cleaned = self.filter.filter_outgoing(cleaned)
        if rate:
            self.limiter.acquire(rate)
        return cleaned

    def safe_apply_url(self, url: str) -> Optional[str]:
        """Return the URL only if it is https + on the allowlist, else None (withhold link)."""
        if not self.enabled:
            return url
        res = self.validator.validate_apply_url(url)
        if not res.passed:
            self.audit.record("apply_url_withheld", res.severity, res.message, url=url or "")
            return None
        return url

    # ── introspection ────────────────────────────────────────────────────
    def stats(self) -> dict:
        return {"enabled": self.enabled, "events": self.audit.counts(), "budgets": self.limiter.all_usage()}


_pipeline: Optional[GuardrailPipeline] = None


def get_pipeline() -> GuardrailPipeline:
    global _pipeline
    if _pipeline is None:
        _pipeline = GuardrailPipeline()
    return _pipeline


def reset_pipeline(p: Optional[GuardrailPipeline] = None) -> None:
    """Testing hook."""
    global _pipeline
    _pipeline = p
