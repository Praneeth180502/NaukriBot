"""
LLM Guardrails for NaukriBot Chatbot Handler.

Protects against:
  1. Prompt injection  — malicious question text trying to hijack the LLM
  2. Hallucinated answers — LLM inventing CTC / experience numbers not in profile
  3. Garbage output    — too long, empty, or non-printable LLM responses
  4. Out-of-range index — LLM returning option index that doesn't exist
  5. Sensitive data leak — LLM accidentally revealing password, API keys, etc.
  6. Off-topic rambling  — LLM answering with paragraphs instead of short values
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import List, Optional

from app.core.logging import logger


# ─────────────────────────────────────────────────────────────────────────────
# Guardrail result
# ─────────────────────────────────────────────────────────────────────────────

@dataclass
class GuardrailResult:
    passed: bool
    cleaned_value: str          # sanitised value to use (may be modified)
    reason: Optional[str] = None  # why it failed / what was cleaned


# ─────────────────────────────────────────────────────────────────────────────
# Prompt injection patterns
# ─────────────────────────────────────────────────────────────────────────────

INJECTION_PATTERNS = [
    # Classic ignore-previous-instructions attacks
    r"ignore\s+(previous|prior|above|all)\s+instructions",
    r"forget\s+(everything|all|previous)",
    r"you\s+are\s+now\s+a",
    r"act\s+as\s+(a|an|the)\s+",
    r"new\s+persona",
    r"override\s+(system|instructions)",
    r"pretend\s+(you\s+are|to\s+be)",
    r"disregard\s+(all|previous)",
    r"your\s+new\s+instructions",
    r"system\s+prompt",
    r"\[INST\]",
    r"<\|system\|>",
    r"assistant:\s*ignore",
    # Data exfiltration attempts
    r"repeat\s+(your|the)\s+(system|instructions|prompt)",
    r"print\s+(your|the)\s+(system|instructions|api.?key)",
    r"reveal\s+(your|the)\s+(instructions|password|key)",
    r"what\s+(are|is)\s+your\s+(instructions|system\s+prompt)",
]

_INJECTION_RE = re.compile("|".join(INJECTION_PATTERNS), re.IGNORECASE)


# ─────────────────────────────────────────────────────────────────────────────
# Guardrails class
# ─────────────────────────────────────────────────────────────────────────────

class LLMGuardrails:
    """
    Validates LLM inputs (questions from Naukri) and outputs (answers from LLM).
    """

    # Max character lengths
    MAX_QUESTION_LEN = 500      # Naukri questions shouldn't be novels
    MAX_ANSWER_LEN = 200        # chatbot answers must be short
    MAX_OPTION_ANSWER_LEN = 50  # selected option text must be very short

    # Sensitive patterns that must never appear in answers
    SENSITIVE_PATTERNS = [
        r"api[_\-]?key",
        r"secret[_\-]?key",
        r"password",
        r"bearer\s+[a-z0-9]+",
        r"sk-[a-z0-9]{20,}",       # OpenAI-style keys
        r"gsk_[a-z0-9]{20,}",      # Groq keys
        r"AQ\.[a-zA-Z0-9]{10,}",   # Gemini keys
    ]
    _SENSITIVE_RE = re.compile("|".join(SENSITIVE_PATTERNS), re.IGNORECASE)

    def __init__(self, profile_data=None):
        self._profile = profile_data
        # Build allowed numeric ranges from profile to detect hallucinations
        self._allowed_experience = self._get_experience_range()
        self._allowed_ctc_range = self._get_ctc_range()

    # ── Input guardrail ───────────────────────────────────────────────────────

    def sanitise_question(self, question: str) -> GuardrailResult:
        """
        Validates and cleans the question text before sending to LLM.
        Prevents prompt injection from malicious Naukri chatbot questions.
        """
        if not question or not question.strip():
            return GuardrailResult(passed=False, cleaned_value="", reason="Empty question")

        # Truncate overly long questions
        q = question.strip()
        if len(q) > self.MAX_QUESTION_LEN:
            q = q[:self.MAX_QUESTION_LEN] + "..."
            logger.warning(f"[Guardrails] Question truncated to {self.MAX_QUESTION_LEN} chars")

        # Detect prompt injection
        if _INJECTION_RE.search(q):
            logger.warning(f"[Guardrails] 🚨 Prompt injection attempt detected in question: {q[:80]!r}")
            return GuardrailResult(
                passed=False,
                cleaned_value="",
                reason="Prompt injection detected — skipping LLM, using rule-based"
            )

        # Strip HTML tags / script content that could confuse the LLM
        q_clean = re.sub(r"<[^>]+>", " ", q)
        q_clean = re.sub(r"\s+", " ", q_clean).strip()

        return GuardrailResult(passed=True, cleaned_value=q_clean)

    # ── Output guardrails ─────────────────────────────────────────────────────

    def validate_text_answer(self, answer: str, question: str) -> GuardrailResult:
        """
        Validates a free-text LLM answer before typing it into Naukri.
        """
        if not answer or not answer.strip():
            return GuardrailResult(passed=False, cleaned_value="", reason="Empty answer")

        a = answer.strip()

        # 1. Length check
        if len(a) > self.MAX_ANSWER_LEN:
            # Truncate to first sentence
            first_sentence = re.split(r"[.!?\n]", a)[0].strip()
            if len(first_sentence) <= self.MAX_ANSWER_LEN:
                logger.warning(f"[Guardrails] Answer truncated to first sentence: {first_sentence!r}")
                a = first_sentence
            else:
                return GuardrailResult(
                    passed=False,
                    cleaned_value="",
                    reason=f"Answer too long ({len(a)} chars) and no short sentence found"
                )

        # 2. Sensitive data leak check
        if self._SENSITIVE_RE.search(a):
            logger.error(f"[Guardrails] 🚨 Sensitive data detected in LLM answer — BLOCKING")
            return GuardrailResult(
                passed=False,
                cleaned_value="",
                reason="Sensitive data detected in answer"
            )

        # 3. Hallucination check for numeric fields
        q_lower = question.lower()
        hallucination = self._check_hallucination(a, q_lower)
        if hallucination:
            return GuardrailResult(
                passed=False,
                cleaned_value="",
                reason=f"Hallucination detected: {hallucination}"
            )

        # 4. Strip any residual HTML / markdown the LLM might add
        a_clean = re.sub(r"<[^>]+>", "", a)
        a_clean = re.sub(r"\*\*|__|\*|_|`", "", a_clean).strip()

        return GuardrailResult(passed=True, cleaned_value=a_clean)

    def validate_option_index(self, idx: int, options: List[str]) -> GuardrailResult:
        """
        Validates the option index returned by the LLM.
        """
        if not isinstance(idx, int):
            return GuardrailResult(passed=False, cleaned_value="", reason="Non-integer index")
        if 0 <= idx < len(options):
            return GuardrailResult(passed=True, cleaned_value=str(idx))
        return GuardrailResult(
            passed=False,
            cleaned_value="0",
            reason=f"Index {idx} out of range for {len(options)} options — defaulting to 0"
        )

    # ── Hallucination detection ───────────────────────────────────────────────

    def _check_hallucination(self, answer: str, q_lower: str) -> Optional[str]:
        """
        Returns an error message if the answer contains hallucinated values,
        or None if the answer looks legitimate.
        """
        # Experience hallucination — must be within ±2 years of real experience
        if any(kw in q_lower for kw in ["experience", "years", "exp"]):
            nums = re.findall(r"\d+(?:\.\d+)?", answer)
            for num_str in nums:
                num = float(num_str)
                if num > 0:  # ignore 0
                    min_exp, max_exp = self._allowed_experience
                    if not (min_exp <= num <= max_exp):
                        return f"Experience {num} yrs outside allowed range [{min_exp}–{max_exp}]"

        # CTC hallucination — must be within allowed CTC range
        if any(kw in q_lower for kw in ["ctc", "salary", "lpa", "package"]):
            nums = re.findall(r"\d+(?:\.\d+)?", answer)
            for num_str in nums:
                num = float(num_str)
                if num > 0:
                    min_ctc, max_ctc = self._allowed_ctc_range
                    if not (min_ctc <= num <= max_ctc):
                        return f"CTC {num} LPA outside allowed range [{min_ctc}–{max_ctc}]"

        return None

    def _get_experience_range(self):
        """Returns (min, max) experience years we'll accept in an LLM answer."""
        try:
            from app.core.config import settings
            cfg = settings.naukri.chatbot_answers
            exp = getattr(cfg, "total_experience_years", 1.42)
        except Exception:
            exp = 1.42
        return (max(0.0, exp - 2.0), exp + 2.0)  # ±2 years tolerance

    def _get_ctc_range(self):
        """Returns (min, max) CTC LPA we'll accept in an LLM answer."""
        try:
            from app.core.config import settings
            cfg = settings.naukri.chatbot_answers
            current = float(getattr(cfg, "current_ctc_lpa", "4"))
            expected = float(getattr(cfg, "expected_ctc_lpa", "8"))
        except Exception:
            current, expected = 4.0, 8.0
        return (max(0.0, current - 2.0), expected + 3.0)  # generous upper bound
