"""
Logger shim for the guardrails package.

Prefers the project's Loguru logger (app.core.logging). Falls back to a
plain stdlib logger so the guardrail layer stays importable even in
isolated contexts (e.g. unit tests without the full app config).
"""
from __future__ import annotations

try:  # normal runtime path
    from app.core.logging import logger  # type: ignore
except Exception:  # pragma: no cover - fallback for standalone use
    import logging

    _stdlib = logging.getLogger("guardrails")
    if not _stdlib.handlers:
        _h = logging.StreamHandler()
        _h.setFormatter(logging.Formatter("%(asctime)s | %(levelname)s | guardrails | %(message)s"))
        _stdlib.addHandler(_h)
        _stdlib.setLevel(logging.INFO)

    class _Logger:
        """Minimal wrapper so `.success()` (a Loguru-only method) never crashes."""

        def __init__(self, log):
            self._log = log

        def debug(self, m, *a, **k):   self._log.debug(m, *a)
        def info(self, m, *a, **k):    self._log.info(m, *a)
        def warning(self, m, *a, **k): self._log.warning(m, *a)
        def error(self, m, *a, **k):   self._log.error(m, *a)
        def critical(self, m, *a, **k):self._log.critical(m, *a)
        def success(self, m, *a, **k): self._log.info(m, *a)

    logger = _Logger(_stdlib)  # type: ignore
