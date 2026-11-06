"""
The `@guardrail` decorator — a reusable wrapper for any AI call.

Handles, in order:
  1. rate limiting (a budget bucket, e.g. "llm")
  2. input sanitisation of named args via pipeline.prepare_for_ai(...)
  3. calling the wrapped function
  4. output validation (validate_output callable -> Validation or bool)
  5. fail-safe: returns `fallback` on any guardrail trip instead of raising

Works for both async and sync functions.
"""
from __future__ import annotations

import functools
import inspect
from typing import Callable, Iterable, Optional

from app.guardrails._log import logger


def guardrail(
    *,
    rate: Optional[str] = None,
    sanitize: Optional[Iterable[str]] = None,
    kind: str = "job",
    validate_output: Optional[Callable] = None,
    fallback: Optional[str] = None,
):
    sanitize = list(sanitize or [])

    def decorator(func):
        @functools.wraps(func)
        async def async_wrapper(*args, **kwargs):
            return await _run(func, args, kwargs, is_async=True)

        @functools.wraps(func)
        def sync_wrapper(*args, **kwargs):
            return _run(func, args, kwargs, is_async=False)

        return async_wrapper if inspect.iscoroutinefunction(func) else sync_wrapper

    async def _awrap(coro_or_val):
        return await coro_or_val

    def _run(func, args, kwargs, is_async):
        from app.guardrails.pipeline import get_pipeline
        g = get_pipeline()

        # bind positional args to parameter names so `sanitize` can find them
        try:
            bound = inspect.signature(func).bind(*args, **kwargs)
            bound.apply_defaults()
            named = dict(bound.arguments)
        except TypeError:
            named = dict(kwargs)

        # 1 + 2: rate + sanitise
        try:
            for field in sanitize:
                if field in named and isinstance(named[field], str):
                    named[field] = g.prepare_for_ai(named[field], kind, rate=rate)
            if rate and not sanitize:
                g.limiter.acquire(rate)
        except Exception as e:
            logger.warning(f"[guardrail] input blocked for {func.__name__}: {e}")
            return _maybe_async(is_async, _const(fallback))

        # 3: call
        try:
            result = func(**named) if not args else func(*args, **kwargs)
        except Exception as e:
            logger.error(f"[guardrail] {func.__name__} raised: {e}")
            return _maybe_async(is_async, _const(fallback))

        if is_async:
            async def _finish():
                out = await result
                return _validate(out, named, g, func, validate_output, fallback)
            return _finish()
        return _validate(result, named, g, func, validate_output, fallback)

    def _validate(out, named, g, func, validate_output, fallback):
        if validate_output is not None:
            try:
                res = validate_output(out, named)
                ok = res.passed if hasattr(res, "passed") else bool(res)
                if not ok:
                    reason = getattr(res, "message", "output rejected")
                    logger.warning(f"[guardrail] output rejected for {func.__name__}: {reason}")
                    return fallback if fallback is not None else out
            except Exception as e:
                logger.error(f"[guardrail] validate_output error for {func.__name__}: {e}")
                return fallback if fallback is not None else out
        return out

    return decorator


def _const(v):
    async def _c():
        return v
    return _c()


def _maybe_async(is_async, coro):
    if is_async:
        async def _wait():
            return await coro
        return _wait()
    return coro
