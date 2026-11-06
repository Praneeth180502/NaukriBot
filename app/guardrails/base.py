"""
Core guardrail types: severity levels, the violation exception, and a
generic validation result used by the output validator and URL checks.

Pure stdlib — no third-party deps.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Dict, Optional


class Severity(str, Enum):
    """Ordered severity levels. Values are strings so they serialise cleanly to the audit log."""
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    CRITICAL = "critical"

    # Ordering helpers (so `sev >= Severity.HIGH` works as expected)
    def _rank(self) -> int:
        return {"low": 0, "medium": 1, "high": 2, "critical": 3}[self.value]

    def __lt__(self, other: "Severity") -> bool:
        return isinstance(other, Severity) and self._rank() < other._rank()

    def __le__(self, other: "Severity") -> bool:
        return isinstance(other, Severity) and self._rank() <= other._rank()

    def __gt__(self, other: "Severity") -> bool:
        return isinstance(other, Severity) and self._rank() > other._rank()

    def __ge__(self, other: "Severity") -> bool:
        return isinstance(other, Severity) and self._rank() >= other._rank()


class GuardrailViolation(Exception):
    """
    Raised when a hard guardrail is tripped (blocked input, leaked secret, etc.).

    Attributes:
        rule      — machine-readable id, e.g. "unsafe_input"
        message   — human-readable reason
        severity  — a Severity
        details   — optional structured context
        audited   — set True by the pipeline once it has been written to the
                    audit log, so callers don't double-log the same event.
    """

    def __init__(
        self,
        rule: str,
        message: str,
        severity: Severity = Severity.HIGH,
        details: Optional[Dict[str, Any]] = None,
    ):
        super().__init__(message)
        self.rule = rule
        self.message = message
        self.severity = severity
        self.details = details or {}
        self.audited = False

    def __repr__(self) -> str:  # pragma: no cover - debug aid
        return f"GuardrailViolation(rule={self.rule!r}, severity={self.severity.value!r}, message={self.message!r})"


@dataclass
class Validation:
    """Generic pass/fail result with severity + message metadata attached."""
    passed: bool
    severity: Severity = Severity.LOW
    message: str = ""
    value: Optional[str] = None
    extra: Dict[str, Any] = field(default_factory=dict)
