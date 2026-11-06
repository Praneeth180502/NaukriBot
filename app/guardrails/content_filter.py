"""
Content filter: whitespace/character normalisation, length capping,
and a keyword-based profanity/blocked-term masker.

Detection here is deliberately simple (a keyword list, not a classifier).
It is a hygiene + abuse layer, not the primary defence against anything
adversarial — see GUARDRAILS.md "Limits".
"""
from __future__ import annotations

import re
from typing import Iterable, List, Optional

# A short, conservative profanity list. Masked, not hard-blocked.
_BASE_BLOCKED_TERMS: List[str] = [
    "fuck", "shit", "bitch", "asshole", "bastard", "dick", "pussy",
    "motherfucker", "f**k", "s-h-i-t",
]

_CONTROL_CHARS = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
_MULTI_WS = re.compile(r"[ \t]{2,}")


class ContentFilter:
    def __init__(self, max_text_chars: int = 8000, extra_blocked_terms: Optional[Iterable[str]] = None):
        self.max_text_chars = int(max_text_chars or 8000)
        terms = list(_BASE_BLOCKED_TERMS)
        for t in (extra_blocked_terms or []):
            t = (t or "").strip()
            if t:
                terms.append(t)
        # Build one case-insensitive alternation, longest first so multi-word
        # phrases win over their substrings.
        terms.sort(key=len, reverse=True)
        self._blocked_re = re.compile(
            "|".join(re.escape(t) for t in terms), re.IGNORECASE
        ) if terms else None

    # ── inbound normalisation ────────────────────────────────────────────
    def normalize(self, text: str) -> str:
        """Strip control chars, collapse whitespace, cap length."""
        if not text:
            return ""
        text = _CONTROL_CHARS.sub("", text)
        text = text.replace("\r\n", "\n").replace("\r", "\n")
        text = _MULTI_WS.sub(" ", text)
        text = text.strip()
        if len(text) > self.max_text_chars:
            text = text[: self.max_text_chars].rstrip() + " …[truncated]"
        return text

    # ── outbound (Telegram) hygiene ──────────────────────────────────────
    def filter_outgoing(self, text: str, max_chars: int = 4000) -> str:
        """Mask blocked terms and keep messages within Telegram's 4096 limit."""
        if not text:
            return ""
        if self._blocked_re is not None:
            text = self._blocked_re.sub(self._mask, text)
        text = text.strip()
        if len(text) > max_chars:
            text = text[:max_chars].rstrip() + " …"
        return text

    @staticmethod
    def _mask(m: "re.Match") -> str:
        word = m.group(0)
        return word[0] + "*" * (len(word) - 1)
