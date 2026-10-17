"""
Company Portal Auto-Apply — CLI Runner

FIRST TIME SETUP:
    python -m company_apply.setup_wizard
    (Asks all your personal details interactively and saves them)

APPLY TO A SINGLE JOB:
    python -m company_apply.run --url "https://jobs.greenhouse.io/company/jobs/123456"

BATCH APPLY (one URL per line in a text file):
    python -m company_apply.run --file company_apply/urls.txt

DRY-RUN (see what fields would be filled WITHOUT submitting):
    python -m company_apply.run --url "..." --dry-run

RE-RUN SETUP WIZARD:
    python -m company_apply.run --setup

HEADLESS (no visible browser):
    python -m company_apply.run --url "..." --headless
"""
from __future__ import annotations

import argparse
import asyncio
import logging
import sys
from pathlib import Path

# ── Ensure results dir exists before logging starts ───────────────────────
Path("company_apply/results").mkdir(parents=True, exist_ok=True)

# ── Logging setup ─────────────────────────────────────────────────────────
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)-8s | %(name)s | %(message)s",
    datefmt="%H:%M:%S",
    handlers=[
        logging.StreamHandler(sys.stdout),
        logging.FileHandler("company_apply/results/run.log", mode="a", encoding="utf-8"),
    ],
)
logger = logging.getLogger("company_apply.run")


# ── Dry-run mode ──────────────────────────────────────────────────────────

async def dry_run(url: str, profile):
    """Scan the page, classify fields, and print the plan — without submitting."""
    from playwright.async_api import async_playwright
    from company_apply.portal_detector import detect_portal
    from company_apply.page_scanner import PageScanner
    from company_apply.form_filler import FormFiller
    from company_apply.portal_handlers import get_handler

    print(f"\n{'='*65}")
    print(f"  DRY RUN — {url}")
    print(f"{'='*65}")

    async with async_playwright() as pw:
        browser = await pw.chromium.launch(headless=False, slow_mo=30)
        context = await browser.new_context(viewport={"width": 1440, "height": 900})
        page = await context.new_page()

        try:
            await page.goto(url, wait_until="domcontentloaded", timeout=30_000)
            await asyncio.sleep(2)

            html = await page.content()
            portal_info = detect_portal(url, html)

            print(f"\n  Portal     : {portal_info.portal_type.value}")
            print(f"  Detected by: {portal_info.detected_by}")
            print(f"  Confidence : {portal_info.confidence:.0%}")

            # Click Apply button if present to reveal the actual form
            apply_btns = [
                "button:has-text('Apply Now')", "button:has-text('Apply')",
                "a:has-text('Apply Now')", "a:has-text('Apply')",
            ]
            for sel in apply_btns:
                try:
                    el = await page.query_selector(sel)
                    if el and await el.is_visible():
                        await el.click()
                        await asyncio.sleep(2)
                        break
                except Exception:
                    continue

            scanner = PageScanner()
            filler = FormFiller(profile)
            fields = await scanner.scan(page)

            classified = [f for f in fields if f.field_type.value != "unknown"]
            print(f"\n  Form fields detected: {len(fields)} total, {len(classified)} classified\n")

            if classified:
                print(f"  {'FIELD':30s} {'LABEL (on form)':30s} {'WILL FILL WITH':28s} CONF")
                print(f"  {'─'*100}")
                for f in classified:
                    value = filler.get_value(f.field_type)
                    display_val = value[:26] + ".." if len(value) > 28 else value
                    print(
                        f"  {f.field_type.value:30s} "
                        f"{f.label_text[:28]:30s} "
                        f"{display_val:28s} "
                        f"{f.confidence:.0%}"
                    )
            else:
                print("  No classifiable fields found on this page.")

        finally:
            input("\n  Press Enter to close browser...")
            await browser.close()

    print(f"\n{'='*65}\n")


# ── Arg parser ────────────────────────────────────────────────────────────

def parse_args():
    parser = argparse.ArgumentParser(
        description="Company Portal Auto-Apply",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=__doc__,
    )
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--url", "-u", help="Single company career URL to apply to")
    group.add_argument("--file", "-f", help="Text file with one URL per line")
    group.add_argument("--setup", action="store_true", help="Run the interactive profile setup wizard")

    parser.add_argument("--headless", action="store_true", help="Run browser headlessly (no UI)")
    parser.add_argument("--dry-run", action="store_true", help="Scan fields only — do NOT submit")
    parser.add_argument("--workers", "-w", type=int, default=1, help="Number of parallel browser bots (default: 1, recommended max: 5)")
    parser.add_argument("--delay", type=float, default=5.0, help="Seconds between batch applications (default: 5)")
    parser.add_argument("--slow-mo", type=int, default=50, help="Playwright slow_mo ms (default: 50)")
    parser.add_argument("--timeout", type=int, default=120, help="Max seconds per application (default: 120)")
    parser.add_argument("--results-dir", default="company_apply/results", help="Directory to save results")
    return parser.parse_args()


# ── Main ──────────────────────────────────────────────────────────────────

async def main():
    args = parse_args()

    # ── Setup wizard ──────────────────────────────────────────────────────
    if args.setup:
        from company_apply.setup_wizard import main as wizard_main
        wizard_main()
        return

    # ── Load profile (wizard profile or auto-launch wizard if missing) ────
    from company_apply.profile_config import load_wizard_profile
    profile = load_wizard_profile()

    # ── Require URL or file ────────────────────────────────────────────────
    if not args.url and not args.file:
        print("\n  Usage:")
        print("    python -m company_apply.run --url <URL>")
        print("    python -m company_apply.run --file urls.txt")
        print("    python -m company_apply.run --setup\n")
        sys.exit(1)

    # ── Gather URLs ───────────────────────────────────────────────────────
    if args.url:
        urls = [args.url.strip()]
    else:
        file_path = Path(args.file)
        if not file_path.exists():
            logger.error(f"URL file not found: {file_path}")
            sys.exit(1)
        urls = [
            line.strip()
            for line in file_path.read_text().splitlines()
            if line.strip() and not line.startswith("#")
        ]
        logger.info(f"Loaded {len(urls)} URLs from {file_path}")

    if not urls:
        logger.error("No URLs provided")
        sys.exit(1)

    # ── Dry-run mode ──────────────────────────────────────────────────────
    if args.dry_run:
        for url in urls:
            await dry_run(url, profile)
        return

    # ── Normal apply mode ─────────────────────────────────────────────────
    from company_apply.apply_engine import ApplyEngine
    engine = ApplyEngine(
        profile=profile,
        headless=args.headless,
        slow_mo_ms=args.slow_mo,
        timeout_seconds=args.timeout,
        max_workers=args.workers,
        results_dir=args.results_dir,
    )

    if len(urls) == 1:
        result = await engine.apply(urls[0])
        sys.exit(0 if result.success else 1)
    else:
        results = await engine.apply_batch(urls, delay_between_seconds=args.delay)
        failed = sum(1 for r in results if not r.success)
        sys.exit(1 if failed else 0)


if __name__ == "__main__":
    asyncio.run(main())
