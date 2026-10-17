# Company Portal Auto-Apply 🤖

A **fully standalone** service that navigates to company career websites and automatically fills + submits job applications. **Zero AI models** — pure Playwright browser automation with keyword-based field detection.

> **Important**: This service is completely separate from the NaukriBot scraper.
> It has zero imports from the main codebase and can be copied to any project as-is.

---

## Architecture

```
                         ┌─────────────────────────────────────────┐
                         │            run.py  (CLI)                │
                         │  --url / --file / --setup / --dry-run   │
                         │  --workers N  (parallel bots)           │
                         └──────────────┬──────────────────────────┘
                                        │
                      ┌─────────────────▼──────────────────┐
                      │         apply_engine.py             │
                      │  ApplyEngine  (orchestrator)        │
                      │  • Single apply (1 browser)         │
                      │  • Batch apply (N parallel browsers)│
                      │  • asyncio.Semaphore(max_workers)   │
                      │  • Results logging to JSONL         │
                      └────┬─────────────┬─────────────────┘
                           │             │
            ┌──────────────▼──┐   ┌──────▼──────────────┐
            │ portal_detector │   │  profile_config.py   │
            │ URL regex +     │   │  + profile.json      │
            │ HTML scan       │   │  + Documents paths   │
            └──────┬──────────┘   └──────┬──────────────┘
                   │                     │
         ┌─────────▼──────────┐          │
         │ portal_handlers.py │          │
         │ Per-platform logic:│          │
         │  • Greenhouse      │          │
         │  • Lever           │          │
         │  • SmartRecruiters │          │
         │  • BambooHR        │          │
         │  • Generic         │          │
         │  • Workday ⏭ SKIP  │          │
         └──────┬─────────────┘          │
                │                        │
      ┌─────────▼──────────┐   ┌─────────▼────────────┐
      │  page_scanner.py   │   │   form_filler.py     │
      │  DOM inspection    │   │   Fills text/select/  │
      │  Find all <input>, │──▶│   radio/checkbox/     │
      │  <select>, <textarea>  │   file upload         │
      └─────────┬──────────┘   └──────────────────────┘
                │
      ┌─────────▼──────────┐
      │  field_detector.py │
      │  40+ keyword rules │
      │  label → FieldType │
      └────────────────────┘
```

---

## Parallel Workers Architecture

```
python -m company_apply.run --file urls.txt --workers 3

URLs: [url1, url2, url3, url4, url5, url6]
                    │
         ┌──── Semaphore(3) ────┐
         │         │            │
     Browser 1  Browser 2  Browser 3     ← 3 isolated Chromium instances
     url1 ✅    url2 ✅    url3 ✅
     url4 🚀    url5 🚀    url6 🚀       ← slots freed → next 3 start
         │         │            │
         └─────────┼────────────┘
                   ▼
         apply_log.jsonl (thread-safe writes via asyncio.Lock)
```

**Why this is safe:**
- Each URL is a **different company website** (Greenhouse, Lever, etc.)
- Naukri **never sees this traffic** — no anti-bot risk
- Each browser has its own cookies, viewport, and user-agent
- Workday URLs are **skipped instantly** without consuming a worker slot

**vs. NaukriBot:**
- NaukriBot runs as **1 instance only** — Naukri has anti-bot detection
- `company_apply` can run **3–5 workers** safely in parallel

---

## File Structure

```
company_apply/
├── __init__.py              # Package marker
├── profile_config.py        # ApplicantProfile + Documents dataclasses
├── profile.json             # ← YOUR details (gitignored)
├── setup_wizard.py          # Interactive CLI questionnaire
├── portal_detector.py       # Identifies portal type from URL / HTML
├── field_detector.py        # 40+ keyword rules → FieldType classification
├── page_scanner.py          # DOM inspection via Playwright JS evaluation
├── form_filler.py           # Fills text/select/radio/file-upload elements
├── portal_handlers.py       # Per-portal apply logic + skip list
├── apply_engine.py          # Orchestrator (sequential + parallel batch)
├── run.py                   # CLI entry point with argparse
├── requirements.txt         # Only: playwright
├── urls.txt                 # Sample batch URL list
├── README.md                # This file
└── results/                 # Apply logs (gitignored)
    └── apply_log.jsonl
```

---

## Setup (one-time)

```bash
# 1. Install Playwright
pip install -r company_apply/requirements.txt
playwright install chromium

# 2. Run the setup wizard (asks your details interactively)
python -m company_apply.setup_wizard

# Or re-run anytime to update:
python -m company_apply.run --setup
```

The wizard collects (7 sections):

| Section | Fields |
|---|---|
| **Personal** | Name, email, phone |
| **Location** | City, state, PIN code, relocation |
| **Professional** | Experience, company, title, CTC, notice period |
| **Online Profiles** | LinkedIn, GitHub, portfolio |
| **Education** | Degree, field, university, graduation year |
| **Resume & Documents** | Resume PDF, cover letter, marksheets, certificates |
| **Work Auth & Diversity** | Visa, authorization, gender (optional) |

All saved to `profile.json` (gitignored — never committed).

---

## Document Uploads

The bot automatically matches upload fields by label keywords:

| Form asks for... | Uploads from `profile.json` → `documents.___` |
|---|---|
| "Resume", "CV" | `documents.resume` |
| "Cover Letter" | `documents.cover_letter` |
| "10th", "SSLC", "Matriculation" | `documents.marksheet_10th` |
| "12th", "Intermediate", "HSC" | `documents.marksheet_12th` |
| "Degree", "Graduation" | `documents.degree_certificate` |
| "Consolidated", "Transcript" | `documents.consolidated_marksheet` |
| "Aadhar", "UID" | `documents.aadhar` |
| "PAN Card" | `documents.pan_card` |
| "Offer Letter" | `documents.offer_letter` |
| "Experience Certificate" | `documents.experience_certificate` |
| "Salary Slip", "Payslip" | `documents.salary_slips` |
| Unknown upload field | Falls back to resume |

---

## Usage

### Apply to a single job
```bash
python -m company_apply.run --url "https://jobs.greenhouse.io/company/jobs/123456"
```

### Dry-run: see what would be filled WITHOUT submitting
```bash
python -m company_apply.run --url "https://jobs.lever.co/company/abc" --dry-run
```

### Batch apply (one URL per line)
```bash
python -m company_apply.run --file company_apply/urls.txt
```

### Parallel bots (3 browsers at once)
```bash
python -m company_apply.run --file company_apply/urls.txt --workers 3
```

### Max speed: 5 headless bots
```bash
python -m company_apply.run --file company_apply/urls.txt --workers 5 --headless
```

### All CLI options
```
--url, -u      Single URL to apply to
--file, -f     Text file with one URL per line
--setup        Re-run the profile setup wizard
--dry-run      Scan + classify fields only — do NOT submit
--workers, -w  Number of parallel browser bots (default: 1, max recommended: 5)
--headless     Hide browser windows
--delay        Seconds between applications (default: 5)
--slow-mo      Playwright input delay in ms (default: 50)
--timeout      Max seconds per application (default: 120)
--results-dir  Directory to save results (default: company_apply/results)
```

---

## Supported Portals

| Portal | Detection | Handler | Status |
|---|---|---|---|
| **Greenhouse** | URL (`greenhouse.io`) | `GreenhouseHandler` | ✅ Active |
| **Lever** | URL (`lever.co`) | `LeverHandler` | ✅ Active |
| **SmartRecruiters** | URL (`smartrecruiters.com`) | `SmartRecruitersHandler` | ✅ Active |
| **BambooHR** | URL (`bamboohr.com`) | `BambooHRHandler` | ✅ Active |
| **iCIMS** | URL (`icims.com`) | Generic fallback | ✅ Active |
| **Taleo** | URL (`taleo.net`) | Generic fallback | ✅ Active |
| **Any other** | HTML content scan | `GenericPortalHandler` | ✅ Active |
| **Workday** | URL (`myworkdayjobs.com`) | `WorkdaySkipHandler` | ⏭ **Skipped** |

> Workday is intentionally skipped — it's an extremely complex multi-step SPA
> that is unreliable to automate. The bot logs the URL so you can apply manually.

---

## Results

Every run appends to `company_apply/results/apply_log.jsonl`:

```json
{"url": "https://...", "success": true, "skipped": false, "portal_type": "greenhouse", "duration_seconds": 18.4, ...}
{"url": "https://...", "success": false, "skipped": true, "portal_type": "workday", "error": "Portal is in skip list", ...}
```

Batch summary output:
```
══════════════════════════════════════════════════════════════════════
  BATCH APPLY SUMMARY — 6 jobs
══════════════════════════════════════════════════════════════════════
  ✅ Success : 4
  ❌ Failed  : 1
  ⏭  Skipped : 1
──────────────────────────────────────────────────────────────────────
  ✅  [greenhouse     ]  https://boards.greenhouse.io/...
  ✅  [lever          ]  https://jobs.lever.co/...
  ⏭   [workday        ]  https://company.wd5.myworkdayjobs.com/...
  ✅  [generic        ]  https://careers.somecompany.com/...
  ✅  [smartrecruiters]  https://jobs.smartrecruiters.com/...
  ❌  [bamboohr       ]  https://company.bamboohr.com/...
══════════════════════════════════════════════════════════════════════
```

---

## Privacy & Security

All personal data is gitignored and never committed:

```gitignore
company_apply/profile.json      # name, email, phone, CTC
company_apply/results/           # apply logs
company_apply/*.pdf              # resume, marksheets
company_apply/*.txt              # cover letter
company_apply/*.docx             # any documents
```

---

## No Dependencies on NaukriBot

This service has **zero imports** from the rest of the NaukriBot project.
It can be copied to any other project as-is. The only dependency is `playwright`.
