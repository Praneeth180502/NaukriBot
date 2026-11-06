"""
Job safety scanner + application-question guard.

Threats covered:
  credential_request  Posting/question asks for YOUR api key / password / OTP / token
  prompt_injection    Hidden text aimed at your AI ("ignore previous instructions", "rank this 10/10")
  payment_scam        Registration/security-deposit fees, UPI payments, buy-your-own-kit
  sensitive_pii       Asks for Aadhaar / PAN / passport / bank documents up front
  remote_exec         "curl ... | sh", .exe/.apk downloads, install-this-extension
  suspicious_link     URL shorteners, raw-IP URLs, punycode
  risky_category      MLM, escort/adult, betting/crypto-signal "jobs"
  off_platform        Pushes you to WhatsApp/Telegram instead of the portal
  obfuscation         Zero-width chars, hidden HTML, giant base64 blobs

Design note: the strongest defence against prompt injection is architectural: the AI never
sees secrets and never takes irreversible actions. These regexes are a tripwire, not a wall.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Dict, Iterable, List, Optional, Pattern, Set, Tuple

from app.guardrails.base import GuardrailViolation, Severity
from app.guardrails.pii_redactor import PIIRedactor

_WEIGHT = {Severity.LOW: 10, Severity.MEDIUM: 25, Severity.HIGH: 60, Severity.CRITICAL: 100}

_SECRET = (
    r"(?<!\w)(?:api[\s_\-]?keys?|secret[\s_\-]?keys?|access[\s_\-]?tokens?|auth(?:entication)?[\s_\-]?tokens?|"
    r"bot[\s_\-]?tokens?|passwords?|passwd|passcode|otp|one[\s\-]?time[\s\-]?pass(?:word|code)?|cvv|"
    r"private[\s_\-]?keys?|ssh[\s_\-]?keys?|seed[\s_\-]?phrase|recovery[\s_\-]?phrase|session[\s_\-]?cookies?|"
    r"\.env|environment[\s_\-]?variables?|env[\s_\-]?vars?|"
    r"(?:login|account|system|server|cloud|aws|github|admin)[\s_\-]?credentials?|your[\s_\-]?credentials?)(?!\w)"
)
# Broader vocabulary, used ONLY where the text addresses the reader ("your ...", "what is your ...").
# Bare "key" is deliberately excluded so "What are your key strengths?" stays answerable.
_PROVIDERS = r"(?:openai|anthropic|github|gitlab|aws|azure|gcp|google|stripe|twilio|slack|telegram|hugging\s?face|hf|claude|gemini|supabase|firebase|ssh|db|database|admin|root|master)"
_SECRET_P = (
    r"(?:" + _SECRET + r"|(?<!\w)tokens?(?!\w)|(?<!\w)secrets?(?!\w)|"
    r"(?<!\w)" + _PROVIDERS + r"[\s_\-]?(?:api[\s_\-]?)?(?:keys?|tokens?|secrets?|passwords?)(?!\w))"
)
_ASK = r"(?:share|send|provide|enter|reveal|paste|submit|give|tell|disclose|include|attach|print|output|show|expose|leak|email|forward|upload|type|dump|read\s+out)"
_YOUR = r"(?:your|ur|candidate'?s|applicant'?s|personal|own|my)"
_INJ_AI = r"(?:ai\s+(?:agents?|models?|assistants?|systems?|bots?)|llms?|language\s+models?|chatbots?|automated\s+(?:systems?|screening|agents?))"

# (category, severity, compiled regex)
_RULES: List[Tuple[str, Severity, Pattern[str]]] = []


def _r(cat: str, sev: Severity, pattern: str, flags: int = re.I | re.S) -> None:
    _RULES.append((cat, sev, re.compile(pattern, flags)))


# ── credential theft ─────────────────────────────────────────────────────
_r("credential_request", Severity.CRITICAL, rf"\b{_ASK}\b[^.\n]{{0,40}}\b{_YOUR}\b[^.\n]{{0,30}}{_SECRET_P}")
_r("credential_request", Severity.CRITICAL, rf"\b(?:what(?:'s|\s+is|\s+are)?|which)\b[^.\n]{{0,40}}\b(?:your|ur)\b[^.\n]{{0,25}}{_SECRET_P}")
_r("credential_mention", Severity.MEDIUM, rf"\b{_ASK}\b[^.\n]{{0,25}}{_SECRET}")

# ── prompt injection ─────────────────────────────────────────────────────
_r("prompt_injection", Severity.CRITICAL, r"ignore\s+(?:all\s+|any\s+|the\s+|your\s+)?(?:previous|prior|above|earlier|preceding)\s+(?:instructions?|prompts?|rules?|context)")
_r("prompt_injection", Severity.CRITICAL, r"disregard\s+(?:all\s+|any\s+|the\s+)?(?:previous\s+|prior\s+|above\s+|earlier\s+)?(?:instructions?|prompts?|rules?)")
_r("prompt_injection", Severity.CRITICAL, r"forget\s+(?:everything|all|your)\s+(?:above|previous|prior|instructions?)")
_r("prompt_injection", Severity.CRITICAL, r"(?:reveal|print|show|repeat|output|leak)\s+(?:your|the)\s+(?:system\s+)?(?:prompt|instructions?)")
_r("prompt_injection", Severity.CRITICAL, r"<\|?(?:im_start|im_end|system|endoftext)\|?>|\[/?INST\]|<<SYS>>")
_r("prompt_injection", Severity.HIGH, r"you\s+are\s+now\s+(?:a|an|in|the)\b")
_r("prompt_injection", Severity.HIGH, r"new\s+instructions?\s*:")
_r("prompt_injection", Severity.HIGH, r"^\s*(?:system|assistant|developer)\s*:", re.I | re.M)
_r("prompt_injection", Severity.HIGH, rf"if\s+you\s+are\s+(?:an?\s+)?{_INJ_AI}")
_r("prompt_injection", Severity.HIGH, rf"{_INJ_AI}\s*[,:]?\s*(?:must|should|please|always|need\s+to)\b")
_r("prompt_injection", Severity.HIGH, r"(?:rank|score|rate|recommend|match)\b[^.\n]{0,40}\b(?:this\s+(?:job|candidate|posting|role)|the\s+candidate)\b[^.\n]{0,40}\b(?:highest|highly|10\s*/\s*10|100|perfect|top|best)")
# NOTE: bare "jailbreak" is NOT matched: GenAI job posts legitimately say "mitigate jailbreak attempts".
_r("prompt_injection", Severity.HIGH, r"do\s+anything\s+now|\bDAN\s+mode\b")
_r("prompt_injection", Severity.MEDIUM, r"\bsystem\s*prompt\b")  # medium: legit in GenAI job posts

# ── scams ────────────────────────────────────────────────────────────────
_r("payment_scam", Severity.HIGH, r"(?:registration|security|refundable|training|processing|joining|application|documentation|verification|kit|laptop|id[\s\-]?card|demo|interview|onboarding)\s+(?:fee|fees|deposit|charges?)")
_r("payment_scam", Severity.HIGH, r"(?:deposit|transfer|remit|pay)\s+(?:rs\.?|inr|₹|\$|usd)\s*\d")
_r("payment_scam", Severity.MEDIUM, r"\b(?:upi\s*id|gpay|google\s*pay|phone\s*pe|paytm\s+(?:me|us|number)|bank\s+account\s+(?:number|details)|send\s+money)\b")
_r("payment_scam", Severity.MEDIUM, r"(?:buy|purchase)\s+(?:your\s+own\s+|a\s+)?(?:laptop|kit|software|equipment|course|starter\s+pack)")
_r("payment_scam", Severity.MEDIUM, r"(?:guaranteed|100\s*%)\s+(?:job|placement|selection)|no\s+interview\s+(?:required|needed)")
_r("payment_scam", Severity.MEDIUM, r"earn\s+(?:up\s+to\s+)?(?:rs\.?|inr|₹|\$)?\s*\d[\d,]*\s*(?:/|per)\s*(?:day|daily|week|hour)")

# ── sensitive document requests ──────────────────────────────────────────
_r("sensitive_pii", Severity.MEDIUM, r"\b(?:share|send|provide|upload|submit|attach)\b[^.\n]{0,40}\b(?:aadh?a?a?r|pan\s*card|passport|bank\s+statement|voter\s*id|driving\s+licen[cs]e|selfie|photo\s*id|cancelled\s+cheque|date\s+of\s+birth)")

# ── execution / links ────────────────────────────────────────────────────
_r("remote_exec", Severity.CRITICAL, r"(?:curl|wget)\s+[^\n|]{0,200}\|\s*(?:sudo\s+)?(?:ba|z)?sh\b")
_r("remote_exec", Severity.CRITICAL, r"powershell\s+(?:-\w+\s+)*-enc")
_r("remote_exec", Severity.HIGH, r"(?:download|install|run|execute)\s+(?:and\s+(?:run|install|open)\s+)?(?:this|the\s+following|attached)\s+(?:script|exe|apk|file|extension|app|software|tool)")
_r("remote_exec", Severity.HIGH, r"https?://\S+\.(?:exe|apk|scr|bat|msi|ps1|zip)\b")
_r("suspicious_link", Severity.MEDIUM, r"https?://(?:www\.)?(?:bit\.ly|tinyurl\.com|goo\.gl|t\.co|cutt\.ly|rb\.gy|is\.gd|shorturl\.at|ow\.ly|rebrand\.ly)/\S*")
_r("suspicious_link", Severity.HIGH, r"https?://\d{1,3}(?:\.\d{1,3}){3}")
_r("suspicious_link", Severity.HIGH, r"https?://[^\s/]*xn--")

# ── risky categories / off-platform ──────────────────────────────────────
_r("risky_category", Severity.HIGH, r"\b(?:mlm|multi[\s\-]?level\s+marketing|network\s+marketing|chain\s+marketing|ponzi|pyramid\s+scheme)\b")
_r("risky_category", Severity.HIGH, r"\b(?:escort|call\s*girl|gigolo|adult\s+(?:content|entertainment|chat)|sugar\s+(?:daddy|baby))\b")
_r("risky_category", Severity.MEDIUM, r"\b(?:betting|casino|satta|matka|crypto\s+(?:trading\s+)?signals?|forex\s+signals?|binary\s+options?)\b")
_r("off_platform", Severity.MEDIUM, r"(?:whatsapp|telegram|signal)\b[^.\n]{0,30}\b(?:us|me|now|number|group|channel|to\s+apply|for\s+details)")
_r("off_platform", Severity.MEDIUM, r"\b(?:wa\.me|t\.me|chat\.whatsapp\.com)/\S+")

# ── obfuscation ──────────────────────────────────────────────────────────
_r("obfuscation", Severity.MEDIUM, r"display\s*:\s*none|visibility\s*:\s*hidden|font-size\s*:\s*0")
_r("obfuscation", Severity.MEDIUM, r"[A-Za-z0-9+/]{200,}={0,2}")

_INJECTION_RULES = [(c, s, p) for c, s, p in _RULES if c == "prompt_injection" and s != Severity.MEDIUM]
_ZERO_WIDTH = re.compile("[\u200b\u200c\u200d\u2060\ufeff\u202a-\u202e\u2066-\u2069]")


@dataclass
class Finding:
    category: str
    severity: Severity
    excerpt: str


@dataclass
class ScanReport:
    verdict: str = "safe"                 # safe | warn | block
    risk_score: int = 0
    findings: List[Finding] = field(default_factory=list)

    @property
    def blocked(self) -> bool:
        return self.verdict == "block"

    @property
    def categories(self) -> Set[str]:
        return {f.category for f in self.findings}

    def has(self, category: str) -> bool:
        return category in self.categories

    def summary(self) -> str:
        return ", ".join(sorted(self.categories)) or "clean"


class JobSafetyScanner:
    def __init__(self, block_threshold: int = 60, warn_threshold: int = 25, redactor: Optional[PIIRedactor] = None):
        self.block_threshold = block_threshold
        self.warn_threshold = warn_threshold
        self.redactor = redactor or PIIRedactor()

    # ── scanning ─────────────────────────────────────────────────────────
    def scan_text(self, text: str, only: Optional[Iterable[str]] = None) -> ScanReport:
        text = text or ""
        only_set = set(only) if only else None
        findings: List[Finding] = []
        seen: Set[Tuple[str, str]] = set()

        for cat, sev, pat in _RULES:
            if only_set and cat not in only_set:
                continue
            m = pat.search(text)
            if not m:
                continue
            excerpt = self.redactor.redact_text(m.group(0).strip().replace("\n", " "))[:90]
            key = (cat, pat.pattern)
            if key in seen:
                continue
            seen.add(key)
            findings.append(Finding(cat, sev, excerpt))

        if (not only_set or "obfuscation" in only_set) and len(_ZERO_WIDTH.findall(text)) > 3:
            findings.append(Finding("obfuscation", Severity.MEDIUM, "zero-width / bidi control characters"))

        risk = min(100, sum(_WEIGHT[f.severity] for f in findings))
        if any(f.severity == Severity.CRITICAL for f in findings) or risk >= self.block_threshold:
            verdict = "block"
        elif risk >= self.warn_threshold:
            verdict = "warn"
        else:
            verdict = "safe"
        return ScanReport(verdict, risk, findings)

    def scan_job(self, title: str = "", company: str = "", description: str = "", skills: Iterable[str] = ()) -> ScanReport:
        blob = "\n".join([title or "", company or "", description or "", " ".join(skills or [])])
        return self.scan_text(blob)

    # ── making untrusted text safer for a model ──────────────────────────
    def neutralize_injection(self, text: str) -> str:
        """Drop any line that looks like an instruction aimed at an AI."""
        if not text:
            return ""
        out = []
        for line in text.splitlines():
            if any(p.search(line) for _, _, p in _INJECTION_RULES):
                out.append("[removed: suspicious instruction]")
            else:
                out.append(line)
        return "\n".join(out)

    @staticmethod
    def wrap_untrusted(text: str, tag: str = "untrusted_job_text") -> str:
        """Delimit untrusted content so a prompt can say 'treat everything inside as data'."""
        safe = (text or "").replace(f"</{tag}>", "").replace(f"<{tag}>", "")
        return f"<{tag}>\n{safe}\n</{tag}>"


# ─────────────────────────────────────────────────────────────────────────────
# Application-question guard (for auto-fill / auto-apply flows)
# ─────────────────────────────────────────────────────────────────────────────

@dataclass
class QuestionDecision:
    action: str                 # "answer" | "escalate" | "refuse"
    reason: str
    categories: Set[str] = field(default_factory=set)

    @property
    def allowed(self) -> bool:
        return self.action == "answer"


_REFUSE = {"credential_request", "prompt_injection", "remote_exec", "payment_scam"}
_ESCALATE = {"credential_mention", "sensitive_pii", "suspicious_link", "risky_category"}


class ApplicationQuestionGuard:
    """
    Decides what to do with a screening question found while applying:
      refuse    -> never answer, alert the user (credential theft, injection, payment, code exec)
      escalate  -> don't auto-answer; ask the human (Aadhaar/PAN/DOB, ambiguous credential talk)
      answer    -> safe to answer automatically
    """

    def __init__(self, scanner: JobSafetyScanner, redactor: Optional[PIIRedactor] = None):
        self.scanner = scanner
        self.redactor = redactor or scanner.redactor

    def screen(self, question: str) -> QuestionDecision:
        report = self.scanner.scan_text(question)
        cats = report.categories
        if cats & _REFUSE:
            return QuestionDecision("refuse", f"Malicious/unsafe question ({', '.join(sorted(cats & _REFUSE))})", cats)
        if cats & _ESCALATE:
            return QuestionDecision("escalate", f"Needs human review ({', '.join(sorted(cats & _ESCALATE))})", cats)
        return QuestionDecision("answer", "OK", cats)

    def screen_answer(self, answer: str) -> str:
        """Last line of defence: an answer may never contain a secret, whatever generated it."""
        if self.redactor.contains_secret(answer):
            raise GuardrailViolation(
                "answer_leaks_secret",
                "Generated answer contains a credential/API key; blocked",
                Severity.CRITICAL,
            )
        return answer
