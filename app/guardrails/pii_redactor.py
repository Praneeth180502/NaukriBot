"""
PII + secret redaction. Pure stdlib.

Two jobs:
  1. Mask PII (email, phone, Aadhaar, PAN, cards...) before text reaches any AI model or log.
  2. Strip SECRETS (API keys, tokens, passwords) from anything that leaves the system
     (Telegram messages, AI outputs, application answers).

Known secrets (your Naukri password, Telegram token, any env var named *KEY/*TOKEN/*SECRET/*PASSWORD)
are registered automatically, so they are removed even if they don't match a regex.
"""
from __future__ import annotations

import os
import re
from dataclasses import dataclass, field
from typing import Callable, Dict, Iterable, List, Pattern, Tuple

SECRET_KINDS = frozenset({
    "PRIVATE_KEY", "API_KEY", "GITHUB_TOKEN", "AWS_KEY", "GOOGLE_KEY", "SLACK_TOKEN",
    "TELEGRAM_TOKEN", "JWT", "BEARER", "URL_CREDENTIALS", "SECRET_ASSIGN", "KNOWN_SECRET",
})

_SECRET_PATTERNS: List[Tuple[str, Pattern[str]]] = [
    ("PRIVATE_KEY", re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----.*?-----END [A-Z ]*PRIVATE KEY-----", re.S)),
    ("API_KEY", re.compile(r"\bsk-[A-Za-z0-9_\-]{20,}")),
    ("GITHUB_TOKEN", re.compile(r"\b(?:gh[pousr]_[A-Za-z0-9]{30,}|github_pat_[A-Za-z0-9_]{20,})")),
    ("AWS_KEY", re.compile(r"\b(?:AKIA|ASIA)[0-9A-Z]{16}\b")),
    ("GOOGLE_KEY", re.compile(r"\bAIza[0-9A-Za-z_\-]{35}\b")),
    ("SLACK_TOKEN", re.compile(r"\bxox[baprs]-[A-Za-z0-9\-]{10,}")),
    ("TELEGRAM_TOKEN", re.compile(r"\b\d{8,10}:[A-Za-z0-9_\-]{35}\b")),
    ("JWT", re.compile(r"\beyJ[A-Za-z0-9_\-]{8,}\.[A-Za-z0-9_\-]{8,}\.[A-Za-z0-9_\-]{8,}")),
    ("BEARER", re.compile(r"(?i)\bbearer\s+[A-Za-z0-9._\-]{20,}")),
    ("URL_CREDENTIALS", re.compile(r"(?<=://)[^/\s:@]+:[^/\s@]+@")),
]

# key = value style secrets; keeps the key name, hides only the value
_ASSIGN = re.compile(
    r"(?i)\b(api[_\- ]?key|secret(?:[_\- ]?key)?|access[_\- ]?token|auth[_\- ]?token|token|password|passwd|pwd)"
    r"(\s*[:=]\s*)(['\"]?)([^\s'\"]{8,})\3"
)

_PII_PATTERNS: List[Tuple[str, Pattern[str]]] = [
    ("EMAIL", re.compile(r"\b[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}\b")),
    ("PHONE", re.compile(r"(?<!\d)(?:\+?91[\s\-]?)?[6-9]\d{9}(?!\d)")),
    ("AADHAAR", re.compile(r"\b[2-9]\d{3}[\s\-]\d{4}[\s\-]\d{4}\b|\b[2-9]\d{11}\b")),
    ("PAN", re.compile(r"\b[A-Z]{5}\d{4}[A-Z]\b")),
    ("IFSC", re.compile(r"\b[A-Z]{4}0[A-Z0-9]{6}\b")),
]
_CARD = re.compile(r"\b(?:\d[ \-]?){13,19}\b")


def _luhn_ok(digits: str) -> bool:
    total, alt = 0, False
    for ch in reversed(digits):
        d = int(ch)
        if alt:
            d *= 2
            if d > 9:
                d -= 9
        total += d
        alt = not alt
    return total % 10 == 0


@dataclass
class RedactionResult:
    text: str
    counts: Dict[str, int] = field(default_factory=dict)

    @property
    def total(self) -> int:
        return sum(self.counts.values())

    @property
    def found_secret(self) -> bool:
        return any(k in SECRET_KINDS for k in self.counts)


class PIIRedactor:
    def __init__(self, extra_secrets: Iterable[str] = ()):
        self._known: set[str] = set()
        for s in extra_secrets:
            self.register_secret(s)

    # ── known secrets ────────────────────────────────────────────────────
    def register_secret(self, value: str | None) -> None:
        if value and len(value) >= 6 and not value.upper().startswith("YOUR_"):
            self._known.add(value)

    @classmethod
    def from_environment(cls) -> "PIIRedactor":
        r = cls()
        for k, v in os.environ.items():
            if v and len(v) >= 8 and re.search(r"(KEY|TOKEN|SECRET|PASSWORD|PASSWD|PWD)", k, re.I):
                r.register_secret(v)
        try:  # config secrets
            from app.core.config import settings
            r.register_secret(settings.naukri.password)
            r.register_secret(settings.telegram.bot_token)
        except Exception:
            pass
        return r

    # ── main API ─────────────────────────────────────────────────────────
    def redact(
        self,
        text: str,
        *,
        redact_pii: bool = True,
        redact_secrets: bool = True,
        extra_terms: Iterable[str] = (),
    ) -> RedactionResult:
        if not text:
            return RedactionResult(text or "")
        counts: Dict[str, int] = {}

        def bump(kind: str, n: int = 1) -> None:
            if n:
                counts[kind] = counts.get(kind, 0) + n

        if redact_secrets:
            for secret in sorted(self._known, key=len, reverse=True):
                if secret in text:
                    bump("KNOWN_SECRET", text.count(secret))
                    text = text.replace(secret, "[REDACTED_SECRET]")
            for kind, pat in _SECRET_PATTERNS:
                text, n = pat.subn(f"[REDACTED_{kind}]", text)
                bump(kind, n)

            def _assign(m: re.Match) -> str:
                bump("SECRET_ASSIGN")
                return f"{m.group(1)}{m.group(2)}{m.group(3)}[REDACTED_SECRET]{m.group(3)}"

            text = _ASSIGN.sub(_assign, text)

        if redact_pii:
            for term in extra_terms:
                term = (term or "").strip()
                if len(term) >= 3:
                    text, n = re.subn(rf"(?i)(?<!\w){re.escape(term)}(?!\w)", "[REDACTED_NAME]", text)
                    bump("NAME", n)

            for kind, pat in _PII_PATTERNS[:1]:  # email first
                text, n = pat.subn(f"[REDACTED_{kind}]", text)
                bump(kind, n)

            def _card(m: re.Match) -> str:
                digits = re.sub(r"\D", "", m.group(0))
                if 13 <= len(digits) <= 19 and _luhn_ok(digits):
                    bump("CARD")
                    return "[REDACTED_CARD]"
                return m.group(0)

            text = _CARD.sub(_card, text)

            for kind, pat in _PII_PATTERNS[1:]:
                text, n = pat.subn(f"[REDACTED_{kind}]", text)
                bump(kind, n)

        return RedactionResult(text, counts)

    def redact_text(self, text: str, **kw) -> str:
        return self.redact(text, **kw).text

    def contains_secret(self, text: str) -> bool:
        return self.redact(text, redact_pii=False).found_secret
