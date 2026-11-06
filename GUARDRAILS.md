# AI Guardrails

Stdlib-only safety layer (`app/guardrails/`). Config: `guardrails:` in `config/config.yaml`.
Audit trail: `data/logs/guardrail_audit.jsonl` (secrets are redacted before they are written).

## What is protected, and where it is wired in

| Threat | Guardrail | Wired into |
|---|---|---|
| Job asks for your API key / password / OTP | `JobSafetyScanner` blocks the job | `agent._persist_new_jobs` (never stored, embedded or alerted) |
| Prompt injection in a posting ("ignore previous instructions", "rank this 10/10") | Block, plus injected lines stripped before any model | `agent._persist_new_jobs`, `ranking._build_job_text` |
| Screening question asks for secrets / fees / code execution | `ApplicationQuestionGuard.screen()` -> `refuse` | call it before answering (see below) |
| Question asks for Aadhaar / PAN / DOB | `escalate` (ask the human) | same |
| Your key leaks into an answer, summary or alert | Secret redaction + `screen_answer()` raises | Telegram send path, `@guardrail` decorator |
| PII sent to a model | Resume name/email/phone masked before embedding | `agent._refresh_resume_embedding` |
| Hallucinated skills / fabricated years / invented employers | `OutputValidator` grounding checks | `@guardrail(validate_output=...)` |
| Phishing apply links | https + domain allowlist (`allowed_apply_domains`) | Telegram alerts and job lists |
| Runaway loops, Telegram floods, account lockout | `RateLimiter` budgets | `login_attempt` 3/h, `scrape_page`, `telegram_send`, `telegram_command`, `llm` |
| Strangers using your bot | Chat-ID allowlist on every command | `TelegramService._wrap` |

## Using it on your own AI calls

```python
from app.guardrails import guardrail, get_pipeline

g = get_pipeline()

@guardrail(
    rate="llm",                      # budget bucket (30/min, 1000/day by default)
    sanitize=["job_text"],           # scanned, injection-stripped, PII-masked before the call
    kind="job",
    validate_output=lambda out, a: g.validator.validate_summary(out, a["job_text"]),
    fallback="[summary unavailable]",
)
async def summarize_job(job_text: str) -> str:
    ...  # your local-model call; wrap the text with g.scanner.wrap_untrusted(job_text) in the prompt
```

Answering application questions:

```python
decision = g.questions.screen(question_text)
if decision.action == "refuse":      # credential theft / injection / payment / code exec
    ...alert yourself, skip this job...
elif decision.action == "escalate":  # Aadhaar, PAN, ambiguous credential talk
    ...ask on Telegram...
else:
    answer = g.questions.screen_answer(generate_answer(question_text))  # raises if it contains a secret
```

## Limits (read these)

* Detection is regex-based. Novel phrasing, other languages, or text inside images will get through.
* Prompt injection is **not solvable by filtering**. The real defence is architectural: never put secrets in a
  prompt, never let model output trigger irreversible actions, keep a human approving applications.
* Profanity filtering is a keyword list, not a toxicity classifier.
* Tune `block_threshold` / `warn_threshold` if you see false positives; check the audit log first.
