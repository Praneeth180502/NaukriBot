"""
Portal Handlers
One class per career portal platform. Each handler knows the exact
DOM structure of that platform and guides the apply flow step by step.
All handlers share the same base interface.
"""
from __future__ import annotations

import asyncio
import logging
from typing import Optional, Union

from playwright.async_api import Page, Frame, TimeoutError as PWTimeout

from company_apply.page_scanner import PageScanner
from company_apply.form_filler import FormFiller
from company_apply.profile_config import ApplicantProfile

logger = logging.getLogger("company_apply.portal_handlers")


# ── Base handler ──────────────────────────────────────────────────────────

class BasePortalHandler:
    """
    Base class for all portal handlers.
    Sub-classes override apply() and optionally _navigate_steps().
    """

    def __init__(self, page: Page, profile: ApplicantProfile):
        self.page = page
        self.profile = profile
        self.scanner = PageScanner()
        self.filler = FormFiller(profile)

    async def apply(self, job_url: str) -> bool:
        """Main entry point. Navigate to URL and complete the application."""
        raise NotImplementedError

    async def _scan_and_fill(self, context: Union[Page, Frame]) -> dict[str, bool]:
        """Scan current page/frame and fill all detected fields."""
        fields = await self.scanner.scan(context)
        return await self.filler.fill_all_fields(context, fields)

    async def _click(self, context: Union[Page, Frame], selectors: list[str], label: str = "") -> bool:
        """Try a list of selectors and click the first visible one."""
        for sel in selectors:
            try:
                el = await context.query_selector(sel)
                if el and await el.is_visible():
                    await el.click()
                    logger.debug(f"Clicked {label or sel}")
                    return True
            except Exception:
                continue
        return False

    async def _wait_for_any(
        self, context: Union[Page, Frame], selectors: list[str], timeout: int = 8000,
    ) -> Optional[str]:
        """Wait for any of the given selectors to appear. Returns matched selector."""
        for sel in selectors:
            try:
                await context.wait_for_selector(sel, timeout=timeout, state="visible")
                return sel
            except PWTimeout:
                continue
        return None

    async def _safe_text(self, context: Union[Page, Frame], selector: str) -> str:
        try:
            el = await context.query_selector(selector)
            if el:
                return (await el.inner_text()).strip()
        except Exception:
            pass
        return ""

    async def _is_success(self) -> bool:
        """Check common success indicators on the current page."""
        url = self.page.url.lower()
        if any(kw in url for kw in ["success", "thankyou", "thank-you", "applied", "confirm", "submitted"]):
            return True
        page_text = ""
        try:
            page_text = (await self.page.inner_text("body")).lower()
        except Exception:
            pass
        return any(kw in page_text for kw in [
            "application submitted", "thank you for applying",
            "successfully applied", "application received",
            "we have received your application", "you have applied",
        ])


# ── Generic Handler ───────────────────────────────────────────────────────

class GenericPortalHandler(BasePortalHandler):
    """
    Fallback handler for any career portal.
    Strategy:
      1. Navigate to the job URL.
      2. Click Apply / Apply Now button.
      3. Scan the resulting page and fill all detected fields.
      4. Look for multi-step Next buttons and continue filling each step.
      5. Click final Submit.
    """

    _APPLY_BTN_SELECTORS = [
        "button:has-text('Apply Now')",
        "button:has-text('Apply')",
        "a:has-text('Apply Now')",
        "a:has-text('Apply')",
        "[role='button']:has-text('Apply Now')",
        "[role='button']:has-text('Apply')",
        ".apply-btn", ".apply-button",
        "[class*='apply' i][class*='btn' i]",
        "[class*='apply' i][class*='button' i]",
        "#apply-btn", "#apply-button",
    ]

    _NEXT_BTN_SELECTORS = [
        "button:has-text('Next')",
        "button:has-text('Continue')",
        "button:has-text('Next Step')",
        "[role='button']:has-text('Next')",
        "[role='button']:has-text('Continue')",
        ".next-btn", ".btn-next", ".continue-btn",
    ]

    _SUBMIT_BTN_SELECTORS = [
        "button:has-text('Submit Application')",
        "button:has-text('Submit')",
        "button:has-text('Send Application')",
        "button:has-text('Complete Application')",
        "button:has-text('Finish')",
        "[type='submit']",
        "[role='button']:has-text('Submit')",
    ]

    async def apply(self, job_url: str) -> bool:
        logger.info(f"[Generic] Navigating to {job_url}")

        try:
            await self.page.goto(job_url, wait_until="domcontentloaded", timeout=30_000)
            await asyncio.sleep(2)

            # Click the Apply button if present
            clicked = await self._click(self.page, self._APPLY_BTN_SELECTORS, "Apply button")
            if clicked:
                await asyncio.sleep(2)

            # Check if navigated to a new page / modal opened
            max_steps = 8
            for step in range(1, max_steps + 1):
                logger.info(f"[Generic] Step {step}/{max_steps}")

                # Check for iframes (some portals embed the form)
                context = await self._get_form_context()

                # Scan + fill
                results = await self._scan_and_fill(context)
                filled_count = sum(1 for v in results.values() if v)
                logger.info(f"[Generic] Step {step}: filled {filled_count}/{len(results)} fields")

                # Check success
                if await self._is_success():
                    logger.info("[Generic] ✅ Application submitted successfully!")
                    return True

                # Try Next button
                next_clicked = await self._click(context, self._NEXT_BTN_SELECTORS, "Next")
                if not next_clicked:
                    # No more Next buttons — try Submit
                    submit_clicked = await self._click(context, self._SUBMIT_BTN_SELECTORS, "Submit")
                    if submit_clicked:
                        await asyncio.sleep(3)
                        return await self._is_success()
                    else:
                        logger.info(f"[Generic] No Next/Submit found at step {step}")
                        break

                await asyncio.sleep(2)

            return await self._is_success()

        except Exception as e:
            logger.error(f"[Generic] Apply error: {e}")
            return False

    async def _get_form_context(self) -> Union[Page, Frame]:
        """Return the page or the main iframe if the form is inside one."""
        for frame in self.page.frames:
            if frame.url and frame.url != self.page.url:
                try:
                    # Check if this frame has form elements
                    count = await frame.evaluate("document.querySelectorAll('input, select, textarea').length")
                    if count > 0:
                        logger.debug(f"Using iframe as form context: {frame.url}")
                        return frame
                except Exception:
                    continue
        return self.page


# ── Greenhouse Handler ────────────────────────────────────────────────────

class GreenhouseHandler(BasePortalHandler):
    """
    Handler for Greenhouse (boards.greenhouse.io / jobs.greenhouse.io).
    Greenhouse uses a single-page form at /jobs/<id>/applications/new
    """

    _SUBMIT_SELECTORS = [
        "input[type='submit']",
        "button[type='submit']",
        "#submit_app",
        ".submit-app",
        "button:has-text('Submit Application')",
        "button:has-text('Submit')",
    ]

    async def apply(self, job_url: str) -> bool:
        logger.info(f"[Greenhouse] Navigating to {job_url}")

        try:
            # Convert job view URL to application URL if needed
            apply_url = self._to_apply_url(job_url)
            await self.page.goto(apply_url, wait_until="domcontentloaded", timeout=30_000)
            await asyncio.sleep(2)

            # Greenhouse typically has one form — scan and fill
            fields = await self.scanner.scan(self.page)
            await self.filler.fill_all_fields(self.page, fields)

            await asyncio.sleep(1)

            # Submit
            submitted = await self._click(self.page, self._SUBMIT_SELECTORS, "Submit")
            if submitted:
                await asyncio.sleep(3)
                return await self._is_success()

            return False

        except Exception as e:
            logger.error(f"[Greenhouse] Apply error: {e}")
            return False

    def _to_apply_url(self, url: str) -> str:
        """Convert a Greenhouse job listing URL to the application form URL."""
        import re
        # https://boards.greenhouse.io/company/jobs/12345 → .../applications/new
        if "/applications/new" in url:
            return url
        match = re.search(r"(https://[^/]*greenhouse\.io/\S+/jobs/\d+)", url)
        if match:
            return match.group(1) + "/applications/new"
        return url


# ── Lever Handler ─────────────────────────────────────────────────────────

class LeverHandler(BasePortalHandler):
    """
    Handler for Lever (jobs.lever.co).
    Lever has a simple one-page form after clicking Apply.
    """

    _APPLY_BTN_SELECTORS = [
        ".postings-btn-submit",
        "a:has-text('Apply for this job')",
        "a:has-text('Apply Now')",
        ".btn-apply",
    ]

    _SUBMIT_SELECTORS = [
        "button:has-text('Submit Application')",
        "input[type='submit']",
        "button[type='submit']",
        "#btn-submit",
    ]

    async def apply(self, job_url: str) -> bool:
        logger.info(f"[Lever] Navigating to {job_url}")

        try:
            await self.page.goto(job_url, wait_until="domcontentloaded", timeout=30_000)
            await asyncio.sleep(2)

            # Click apply button
            clicked = await self._click(self.page, self._APPLY_BTN_SELECTORS, "Apply")
            if clicked:
                await asyncio.sleep(2)

            # Scan and fill
            fields = await self.scanner.scan(self.page)
            await self.filler.fill_all_fields(self.page, fields)
            await asyncio.sleep(1)

            # Submit
            submitted = await self._click(self.page, self._SUBMIT_SELECTORS, "Submit")
            if submitted:
                await asyncio.sleep(3)
                return await self._is_success()

            return False

        except Exception as e:
            logger.error(f"[Lever] Apply error: {e}")
            return False


# ── Workday Handler — SKIPPED ────────────────────────────────────────────

class WorkdaySkipHandler(BasePortalHandler):
    """
    Workday (myworkdayjobs.com) is intentionally skipped.
    It is an extremely complex multi-step SPA that is unreliable to automate.
    Any Workday URL is immediately rejected without opening the page.
    """

    async def apply(self, job_url: str) -> bool:
        logger.warning(
            f"[Workday] ⏭  SKIPPED — Workday portals are not supported. "
            f"Apply manually at: {job_url}"
        )
        return False


# ── SmartRecruiters Handler ───────────────────────────────────────────────

class SmartRecruitersHandler(BasePortalHandler):
    """
    Handler for SmartRecruiters (jobs.smartrecruiters.com).
    SmartRecruiters has a 3-step flow: Profile → Questions → Review
    """

    _APPLY_BTN_SELECTORS = [
        "button:has-text('Apply Now')",
        ".applying-button",
        "#st-applicant-sign-up-form-submit",
        "button[data-action='apply']",
    ]

    _NEXT_SELECTORS = [
        "button:has-text('Next')",
        "button:has-text('Continue')",
        ".navigation-button.pull-right",
        "[class*='next-button' i]",
    ]

    _SUBMIT_SELECTORS = [
        "button:has-text('Submit Application')",
        "button:has-text('Submit')",
        "#submit-application",
        "[class*='submit' i][class*='button' i]",
    ]

    async def apply(self, job_url: str) -> bool:
        logger.info(f"[SmartRecruiters] Navigating to {job_url}")

        try:
            await self.page.goto(job_url, wait_until="domcontentloaded", timeout=30_000)
            await asyncio.sleep(2)

            # Click Apply
            await self._click(self.page, self._APPLY_BTN_SELECTORS, "Apply")
            await asyncio.sleep(2)

            # Multi-step
            max_steps = 6
            for step in range(1, max_steps + 1):
                logger.info(f"[SmartRecruiters] Step {step}")

                if await self._is_success():
                    return True

                fields = await self.scanner.scan(self.page)
                if fields:
                    await self.filler.fill_all_fields(self.page, fields)
                    await asyncio.sleep(1)

                # Next or Submit
                if not await self._click(self.page, self._SUBMIT_SELECTORS, "Submit"):
                    if not await self._click(self.page, self._NEXT_SELECTORS, "Next"):
                        break
                await asyncio.sleep(2)

            return await self._is_success()

        except Exception as e:
            logger.error(f"[SmartRecruiters] Apply error: {e}")
            return False


# ── BambooHR Handler ──────────────────────────────────────────────────────

class BambooHRHandler(BasePortalHandler):
    """Handler for BambooHR career portals."""

    _APPLY_SELECTORS = [
        "a:has-text('Apply')",
        "button:has-text('Apply')",
        ".btn-apply",
        "#apply-btn",
    ]

    _SUBMIT_SELECTORS = [
        "button:has-text('Submit Application')",
        "button:has-text('Submit')",
        "input[type='submit']",
    ]

    async def apply(self, job_url: str) -> bool:
        logger.info(f"[BambooHR] Navigating to {job_url}")

        try:
            await self.page.goto(job_url, wait_until="domcontentloaded", timeout=30_000)
            await asyncio.sleep(2)

            await self._click(self.page, self._APPLY_SELECTORS, "Apply")
            await asyncio.sleep(2)

            fields = await self.scanner.scan(self.page)
            await self.filler.fill_all_fields(self.page, fields)
            await asyncio.sleep(1)

            submitted = await self._click(self.page, self._SUBMIT_SELECTORS, "Submit")
            if submitted:
                await asyncio.sleep(3)
                return await self._is_success()

            return False

        except Exception as e:
            logger.error(f"[BambooHR] Apply error: {e}")
            return False


# ── Handler Factory ───────────────────────────────────────────────────────

from company_apply.portal_detector import PortalType

# Portals that are permanently skipped — too complex / unreliable to automate
_SKIPPED_PORTALS = {
    PortalType.WORKDAY,
}


def get_handler(portal_type: PortalType, page: Page, profile: ApplicantProfile) -> BasePortalHandler:
    """Return the appropriate handler for the detected portal type."""

    # Hard skip — return immediately without even opening the page
    if portal_type in _SKIPPED_PORTALS:
        logger.warning(
            f"⏭  Portal '{portal_type.value}' is in the skip list — will not attempt to apply."
        )
        return WorkdaySkipHandler(page, profile)

    handlers = {
        PortalType.GREENHOUSE:      GreenhouseHandler,
        PortalType.LEVER:           LeverHandler,
        PortalType.SMARTRECRUITERS: SmartRecruitersHandler,
        PortalType.BAMBOOHR:        BambooHRHandler,
        PortalType.GENERIC:         GenericPortalHandler,
        # Unmapped types fall back to generic
        PortalType.ICIMS:           GenericPortalHandler,
        PortalType.TALEO:           GenericPortalHandler,
        PortalType.SUCCESSFACTORS:  GenericPortalHandler,
    }
    handler_class = handlers.get(portal_type, GenericPortalHandler)
    logger.info(f"Using handler: {handler_class.__name__} for portal: {portal_type.value}")
    return handler_class(page, profile)

