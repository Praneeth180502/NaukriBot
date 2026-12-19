"""
LLM Router — Multi-provider fallback chain.

Priority order (all free tiers):
  1. Google Gemini 2.0 Flash  — 1,500 req/day  (primary)
  2. Groq Llama 3.1 8B        — 14,400 req/day (fallback)
  3. Rule-based fallback       — always available, no LLM needed

Usage:
    from app.services.llm_router import llm_router

    response = await llm_router.complete(
        prompt="...",
        system="...",
        task="chatbot_answer",       # used for logging
    )
    print(response.text)             # always returns something
    print(response.provider)         # "gemini" | "groq" | "rule_based"
"""
from __future__ import annotations

import asyncio
import os
import time
from dataclasses import dataclass, field
from typing import Optional, Callable

from app.core.logging import logger
from app.services.model_audit import model_audit


# ─────────────────────────────────────────────────────────────────────────────
# Response container
# ─────────────────────────────────────────────────────────────────────────────

@dataclass
class LLMResponse:
    text: str
    provider: str                  # which provider actually answered
    model: str
    success: bool = True
    error: Optional[str] = None
    prompt_tokens: int = 0
    completion_tokens: int = 0
    tokens_used: int = 0
    latency_ms: float = 0.0
    cost_usd: float = 0.0


# ─────────────────────────────────────────────────────────────────────────────
# Individual provider callers
# ─────────────────────────────────────────────────────────────────────────────

async def _call_gemini(prompt: str, system: str) -> LLMResponse:
    """Call Google Gemini 3.8 Flash (free tier primary)."""
    import google.generativeai as genai
    from app.core.config import settings

    api_key = settings.llm.gemini_api_key or os.getenv("GEMINI_API_KEY", "")
    if not api_key:
        raise ValueError("GEMINI_API_KEY not set in .env")

    start_time = time.perf_counter()
    genai.configure(api_key=api_key)
    model = genai.GenerativeModel(
        model_name="gemini-3.8-flash",
        system_instruction=system,
    )
    response = await asyncio.to_thread(
        model.generate_content, prompt
    )
    latency_ms = (time.perf_counter() - start_time) * 1000.0
    text = response.text.strip()

    # Extract tokens from usage metadata or approximate accurately
    prompt_tokens = 0
    completion_tokens = 0
    total_tokens = 0
    usage_meta = getattr(response, "usage_metadata", None)
    if usage_meta:
        prompt_tokens = getattr(usage_meta, "prompt_token_count", 0) or 0
        completion_tokens = getattr(usage_meta, "candidates_token_count", 0) or 0
        total_tokens = getattr(usage_meta, "total_token_count", 0) or (prompt_tokens + completion_tokens)
    else:
        # Fallback approximation (4 chars ~ 1 token)
        prompt_tokens = max(1, (len(prompt) + len(system)) // 4)
        completion_tokens = max(1, len(text) // 4)
        total_tokens = prompt_tokens + completion_tokens

    cost_usd = model_audit.estimate_cost("gemini", prompt_tokens, completion_tokens)

    return LLMResponse(
        text=text,
        provider="gemini",
        model="gemini-3.8-flash",
        success=True,
        prompt_tokens=prompt_tokens,
        completion_tokens=completion_tokens,
        tokens_used=total_tokens,
        latency_ms=round(latency_ms, 2),
        cost_usd=cost_usd,
    )


async def _call_groq(prompt: str, system: str) -> LLMResponse:
    """Call Groq Llama 3.1 8B Instant (14,400 req/day free)."""
    import httpx
    from app.core.config import settings

    api_key = settings.llm.groq_api_key or os.getenv("GROQ_API_KEY", "")
    if not api_key:
        raise ValueError("GROQ_API_KEY not set in .env")

    start_time = time.perf_counter()
    async with httpx.AsyncClient(timeout=30) as client:
        resp = await client.post(
            "https://api.groq.com/openai/v1/chat/completions",
            headers={
                "Authorization": f"Bearer {api_key}",
                "Content-Type": "application/json",
            },
            json={
                "model": "openai/gpt-oss-20b",
                "messages": [
                    {"role": "system", "content": system},
                    {"role": "user",   "content": prompt},
                ],
                "max_tokens": 512,
                "temperature": 0.2,
            },
        )
        latency_ms = (time.perf_counter() - start_time) * 1000.0
        resp.raise_for_status()
        data = resp.json()
        text = data["choices"][0]["message"]["content"].strip()
        usage = data.get("usage", {})
        prompt_tokens = usage.get("prompt_tokens", 0)
        completion_tokens = usage.get("completion_tokens", 0)
        total_tokens = usage.get("total_tokens", prompt_tokens + completion_tokens)
        cost_usd = model_audit.estimate_cost("groq", prompt_tokens, completion_tokens)

        return LLMResponse(
            text=text,
            provider="groq",
            model="openai/gpt-oss-20b",
            success=True,
            prompt_tokens=prompt_tokens,
            completion_tokens=completion_tokens,
            tokens_used=total_tokens,
            latency_ms=round(latency_ms, 2),
            cost_usd=cost_usd,
        )



# ─────────────────────────────────────────────────────────────────────────────
# LLM Router
# ─────────────────────────────────────────────────────────────────────────────

class LLMRouter:
    """
    Tries providers in order. On rate-limit (429) or quota error,
    automatically falls through to the next provider.
    Last resort is a rule-based fallback that always returns something.
    """

    # Errors that should trigger fallback (rate limits / quota exhausted)
    FALLBACK_ERRORS = (
        "429",
        "quota",
        "rate limit",
        "resource_exhausted",
        "RESOURCE_EXHAUSTED",
        "too many requests",
    )

    def __init__(self):
        # Provider chain — Gemini first, Groq as fallback
        self._providers: list[tuple[str, Callable]] = [
            ("gemini", _call_gemini),
            ("groq",   _call_groq),
        ]
        # Track which providers are exhausted for the day (reset at midnight)
        self._exhausted: set[str] = set()
        self._total_calls: int = 0
        self._total_latency_ms: float = 0.0

    def get_call_totals(self) -> dict:
        return {"calls": self._total_calls, "time_ms": self._total_latency_ms}

    def _is_quota_error(self, error: Exception) -> bool:
        msg = str(error).lower()
        return any(marker.lower() in msg for marker in self.FALLBACK_ERRORS)

    async def complete(
        self,
        prompt: str,
        system: str = "You are a helpful assistant.",
        task: str = "general",                    # used for logging/tracing
        rule_based_fallback: Optional[str] = None,  # returned if all LLMs fail
        temperature: float = 0.0,
    ) -> LLMResponse:
        """
        Call LLMs in priority order. Falls back on 429/quota errors.
        Always returns an LLMResponse — never raises.
        """
        import json
        from dataclasses import asdict
        from app.core.config import settings
        from app.services.cache_manager import cache_manager, sha256_text

        input_hash = sha256_text(f"{system}\n{prompt}")
        cache_key = sha256_text(
            json.dumps(
                {
                    "model_chain": "gemini-3.8-flash|openai/gpt-oss-20b",
                    "prompt_version": settings.cache.prompt_version,
                    "input_hash": input_hash,
                    "temperature": temperature,
                },
                sort_keys=True,
            )
        )
        cached = cache_manager.get("llm_response", cache_key)
        if cached is not None:
            try:
                data = json.loads(cached["value"].decode("utf-8"))
                resp = LLMResponse(**data)
                cache_manager.record_llm_saved(
                    tokens=resp.tokens_used,
                    latency_ms=resp.latency_ms if resp.latency_ms > 0 else None,
                )
                logger.debug(f"[Cache] LLM hit for task={task} ({resp.tokens_used} tokens saved)")
                return resp
            except Exception as e:
                logger.debug(f"[Cache] LLM deserialize error: {e}")

        for provider_name, caller in self._providers:
            if provider_name in self._exhausted:
                logger.debug(f"[LLMRouter] Skipping {provider_name} (marked exhausted)")
                continue

            try:
                logger.debug(f"[LLMRouter] Trying {provider_name} for task={task}")
                response = await caller(prompt, system)
                self._total_calls += 1
                self._total_latency_ms += max(0.0, response.latency_ms)
                cache_manager.record_observed_latency("llm_response", response.latency_ms)
                logger.success(f"[LLMRouter] {provider_name} succeeded for task={task}")
                
                # Audit log successful call
                model_audit.record_call(
                    task=task,
                    provider=response.provider,
                    model=response.model,
                    prompt_tokens=response.prompt_tokens,
                    completion_tokens=response.completion_tokens,
                    latency_ms=response.latency_ms,
                    success=True,
                )
                if response.success and response.text and response.text.strip():
                    cache_manager.set(
                        "llm_response",
                        cache_key,
                        json.dumps(asdict(response), ensure_ascii=False).encode("utf-8"),
                        ttl_seconds=settings.cache.llm_response_ttl_seconds,
                        content_hash=input_hash,
                        metadata={"task": task, "provider": response.provider, "model": response.model},
                    )
                return response

            except Exception as e:
                is_quota = self._is_quota_error(e)
                if is_quota:
                    logger.warning(
                        f"[LLMRouter] {provider_name} quota exhausted for task={task}: {e}. "
                        f"Trying next provider..."
                    )
                    self._exhausted.add(provider_name)
                else:
                    # Non-quota error (network, bad key, etc.) — still try next
                    logger.warning(
                        f"[LLMRouter] {provider_name} error for task={task}: {e}. Trying next..."
                    )
                
                # Audit log failed attempt
                model_name = "gemini-3.8-flash" if provider_name == "gemini" else "openai/gpt-oss-20b"
                model_audit.record_call(
                    task=task,
                    provider=provider_name,
                    model=model_name,
                    prompt_tokens=max(1, len(prompt) // 4),
                    completion_tokens=0,
                    latency_ms=0.0,
                    success=False,
                    error=str(e),
                )

        # Both LLMs exhausted — fall back to rule-based (existing bot logic)
        fallback_text = rule_based_fallback or "I'm unable to process this right now. Please try again later."
        logger.warning(
            f"[LLMRouter] Gemini + Groq both exhausted for task={task}. Using rule-based fallback."
        )

        model_audit.record_call(
            task=task,
            provider="rule_based",
            model="none",
            prompt_tokens=0,
            completion_tokens=0,
            latency_ms=0.0,
            success=True,
        )

        return LLMResponse(
            text=fallback_text,
            provider="rule_based",
            model="none",
            success=False,
            error="All providers exhausted",
        )

    def reset_exhausted(self):
        """Call this at midnight or start of day to reset rate-limit memory."""
        if self._exhausted:
            logger.info(f"[LLMRouter] Resetting exhausted providers: {self._exhausted}")
        self._exhausted.clear()

    @property
    def active_provider(self) -> str:
        """Returns the name of the next provider that would be tried."""
        for name, _ in self._providers:
            if name not in self._exhausted:
                return name
        return "rule_based"  # both exhausted, bot uses existing logic


# ─────────────────────────────────────────────────────────────────────────────
# Singleton
# ─────────────────────────────────────────────────────────────────────────────

llm_router = LLMRouter()
