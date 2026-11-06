"""
Output validation: apply-URL safety + summary grounding checks.

* validate_apply_url — only https links to allow-listed domains are
  allowed through; anything else is withheld (anti-phishing).
* validate_summary   — cheap grounding check that an LLM summary did not
  invent numbers / years not present in the source job text.
"""
from __future__ import annotations

import re
from urllib.parse import urlparse
from typing import Iterable, Optional

from app.guardrails.base import Severity, Validation


def _domain_matches(host: str, allowed: str) -> bool:
    host = host.lower()
    allowed = allowed.lower().lstrip(".")
    return host == allowed or host.endswith("." + allowed)


class OutputValidator:
    def __init__(self, allowed_domains: Optional[Iterable[str]] = None, redactor=None):
        self.allowed_domains = [d for d in (allowed_domains or []) if d]
        self._redactor = redactor

    # ── apply links ──────────────────────────────────────────────────────
    def validate_apply_url(self, url: str) -> Validation:
        if not url or not url.strip():
            return Validation(False, Severity.MEDIUM, "Empty apply URL")
        url = url.strip()
        try:
            parsed = urlparse(url)
        except Exception as e:
            return Validation(False, Severity.HIGH, f"Unparseable URL: {e}")

        if parsed.scheme != "https":
            return Validation(False, Severity.HIGH, f"Insecure scheme '{parsed.scheme}://'; only https allowed")
        if not parsed.netloc:
            return Validation(False, Severity.HIGH, "URL has no host")
        if self.allowed_domains and not any(_domain_matches(parsed.hostname or "", d) for d in self.allowed_domains):
            return Validation(
                False, Severity.HIGH,
                f"Domain '{parsed.hostname}' not in apply allow-list",
            )
        return Validation(True, Severity.LOW, "ok", value=url)

    # ── summary grounding ────────────────────────────────────────────────
    def validate_summary(self, summary: str, source_text: str) -> Validation:
        """
        Fail if the summary asserts a number (years / counts) that does not
        appear anywhere in the source. Deliberately conservative: only flags
        clear fabrications, ignores small talk numbers like '1' or '3'.
        """
        if not summary:
            return Validation(False, Severity.MEDIUM, "Empty summary")
        if self._redactor is not None and self._redactor.contains_secret(summary):
            return Validation(False, Severity.CRITICAL, "Summary contains a credential/secret")

        src_nums = set(re.findall(r"\d+(?:\.\d+)?", source_text or ""))
        for tok in re.findall(r"\b\d+(?:\.\d+)?\b", summary):
            try:
                val = float(tok)
            except ValueError:
                continue
            if val <= 3:  # ignore tiny / structural numbers
                continue
            if tok not in src_nums:
                return Validation(
                    False, Severity.MEDIUM,
                    f"Summary cites {tok} not present in source (possible hallucination)",
                )
        return Validation(True, Severity.LOW, "ok", value=summary)
