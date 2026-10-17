"""
Apply Engine — Main Orchestrator
The single entry point for the company portal auto-apply service.
Usage:
    engine = ApplyEngine(profile)
    result = await engine.apply("https://jobs.greenhouse.io/company/jobs/123456")
"""
from __future__ import annotations

import asyncio
import json
import logging
import time
from dataclasses import dataclass, field, asdict
from datetime import datetime
from pathlib import Path
from typing import List, Optional

from playwright.async_api import async_playwright, Browser, BrowserContext, Page

from company_apply.portal_detector import detect_portal, PortalType, PortalInfo
from company_apply.portal_handlers import get_handler
from company_apply.profile_config import ApplicantProfile

logger = logging.getLogger("company_apply.engine")


# ── Result dataclass ──────────────────────────────────────────────────────

@dataclass
class ApplyResult:
    url: str
    success: bool
    portal_type: str
    portal_detected_by: str
    confidence: float
    skipped: bool = False   # True when portal is in the skip list
    fields_filled: int = 0
    fields_failed: int = 0
    error: str = ""
    duration_seconds: float = 0.0
    timestamp: str = field(default_factory=lambda: datetime.utcnow().isoformat())

    def to_dict(self) -> dict:
        return asdict(self)

    def __str__(self) -> str:
        if self.skipped:
            status = "⏭  SKIPPED"
        elif self.success:
            status = "✅ SUCCESS"
        else:
            status = "❌ FAILED "
        return (
            f"{status} | {self.portal_type:15s} | "
            f"{self.url[:60]} | "
            f"{self.duration_seconds:.1f}s"
        )


# ── Engine ────────────────────────────────────────────────────────────────

class ApplyEngine:
    """
    Orchestrates the full company portal apply flow:
      1. Launch browser (Playwright)
      2. Detect portal type from URL + page content
      3. Route to the appropriate handler
      4. Handler fills the form and submits
      5. Return structured ApplyResult

    Supports parallel execution: set max_workers > 1 to run multiple
    browser instances simultaneously against DIFFERENT company websites.
    (Naukri is never involved — these are direct company portal visits.)
    """

    def __init__(
        self,
        profile: ApplicantProfile,
        headless: bool = False,
        slow_mo_ms: int = 50,
        timeout_seconds: int = 120,
        max_workers: int = 1,
        results_dir: str = "company_apply/results",
    ):
        self.profile = profile
        self.headless = headless
        self.slow_mo_ms = slow_mo_ms
        self.timeout_seconds = timeout_seconds
        self.max_workers = max(1, max_workers)
        self.results_dir = Path(results_dir)
        self.results_dir.mkdir(parents=True, exist_ok=True)
        self._results: List[ApplyResult] = []
        self._lock = asyncio.Lock()  # protects _results and file writes

    # ── Single URL apply ──────────────────────────────────────────────────

    async def apply(self, job_url: str) -> ApplyResult:
        """Navigate to a company career URL and complete the application."""
        start = time.monotonic()

        async with async_playwright() as pw:
            browser, context, page = await self._launch_browser(pw)
            try:
                result = await self._apply_with_page(page, job_url)
            except Exception as e:
                logger.error(f"Unhandled error for {job_url}: {e}")
                result = ApplyResult(
                    url=job_url,
                    success=False,
                    portal_type=PortalType.GENERIC.value,
                    portal_detected_by="error",
                    confidence=0.0,
                    error=str(e),
                )
            finally:
                result.duration_seconds = round(time.monotonic() - start, 2)
                await browser.close()

        self._results.append(result)
        self._save_result(result)
        logger.info(str(result))
        return result

    # ── Batch apply ───────────────────────────────────────────────────────

    async def apply_batch(
        self,
        urls: List[str],
        delay_between_seconds: float = 3.0,
    ) -> List[ApplyResult]:
        """
        Apply to multiple company career URLs.
        Uses max_workers parallel browser instances.
        Each worker gets its own Chromium browser — fully isolated.
        """
        total = len(urls)
        workers = self.max_workers

        if workers <= 1:
            # Sequential mode (same as before)
            return await self._batch_sequential(urls, delay_between_seconds)

        # ── Parallel mode ─────────────────────────────────────────────────
        logger.info(
            f"Starting PARALLEL batch apply: {total} jobs, {workers} workers"
        )
        semaphore = asyncio.Semaphore(workers)
        results: List[ApplyResult] = [None] * total  # preserve order
        completed = 0

        async def _worker(idx: int, url: str):
            nonlocal completed

            # Check skip list BEFORE acquiring a semaphore slot
            from company_apply.portal_handlers import _SKIPPED_PORTALS
            portal_info = detect_portal(url)
            if portal_info.portal_type in _SKIPPED_PORTALS:
                result = ApplyResult(
                    url=url,
                    success=False,
                    skipped=True,
                    portal_type=portal_info.portal_type.value,
                    portal_detected_by=portal_info.detected_by,
                    confidence=portal_info.confidence,
                    error="Portal is in skip list — apply manually.",
                )
                logger.warning(f"[{idx+1}/{total}] ⏭  Skipped (Workday): {url[:60]}")
                results[idx] = result
                async with self._lock:
                    self._results.append(result)
                    self._save_result(result)
                completed += 1
                return

            async with semaphore:
                logger.info(
                    f"[{idx+1}/{total}] 🚀 Worker acquired — applying to: {url[:70]}"
                )
                start = time.monotonic()
                try:
                    async with async_playwright() as pw:
                        browser, context, page = await self._launch_browser(pw)
                        try:
                            result = await self._apply_with_page(page, url)
                        except Exception as e:
                            logger.error(f"[{idx+1}/{total}] Error: {e}")
                            result = ApplyResult(
                                url=url,
                                success=False,
                                portal_type=PortalType.GENERIC.value,
                                portal_detected_by="error",
                                confidence=0.0,
                                error=str(e),
                            )
                        finally:
                            result.duration_seconds = round(
                                time.monotonic() - start, 2
                            )
                            await browser.close()
                except Exception as e:
                    result = ApplyResult(
                        url=url,
                        success=False,
                        portal_type=PortalType.GENERIC.value,
                        portal_detected_by="browser_error",
                        confidence=0.0,
                        error=f"Browser launch failed: {e}",
                    )

                results[idx] = result
                async with self._lock:
                    self._results.append(result)
                    self._save_result(result)
                completed += 1
                logger.info(
                    f"[{idx+1}/{total}] {result}  ({completed}/{total} done)"
                )

                # Small stagger to avoid all workers finishing and restarting
                # at the exact same instant
                await asyncio.sleep(delay_between_seconds * 0.3)

        # Launch all workers
        tasks = [
            asyncio.create_task(_worker(idx, url))
            for idx, url in enumerate(urls)
        ]
        await asyncio.gather(*tasks)

        self._print_summary(results)
        return results

    async def _batch_sequential(
        self,
        urls: List[str],
        delay_between_seconds: float,
    ) -> List[ApplyResult]:
        """Original sequential batch — 1 URL at a time."""
        results: List[ApplyResult] = []
        total = len(urls)
        logger.info(f"Starting sequential batch apply: {total} jobs")

        for idx, url in enumerate(urls, 1):
            logger.info(f"[{idx}/{total}] Applying to: {url}")
            result = await self.apply(url)
            results.append(result)

            if idx < total:
                logger.info(f"Waiting {delay_between_seconds}s...")
                await asyncio.sleep(delay_between_seconds)

        self._print_summary(results)
        return results

    # ── Core apply logic ──────────────────────────────────────────────────

    async def _apply_with_page(self, page: Page, job_url: str) -> ApplyResult:
        """Run portal detection + handler on an open page."""

        # Step 1: Detect portal from URL immediately
        portal_info: PortalInfo = detect_portal(job_url)
        logger.info(
            f"Portal detected from URL: {portal_info.portal_type.value} "
            f"(confidence={portal_info.confidence:.2f}) — {portal_info.detected_by}"
        )

        # Step 2: Early exit for skipped portals — no browser needed
        from company_apply.portal_handlers import _SKIPPED_PORTALS
        if portal_info.portal_type in _SKIPPED_PORTALS:
            logger.warning(
                f"⏭  '{portal_info.portal_type.value}' is in the skip list. "
                f"Apply manually: {job_url}"
            )
            return ApplyResult(
                url=job_url,
                success=False,
                skipped=True,
                portal_type=portal_info.portal_type.value,
                portal_detected_by=portal_info.detected_by,
                confidence=portal_info.confidence,
                error="Portal is in skip list — apply manually.",
            )

        # Step 3: If low confidence, load the page and check HTML too
        if portal_info.confidence < 0.7:
            try:
                await page.goto(job_url, wait_until="domcontentloaded", timeout=30_000)
                await asyncio.sleep(1.5)
                html = await page.content()
                portal_info = detect_portal(job_url, html)
                logger.info(
                    f"Portal re-detected from page content: {portal_info.portal_type.value} "
                    f"(confidence={portal_info.confidence:.2f})"
                )
                # Re-check skip list after re-detection
                if portal_info.portal_type in _SKIPPED_PORTALS:
                    logger.warning(
                        f"⏭  '{portal_info.portal_type.value}' detected from page content — skipping."
                    )
                    return ApplyResult(
                        url=job_url,
                        success=False,
                        skipped=True,
                        portal_type=portal_info.portal_type.value,
                        portal_detected_by=portal_info.detected_by,
                        confidence=portal_info.confidence,
                        error="Portal is in skip list — apply manually.",
                    )
            except Exception as e:
                logger.warning(f"Could not load page for portal detection: {e}")

        # Step 4: Get the right handler and apply
        handler = get_handler(portal_info.portal_type, page, self.profile)
        success = await asyncio.wait_for(
            handler.apply(job_url),
            timeout=self.timeout_seconds,
        )

        return ApplyResult(
            url=job_url,
            success=success,
            portal_type=portal_info.portal_type.value,
            portal_detected_by=portal_info.detected_by,
            confidence=portal_info.confidence,
            error="",
        )

    # ── Browser setup ─────────────────────────────────────────────────────

    async def _launch_browser(
        self, pw
    ) -> tuple[Browser, BrowserContext, Page]:
        """Launch a Playwright browser with human-like settings."""
        browser = await pw.chromium.launch(
            headless=self.headless,
            slow_mo=self.slow_mo_ms,
            args=[
                "--no-sandbox",
                "--disable-blink-features=AutomationControlled",
                "--disable-infobars",
            ],
        )
        context = await browser.new_context(
            viewport={"width": 1440, "height": 900},
            user_agent=(
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) "
                "Chrome/122.0.0.0 Safari/537.36"
            ),
            locale="en-US",
            timezone_id="Asia/Kolkata",
        )

        # Remove automation detection signals
        await context.add_init_script("""
            Object.defineProperty(navigator, 'webdriver', { get: () => undefined });
            window.chrome = { runtime: {} };
        """)

        page = await context.new_page()
        return browser, context, page

    # ── Results persistence ───────────────────────────────────────────────

    def _save_result(self, result: ApplyResult):
        """Append result to a JSON Lines log file."""
        log_file = self.results_dir / "apply_log.jsonl"
        try:
            with open(log_file, "a", encoding="utf-8") as f:
                f.write(json.dumps(result.to_dict()) + "\n")
        except Exception as e:
            logger.error(f"Failed to save result: {e}")

    def _print_summary(self, results: List[ApplyResult]):
        """Print a summary table after a batch run."""
        total   = len(results)
        skipped = sum(1 for r in results if r.skipped)
        success = sum(1 for r in results if r.success)
        failed  = total - success - skipped

        print("\n" + "=" * 70)
        print(f"  BATCH APPLY SUMMARY — {total} jobs")
        print("=" * 70)
        print(f"  ✅ Success : {success}")
        print(f"  ❌ Failed  : {failed}")
        print(f"  ⏭  Skipped : {skipped}")
        print("-" * 70)
        for r in results:
            if r.skipped:
                icon = "⏭ "
            elif r.success:
                icon = "✅"
            else:
                icon = "❌"
            print(f"  {icon}  [{r.portal_type:15s}]  {r.url[:55]}")
        print("=" * 70 + "\n")


    def load_results(self) -> List[ApplyResult]:
        """Load all previous results from the log file."""
        log_file = self.results_dir / "apply_log.jsonl"
        if not log_file.exists():
            return []
        results = []
        with open(log_file, encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if line:
                    try:
                        d = json.loads(line)
                        results.append(ApplyResult(**d))
                    except Exception:
                        continue
        return results
