"""
LightpandaFetcher — async wrapper around the `lightpanda` CLI.

Lightpanda is a headless browser written in Zig (not a Chromium fork).
It is 9× faster and uses 16× less RAM than Headless Chrome for stateless
read-only page fetches (no login, no cookies required).

Usage:
    from app.scrapers.lightpanda_fetcher import LightpandaFetcher

    if LightpandaFetcher.is_available():
        markdown = await LightpandaFetcher.fetch_markdown(url)

Falls back gracefully to ``None`` when the binary is not installed, so
callers can transparently fall back to Playwright with no code changes.

How to install lightpanda (Linux / WSL2 / Docker):
    curl -L -o /usr/local/bin/lightpanda \\
        https://github.com/lightpanda-io/browser/releases/download/nightly/lightpanda-x86_64-linux
    chmod +x /usr/local/bin/lightpanda

Windows native: NOT supported. Use Docker (set INSTALL_LIGHTPANDA=true in
docker-compose build args) or WSL2 + the Linux install steps above.

Override binary location with the LIGHTPANDA_BIN environment variable.
"""
from __future__ import annotations

import asyncio
import json
import os
import shutil
from typing import Optional

from app.core.logging import logger


class LightpandaFetcher:
    """
    Async, zero-dependency wrapper around the Lightpanda CLI.

    All methods are class-methods so no instance management is needed.
    The binary path is resolved once and cached for the lifetime of the process.
    """

    # Resolved binary path (cached after first lookup)
    _binary: Optional[str] = None
    # None = not yet checked, True/False = result
    _available: Optional[bool] = None

    # Default per-request timeout in seconds
    DEFAULT_TIMEOUT: int = 20

    # ── Binary discovery ──────────────────────────────────────────────────────

    @classmethod
    def _find_binary(cls) -> Optional[str]:
        """
        Locate the lightpanda binary.
        Checks LIGHTPANDA_BIN env var first, then the system PATH.
        Result is cached so the filesystem is only scanned once.
        """
        if cls._available is not None:
            return cls._binary

        candidate = os.getenv("LIGHTPANDA_BIN") or shutil.which("lightpanda")
        cls._binary = candidate
        cls._available = candidate is not None

        if cls._available:
            logger.info(f"[Lightpanda] Binary found: {candidate} — fast fetch enabled")
        else:
            logger.debug(
                "[Lightpanda] Binary not found — fast fetch disabled. "
                "Install from https://github.com/lightpanda-io/browser/releases/tag/nightly "
                "or set INSTALL_LIGHTPANDA=true in docker-compose build args."
            )
        return cls._binary

    @classmethod
    def is_available(cls) -> bool:
        """Return True if the lightpanda binary is installed and reachable."""
        return cls._find_binary() is not None

    # ── Fetch methods ─────────────────────────────────────────────────────────

    @classmethod
    async def fetch_markdown(
        cls,
        url: str,
        timeout: int = DEFAULT_TIMEOUT,
    ) -> Optional[str]:
        """
        Fetch a URL and return its content rendered as Markdown.

        Runs ``lightpanda fetch --dump markdown <url>`` as an async subprocess.
        Full JavaScript is executed (V8 engine) — Ajax, SPAs, and dynamic
        content all work, just like a real browser. No cookies or session
        state are used, so this is safe for any public / read-only page.

        Args:
            url:     The URL to fetch.
            timeout: Subprocess timeout in seconds (default 20 s).

        Returns:
            Markdown string on success, or ``None`` on any failure so the
            caller can fall back to Playwright transparently.
        """
        binary = cls._find_binary()
        if not binary:
            return None

        try:
            proc = await asyncio.create_subprocess_exec(
                binary,
                "fetch",
                "--dump", "markdown",
                "--log-level", "error",   # suppress info/debug noise on stderr
                url,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
            )
            stdout, stderr = await asyncio.wait_for(
                proc.communicate(), timeout=timeout
            )

            if proc.returncode != 0:
                err_snippet = stderr.decode("utf-8", errors="replace")[:300]
                logger.debug(
                    f"[Lightpanda] fetch --dump markdown failed "
                    f"(exit {proc.returncode}) for {url}: {err_snippet}"
                )
                return None

            text = stdout.decode("utf-8", errors="replace").strip()
            if not text:
                logger.debug(f"[Lightpanda] Empty response for {url}")
                return None

            # Detect login-redirect pages (login pages are short + contain keywords)
            preview = text[:800].lower()
            if len(text) < 300 or (
                ("please login" in preview or "sign in to continue" in preview)
                and "job" not in preview
            ):
                logger.debug(f"[Lightpanda] Possible login-redirect for {url} — discarding")
                return None

            logger.debug(f"[Lightpanda] fetch_markdown OK ({len(text)} chars) for {url}")
            return text

        except asyncio.TimeoutError:
            logger.debug(f"[Lightpanda] fetch_markdown timed out after {timeout}s for {url}")
            return None
        except Exception as exc:
            logger.debug(f"[Lightpanda] fetch_markdown unexpected error for {url}: {exc}")
            return None

    @classmethod
    async def fetch_structured_data(
        cls,
        url: str,
        timeout: int = DEFAULT_TIMEOUT,
    ) -> Optional[dict]:
        """
        Fetch a URL and return its structured metadata as a Python dict.

        Runs ``lightpanda fetch --dump structured_data <url>``.
        The output is JSON extracted from the page's JSON-LD blocks,
        OpenGraph tags, Twitter cards, and ``<meta>`` tags.

        Useful for job pages that embed salary/title/company in JSON-LD —
        gives you pre-parsed fields without brittle CSS selectors.

        Returns:
            Dict with structured data on success, or ``None`` on any failure.
        """
        binary = cls._find_binary()
        if not binary:
            return None

        try:
            proc = await asyncio.create_subprocess_exec(
                binary,
                "fetch",
                "--dump", "structured_data",
                "--log-level", "error",
                url,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
            )
            stdout, stderr = await asyncio.wait_for(
                proc.communicate(), timeout=timeout
            )

            if proc.returncode != 0:
                return None

            text = stdout.decode("utf-8", errors="replace").strip()
            if not text:
                return None

            data = json.loads(text)
            logger.debug(f"[Lightpanda] fetch_structured_data OK for {url}")
            return data

        except asyncio.TimeoutError:
            logger.debug(f"[Lightpanda] fetch_structured_data timed out for {url}")
            return None
        except json.JSONDecodeError as exc:
            logger.debug(f"[Lightpanda] structured_data JSON parse error for {url}: {exc}")
            return None
        except Exception as exc:
            logger.debug(f"[Lightpanda] fetch_structured_data unexpected error for {url}: {exc}")
            return None
