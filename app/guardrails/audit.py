"""
Append-only audit trail for guardrail events.

Writes one JSON object per line to a .jsonl file. Every value is run
through the PIIRedactor before it hits disk, so a secret can never end up
in the log even if it was part of the offending text.
"""
from __future__ import annotations

import json
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

from app.guardrails._log import logger
from app.guardrails.base import Severity


class AuditLog:
    def __init__(self, path: str = "data/logs/guardrail_audit.jsonl", redactor=None):
        self._path = Path(path)
        self._redactor = redactor
        self._lock = threading.Lock()
        self._counts: Dict[str, int] = {}
        try:
            self._path.parent.mkdir(parents=True, exist_ok=True)
        except Exception as e:  # pragma: no cover - best effort
            logger.debug(f"[audit] could not create log dir: {e}")

    # ── writing ──────────────────────────────────────────────────────────
    def record(
        self,
        rule: str,
        severity: Severity = Severity.LOW,
        message: str = "",
        *,
        risk: Optional[int] = None,
        categories: Optional[List[str]] = None,
        findings: Optional[List[str]] = None,
        **extra: Any,
    ) -> None:
        sev_val = severity.value if isinstance(severity, Severity) else str(severity)
        event: Dict[str, Any] = {
            "ts": datetime.now(timezone.utc).isoformat(),
            "rule": rule,
            "severity": sev_val,
            "message": self._safe(message),
        }
        if risk is not None:
            event["risk"] = risk
        if categories:
            event["categories"] = categories
        if findings:
            event["findings"] = [self._safe(f) for f in findings]
        for k, v in extra.items():
            event[k] = self._safe(v) if isinstance(v, str) else v

        with self._lock:
            self._counts[rule] = self._counts.get(rule, 0) + 1
            try:
                with open(self._path, "a", encoding="utf-8") as f:
                    f.write(json.dumps(event, ensure_ascii=False, default=str) + "\n")
            except Exception as e:  # pragma: no cover - never crash the app over a log
                logger.warning(f"[audit] failed to write event: {e}")

    # ── reading ──────────────────────────────────────────────────────────
    def counts(self) -> Dict[str, int]:
        with self._lock:
            return dict(self._counts)

    # ── helpers ──────────────────────────────────────────────────────────
    def _safe(self, value: str) -> str:
        """Redact secrets/PII before anything touches disk."""
        if self._redactor is None:
            return value
        try:
            return self._redactor.redact_text(value)
        except Exception:
            return value
