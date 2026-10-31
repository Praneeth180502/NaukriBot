"""
Generate a detailed PDF documentation from the README + all code details.
Uses Playwright to render an HTML file and print it to PDF.

Usage:
    python company_apply/generate_docs_pdf.py
"""
import asyncio
import sys
from pathlib import Path


HTML_CONTENT = """
<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<title>Company Portal Auto-Apply — Technical Documentation</title>
<style>
  @import url('https://fonts.googleapis.com/css2?family=Inter:wght@300;400;500;600;700&family=JetBrains+Mono:wght@400;500&display=swap');

  :root {
    --bg: #ffffff;
    --text: #1a1a2e;
    --accent: #4361ee;
    --accent-light: #e8edff;
    --border: #e0e0e0;
    --code-bg: #f5f6fa;
    --green: #10b981;
    --red: #ef4444;
    --yellow: #f59e0b;
    --gray: #6b7280;
  }

  * { margin: 0; padding: 0; box-sizing: border-box; }

  body {
    font-family: 'Inter', -apple-system, sans-serif;
    font-size: 11pt;
    line-height: 1.6;
    color: var(--text);
    background: var(--bg);
    padding: 40px 50px;
  }

  h1 {
    font-size: 26pt;
    font-weight: 700;
    color: var(--accent);
    margin-bottom: 6px;
    border-bottom: 3px solid var(--accent);
    padding-bottom: 10px;
  }

  h1 .emoji { font-size: 22pt; }

  .subtitle {
    font-size: 11pt;
    color: var(--gray);
    margin-bottom: 30px;
    font-weight: 400;
  }

  h2 {
    font-size: 16pt;
    font-weight: 600;
    color: var(--accent);
    margin-top: 32px;
    margin-bottom: 12px;
    padding-bottom: 4px;
    border-bottom: 1px solid var(--border);
  }

  h3 {
    font-size: 13pt;
    font-weight: 600;
    color: #333;
    margin-top: 20px;
    margin-bottom: 8px;
  }

  p { margin-bottom: 10px; }

  code {
    font-family: 'JetBrains Mono', monospace;
    font-size: 9.5pt;
    background: var(--code-bg);
    padding: 2px 5px;
    border-radius: 3px;
  }

  pre {
    font-family: 'JetBrains Mono', monospace;
    font-size: 9pt;
    background: #1e1e2e;
    color: #cdd6f4;
    padding: 16px 20px;
    border-radius: 8px;
    margin: 12px 0 16px;
    overflow-x: auto;
    line-height: 1.5;
  }

  pre .comment { color: #6c7086; }
  pre .keyword { color: #cba6f7; }
  pre .string { color: #a6e3a1; }
  pre .function { color: #89b4fa; }

  table {
    width: 100%;
    border-collapse: collapse;
    margin: 12px 0 20px;
    font-size: 10pt;
  }

  th {
    background: var(--accent);
    color: white;
    font-weight: 600;
    padding: 8px 12px;
    text-align: left;
  }

  td {
    padding: 7px 12px;
    border-bottom: 1px solid var(--border);
  }

  tr:nth-child(even) td {
    background: #f9fafb;
  }

  .badge {
    display: inline-block;
    padding: 2px 8px;
    border-radius: 4px;
    font-size: 8.5pt;
    font-weight: 600;
  }

  .badge-green { background: #d1fae5; color: #065f46; }
  .badge-red { background: #fde8e8; color: #9b1c1c; }
  .badge-yellow { background: #fef3cd; color: #92400e; }
  .badge-blue { background: var(--accent-light); color: var(--accent); }

  .note-box {
    background: #eff6ff;
    border-left: 4px solid var(--accent);
    padding: 12px 16px;
    margin: 14px 0;
    border-radius: 0 6px 6px 0;
    font-size: 10pt;
  }

  .warning-box {
    background: #fef3cd;
    border-left: 4px solid var(--yellow);
    padding: 12px 16px;
    margin: 14px 0;
    border-radius: 0 6px 6px 0;
    font-size: 10pt;
  }

  .danger-box {
    background: #fde8e8;
    border-left: 4px solid var(--red);
    padding: 12px 16px;
    margin: 14px 0;
    border-radius: 0 6px 6px 0;
    font-size: 10pt;
  }

  .architecture-box {
    background: #1e1e2e;
    color: #cdd6f4;
    padding: 20px 24px;
    border-radius: 10px;
    font-family: 'JetBrains Mono', monospace;
    font-size: 8.5pt;
    line-height: 1.4;
    margin: 14px 0;
    white-space: pre;
  }

  .two-col {
    display: grid;
    grid-template-columns: 1fr 1fr;
    gap: 16px;
    margin: 12px 0;
  }

  .card {
    background: #f9fafb;
    border: 1px solid var(--border);
    border-radius: 8px;
    padding: 14px 16px;
  }

  .card h4 {
    font-size: 11pt;
    color: var(--accent);
    margin-bottom: 6px;
  }

  .card ul {
    font-size: 9.5pt;
    padding-left: 18px;
  }

  ul { padding-left: 22px; margin-bottom: 10px; }
  li { margin-bottom: 4px; }

  .page-break { page-break-before: always; }

  .footer {
    margin-top: 40px;
    padding-top: 16px;
    border-top: 1px solid var(--border);
    color: var(--gray);
    font-size: 9pt;
    text-align: center;
  }

  .toc {
    background: #f9fafb;
    border: 1px solid var(--border);
    border-radius: 8px;
    padding: 16px 24px;
    margin: 20px 0;
  }

  .toc h3 { margin-top: 0; color: var(--accent); }
  .toc ol { padding-left: 20px; }
  .toc li { margin-bottom: 3px; font-size: 10pt; }
</style>
</head>
<body>

<!-- ═══════════ COVER ═══════════ -->
<h1><span class="emoji">🤖</span> Company Portal Auto-Apply</h1>
<p class="subtitle">
  Technical Documentation v1.0 &nbsp;|&nbsp;
  Standalone Playwright-based form filler for company career websites &nbsp;|&nbsp;
  Zero AI models &nbsp;|&nbsp; Parallel browser workers &nbsp;|&nbsp; Keyword-based field detection
</p>

<div class="note-box">
  <strong>Isolation guarantee:</strong> This service has zero imports from the NaukriBot codebase.
  It can be copied to any Python project. The only dependency is <code>playwright</code>.
</div>

<!-- ═══════════ TOC ═══════════ -->
<div class="toc">
  <h3>Table of Contents</h3>
  <ol>
    <li>System Architecture</li>
    <li>File Structure &amp; Responsibilities</li>
    <li>Setup &amp; Installation</li>
    <li>Profile Configuration &amp; Documents</li>
    <li>Portal Detection Engine</li>
    <li>Field Detection (40+ Rules)</li>
    <li>Form Filling Strategy</li>
    <li>Portal Handlers (per-platform)</li>
    <li>Apply Engine &amp; Parallel Workers</li>
    <li>CLI Reference (all options)</li>
    <li>Results &amp; Logging</li>
    <li>Document Upload Mapping</li>
    <li>Supported Portals</li>
    <li>Security &amp; Privacy</li>
    <li>Anti-Bot Detection &mdash; Naukri vs Company Websites</li>
  </ol>
</div>


<!-- ═══════════ 1. ARCHITECTURE ═══════════ -->
<h2>1. System Architecture</h2>

<div class="architecture-box">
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
                      │  • Batch apply (N parallel browsers) │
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
         │ Per-platform logic  │          │
         └──────┬─────────────┘          │
                │                        │
      ┌─────────▼──────────┐   ┌─────────▼────────────┐
      │  page_scanner.py   │   │   form_filler.py     │
      │  DOM inspection    │──▶│   Fills all elements  │
      └─────────┬──────────┘   └──────────────────────┘
                │
      ┌─────────▼──────────┐
      │  field_detector.py │
      │  40+ keyword rules │
      └────────────────────┘</div>

<h3>Data Flow (single apply)</h3>
<div class="architecture-box">
Job URL
  │
  ▼
PortalDetector      ← regex URL matching + HTML keyword scan
  │ portal type
  ▼
PortalHandler       ← per-platform Playwright navigation
  │ page/frame
  ▼
PageScanner         ← finds all &lt;input&gt;, &lt;select&gt;, &lt;textarea&gt; elements
  │ label + attrs
  ▼
FieldDetector       ← keyword rules → FieldType (e.g. FIRST_NAME, RESUME_UPLOAD)
  │ field types
  ▼
FormFiller          ← maps FieldType → profile value → fills element
  │ filled form
  ▼
Submit click → ApplyResult (success/fail + log)</div>

<!-- ═══════════ 2. FILES ═══════════ -->
<div class="page-break"></div>
<h2>2. File Structure &amp; Responsibilities</h2>

<table>
  <tr><th>File</th><th>Lines</th><th>Purpose</th></tr>
  <tr><td><code>__init__.py</code></td><td>7</td><td>Package marker</td></tr>
  <tr><td><code>profile_config.py</code></td><td>~200</td><td>ApplicantProfile + Documents dataclasses, load_profile(), load_wizard_profile()</td></tr>
  <tr><td><code>profile.json</code></td><td>~70</td><td>Your personal details saved by wizard (<strong>gitignored</strong>)</td></tr>
  <tr><td><code>setup_wizard.py</code></td><td>~350</td><td>Interactive CLI questionnaire — 7 sections, coloured prompts, review screen</td></tr>
  <tr><td><code>portal_detector.py</code></td><td>~140</td><td>Detects portal type from URL patterns + HTML content keywords</td></tr>
  <tr><td><code>field_detector.py</code></td><td>~310</td><td>40+ keyword rules mapping label text → FieldType enum</td></tr>
  <tr><td><code>page_scanner.py</code></td><td>~250</td><td>Playwright DOM inspector — finds all form elements via JS evaluation</td></tr>
  <tr><td><code>form_filler.py</code></td><td>~430</td><td>Fills text/select/radio/checkbox/file-upload with profile data</td></tr>
  <tr><td><code>portal_handlers.py</code></td><td>~475</td><td>Per-portal apply logic — Greenhouse, Lever, SmartRecruiters, BambooHR, Generic, Workday (skip)</td></tr>
  <tr><td><code>apply_engine.py</code></td><td>~400</td><td>Main orchestrator — browser launch, portal routing, parallel batch, results</td></tr>
  <tr><td><code>run.py</code></td><td>~200</td><td>CLI entry point with argparse — all user-facing commands</td></tr>
  <tr><td><code>requirements.txt</code></td><td>2</td><td>Only dependency: <code>playwright>=1.44.0</code></td></tr>
  <tr><td><code>urls.txt</code></td><td>~15</td><td>Sample batch URL list (commented examples)</td></tr>
</table>


<!-- ═══════════ 3. SETUP ═══════════ -->
<h2>3. Setup &amp; Installation</h2>

<pre>
<span class="comment"># Step 1: Install Playwright (the only dependency)</span>
pip install -r company_apply/requirements.txt

<span class="comment"># Step 2: Install Chromium browser</span>
playwright install chromium

<span class="comment"># Step 3: Run the setup wizard (interactive — asks all your details)</span>
python -m company_apply.setup_wizard

<span class="comment"># Step 4: Verify your profile</span>
python -m company_apply.run --setup   <span class="comment"># re-run wizard anytime</span>
</pre>


<!-- ═══════════ 4. PROFILE ═══════════ -->
<h2>4. Profile Configuration &amp; Documents</h2>

<h3>4.1 Profile Fields (ApplicantProfile dataclass)</h3>

<table>
  <tr><th>Category</th><th>Fields</th></tr>
  <tr><td><strong>Identity</strong></td><td>first_name, last_name, full_name, email, phone, phone_country_code, phone_number</td></tr>
  <tr><td><strong>Location</strong></td><td>current_city, current_state, country, zip_code, address, willing_to_relocate</td></tr>
  <tr><td><strong>Professional</strong></td><td>total_experience_years, current_company, current_title, notice_period_days, current_ctc_lpa, expected_ctc_lpa</td></tr>
  <tr><td><strong>Online Profiles</strong></td><td>linkedin_url, github_url, portfolio_url</td></tr>
  <tr><td><strong>Education</strong></td><td>highest_degree, degree_field, university, graduation_year</td></tr>
  <tr><td><strong>Resume</strong></td><td>resume_path, cover_letter_path, cover_letter (body text)</td></tr>
  <tr><td><strong>Skills</strong></td><td>primary_skills (list of strings)</td></tr>
  <tr><td><strong>Work Auth</strong></td><td>authorized_to_work, require_visa_sponsorship</td></tr>
  <tr><td><strong>Diversity</strong></td><td>gender, veteran_status, disability_status, ethnicity</td></tr>
  <tr><td><strong>Preferences</strong></td><td>willing_to_travel, willing_to_work_onsite, available_start_date, preferred_work_type, hear_about_source</td></tr>
</table>

<h3>4.2 Documents (Documents dataclass)</h3>

<table>
  <tr><th>Field</th><th>Description</th><th>Upload Trigger Keywords</th></tr>
  <tr><td><code>resume</code></td><td>Primary resume / CV (PDF)</td><td>"resume", "cv", "curriculum"</td></tr>
  <tr><td><code>cover_letter</code></td><td>Cover letter file</td><td>"cover letter"</td></tr>
  <tr><td><code>marksheet_10th</code></td><td>10th grade marksheet</td><td>"10th", "sslc", "matriculation", "class x"</td></tr>
  <tr><td><code>marksheet_12th</code></td><td>12th / intermediate marksheet</td><td>"12th", "intermediate", "hsc", "class xii"</td></tr>
  <tr><td><code>degree_certificate</code></td><td>Degree certificate</td><td>"degree", "graduation", "convocation"</td></tr>
  <tr><td><code>consolidated_marksheet</code></td><td>Consolidated marksheet</td><td>"consolidated", "transcript", "all semester"</td></tr>
  <tr><td><code>semester_marksheets</code></td><td>Individual semester marks</td><td>"semester", "marksheet", "mark sheet"</td></tr>
  <tr><td><code>aadhar</code></td><td>Aadhar card</td><td>"aadhar", "aadhaar", "uid"</td></tr>
  <tr><td><code>pan_card</code></td><td>PAN card</td><td>"pan", "pan card"</td></tr>
  <tr><td><code>passport</code></td><td>Passport</td><td>"passport"</td></tr>
  <tr><td><code>offer_letter</code></td><td>Previous offer letter</td><td>"offer letter", "appointment"</td></tr>
  <tr><td><code>experience_certificate</code></td><td>Experience certificate</td><td>"experience certificate", "exp cert"</td></tr>
  <tr><td><code>relieving_letter</code></td><td>Relieving letter</td><td>"relieving", "relieve"</td></tr>
  <tr><td><code>salary_slips</code></td><td>Salary slips</td><td>"salary slip", "payslip", "payroll"</td></tr>
  <tr><td><code>portfolio</code></td><td>Work samples</td><td>"portfolio", "work sample"</td></tr>
</table>

<div class="note-box">
  Documents set to <code>null</code> in profile.json are silently skipped during form filling.
  Unknown upload fields fall back to the resume as a best-guess.
</div>


<!-- ═══════════ 5. PORTAL DETECTION ═══════════ -->
<div class="page-break"></div>
<h2>5. Portal Detection Engine</h2>

<p>The <code>portal_detector.py</code> uses a two-phase detection strategy:</p>

<h3>Phase 1: URL Pattern Matching (instant)</h3>
<table>
  <tr><th>URL Contains</th><th>Portal Type</th><th>Confidence</th></tr>
  <tr><td><code>greenhouse.io</code>, <code>boards.greenhouse</code></td><td>GREENHOUSE</td><td>0.95</td></tr>
  <tr><td><code>lever.co</code>, <code>jobs.lever</code></td><td>LEVER</td><td>0.95</td></tr>
  <tr><td><code>myworkdayjobs.com</code>, <code>.wd5.</code></td><td>WORKDAY</td><td>0.95</td></tr>
  <tr><td><code>smartrecruiters.com</code></td><td>SMARTRECRUITERS</td><td>0.90</td></tr>
  <tr><td><code>bamboohr.com</code></td><td>BAMBOOHR</td><td>0.90</td></tr>
  <tr><td><code>icims.com</code></td><td>ICIMS</td><td>0.85</td></tr>
  <tr><td><code>taleo.net</code></td><td>TALEO</td><td>0.85</td></tr>
  <tr><td><code>successfactors</code></td><td>SUCCESSFACTORS</td><td>0.85</td></tr>
</table>

<h3>Phase 2: HTML Content Scan (if confidence &lt; 0.7)</h3>
<p>If URL matching gives low confidence, the page HTML is loaded and scanned for platform-specific keywords like <code>data-automation-id</code> (Workday), <code>greenhouse-job-board</code>, <code>lever-jobs-container</code>, etc.</p>


<!-- ═══════════ 6. FIELD DETECTION ═══════════ -->
<h2>6. Field Detection (40+ Rules)</h2>

<p><code>field_detector.py</code> classifies form fields by matching label text, placeholder text, <code>name</code> attributes, and <code>aria-label</code> against keyword rules. No ML — pure regex + string matching.</p>

<h3>Complete FieldType Enum</h3>

<div class="two-col">
  <div class="card">
    <h4>Identity Fields</h4>
    <ul>
      <li>FIRST_NAME, LAST_NAME, FULL_NAME</li>
      <li>EMAIL, PHONE, PHONE_COUNTRY_CODE</li>
    </ul>
  </div>
  <div class="card">
    <h4>Location Fields</h4>
    <ul>
      <li>CITY, STATE, COUNTRY, ZIP_CODE</li>
      <li>ADDRESS, WILLING_TO_RELOCATE</li>
    </ul>
  </div>
  <div class="card">
    <h4>Professional Fields</h4>
    <ul>
      <li>CURRENT_COMPANY, CURRENT_TITLE</li>
      <li>EXPERIENCE_YEARS, NOTICE_PERIOD</li>
      <li>CURRENT_CTC, EXPECTED_CTC</li>
      <li>LINKEDIN, GITHUB, PORTFOLIO</li>
    </ul>
  </div>
  <div class="card">
    <h4>Education Fields</h4>
    <ul>
      <li>DEGREE, FIELD_OF_STUDY</li>
      <li>UNIVERSITY, GRADUATION_YEAR</li>
    </ul>
  </div>
  <div class="card">
    <h4>Upload Fields</h4>
    <ul>
      <li>RESUME_UPLOAD, COVER_LETTER_UPLOAD</li>
    </ul>
  </div>
  <div class="card">
    <h4>Authorization &amp; Other</h4>
    <ul>
      <li>AUTHORIZED_TO_WORK, VISA_SPONSORSHIP</li>
      <li>GENDER, VETERAN_STATUS, DISABILITY</li>
      <li>HEAR_ABOUT, SALARY_EXPECTATION</li>
      <li>START_DATE, WORK_TYPE, WILLING_TO_TRAVEL</li>
    </ul>
  </div>
</div>


<!-- ═══════════ 7. FORM FILLING ═══════════ -->
<div class="page-break"></div>
<h2>7. Form Filling Strategy</h2>

<p><code>form_filler.py</code> handles five element types with fallback strategies:</p>

<table>
  <tr><th>Element Type</th><th>Primary Strategy</th><th>Fallback</th></tr>
  <tr><td><strong>Text input / textarea</strong></td><td>Click → clear → <code>type(value, delay=20)</code></td><td><code>fill(value)</code> for non-SPA forms</td></tr>
  <tr><td><strong>Select dropdown</strong></td><td><code>select_option(value=best_match)</code></td><td><code>select_option(label=value)</code></td></tr>
  <tr><td><strong>Radio button</strong></td><td>Find group by <code>name</code> → match label → <code>click()</code></td><td>Click parent label element</td></tr>
  <tr><td><strong>Checkbox</strong></td><td>Match value text → <code>check()</code></td><td>Click if boolean field is True</td></tr>
  <tr><td><strong>File upload</strong></td><td><code>set_input_files(path)</code></td><td>File chooser API for styled buttons</td></tr>
</table>

<div class="note-box">
  <strong>SPA Compatibility:</strong> The <code>delay=20</code> parameter on <code>type()</code> simulates human typing speed,
  which triggers React/Angular change detection. Direct <code>fill()</code> is used as fallback for simpler forms.
</div>


<!-- ═══════════ 8. PORTAL HANDLERS ═══════════ -->
<h2>8. Portal Handlers</h2>

<table>
  <tr><th>Handler</th><th>Platform</th><th>Strategy</th><th>Status</th></tr>
  <tr>
    <td><code>GreenhouseHandler</code></td>
    <td>Greenhouse</td>
    <td>Click Apply → fill single-page form → submit</td>
    <td><span class="badge badge-green">✅ Active</span></td>
  </tr>
  <tr>
    <td><code>LeverHandler</code></td>
    <td>Lever</td>
    <td>Click Apply → fill form + resume upload → submit</td>
    <td><span class="badge badge-green">✅ Active</span></td>
  </tr>
  <tr>
    <td><code>SmartRecruitersHandler</code></td>
    <td>SmartRecruiters</td>
    <td>3-step flow: Profile → Questions → Review → submit</td>
    <td><span class="badge badge-green">✅ Active</span></td>
  </tr>
  <tr>
    <td><code>BambooHRHandler</code></td>
    <td>BambooHR</td>
    <td>Click Apply → fill form → submit</td>
    <td><span class="badge badge-green">✅ Active</span></td>
  </tr>
  <tr>
    <td><code>GenericPortalHandler</code></td>
    <td>Any unknown</td>
    <td>Click Apply → scan all fields → fill → submit</td>
    <td><span class="badge badge-green">✅ Active</span></td>
  </tr>
  <tr>
    <td><code>WorkdaySkipHandler</code></td>
    <td>Workday</td>
    <td>Immediately returns False with log message</td>
    <td><span class="badge badge-red">⏭ Skipped</span></td>
  </tr>
</table>

<div class="warning-box">
  <strong>Why Workday is skipped:</strong> Workday is an extremely complex multi-step SPA with
  dynamic form rendering, CAPTCHA triggers, and resume autofill that frequently breaks.
  Workday URLs are logged so you can apply manually.
</div>


<!-- ═══════════ 9. PARALLEL WORKERS ═══════════ -->
<div class="page-break"></div>
<h2>9. Apply Engine &amp; Parallel Workers</h2>

<h3>9.1 Sequential Mode (default, --workers 1)</h3>
<p>Each URL is processed one at a time. A new browser launches, applies, closes, then moves to the next.</p>

<h3>9.2 Parallel Mode (--workers N)</h3>

<div class="architecture-box">
python -m company_apply.run --file urls.txt --workers 3

URLs: [url1, url2, url3, url4, url5, url6]
                    │
         ┌──── Semaphore(3) ────┐
         │         │            │
     Browser 1  Browser 2  Browser 3    ← 3 isolated Chromium instances
     url1 ✅    url2 ✅    url3 ✅
     url4 🚀    url5 🚀    url6 🚀      ← slots freed → next 3 start
         │         │            │
         └─────────┼────────────┘
                   ▼
          apply_log.jsonl
      (thread-safe via asyncio.Lock)</div>

<h3>Key Design Decisions</h3>
<table>
  <tr><th>Decision</th><th>Reason</th></tr>
  <tr><td>Separate browser per worker</td><td>Full isolation — no shared cookies, sessions, or state</td></tr>
  <tr><td>Skipped portals don't take a slot</td><td>Workday URLs skip instantly without wasting a worker</td></tr>
  <tr><td>asyncio.Semaphore controls concurrency</td><td>Never runs more than N browsers simultaneously</td></tr>
  <tr><td>asyncio.Lock on results + file writes</td><td>Thread-safe logging even with parallel workers</td></tr>
  <tr><td>Small stagger between worker restarts</td><td>Avoids all workers hitting new sites at the exact same instant</td></tr>
</table>

<h3>Resource Usage</h3>
<table>
  <tr><th>Workers</th><th>RAM (approx)</th><th>CPU</th><th>Recommendation</th></tr>
  <tr><td>1</td><td>~200 MB</td><td>Low</td><td>Safe for any machine</td></tr>
  <tr><td>3</td><td>~600 MB</td><td>Medium</td><td><strong>Recommended sweet spot</strong></td></tr>
  <tr><td>5</td><td>~1 GB</td><td>High</td><td>Fast machine + headless only</td></tr>
  <tr><td>10+</td><td>~2 GB+</td><td>Very High</td><td>Not recommended</td></tr>
</table>


<!-- ═══════════ 10. CLI ═══════════ -->
<h2>10. CLI Reference</h2>

<pre>
python -m company_apply.run [OPTIONS]

<span class="keyword">Actions (pick one):</span>
  --url, -u URL         Apply to a single company career URL
  --file, -f FILE       Batch apply from a text file (one URL per line)
  --setup               Re-run the interactive profile setup wizard

<span class="keyword">Options:</span>
  --dry-run             Scan + classify fields only — do NOT submit
  --workers, -w N       Number of parallel browser bots (default: 1, max: 5)
  --headless            Run browsers without visible windows
  --delay SECONDS       Delay between applications (default: 5.0)
  --slow-mo MS          Playwright typing delay in ms (default: 50)
  --timeout SECONDS     Max seconds per application (default: 120)
  --results-dir DIR     Directory to save results (default: company_apply/results)
</pre>

<h3>Usage Examples</h3>
<pre>
<span class="comment"># First time setup</span>
python -m company_apply.setup_wizard

<span class="comment"># Apply to one job</span>
python -m company_apply.run --url <span class="string">"https://jobs.greenhouse.io/co/jobs/123"</span>

<span class="comment"># Dry-run — preview what fields will be filled</span>
python -m company_apply.run --url <span class="string">"https://jobs.lever.co/co/abc"</span> --dry-run

<span class="comment"># Batch apply with 3 parallel bots</span>
python -m company_apply.run --file urls.txt --workers 3

<span class="comment"># Max speed: 5 headless bots</span>
python -m company_apply.run --file urls.txt --workers 5 --headless
</pre>


<!-- ═══════════ 11. RESULTS ═══════════ -->
<div class="page-break"></div>
<h2>11. Results &amp; Logging</h2>

<p>Every run appends to <code>company_apply/results/apply_log.jsonl</code>:</p>

<pre>
{"url": "https://...", "success": true, "skipped": false,
 "portal_type": "greenhouse", "portal_detected_by": "url_pattern",
 "confidence": 0.95, "duration_seconds": 18.4, "error": "",
 "timestamp": "2026-10-17T10:00:00"}
</pre>

<h3>ApplyResult Fields</h3>
<table>
  <tr><th>Field</th><th>Type</th><th>Description</th></tr>
  <tr><td><code>url</code></td><td>str</td><td>The company career URL</td></tr>
  <tr><td><code>success</code></td><td>bool</td><td>Whether the application was submitted</td></tr>
  <tr><td><code>skipped</code></td><td>bool</td><td>True if portal was in the skip list (Workday)</td></tr>
  <tr><td><code>portal_type</code></td><td>str</td><td>greenhouse, lever, workday, generic, etc.</td></tr>
  <tr><td><code>portal_detected_by</code></td><td>str</td><td>url_pattern, html_content, or error</td></tr>
  <tr><td><code>confidence</code></td><td>float</td><td>0.0–1.0 confidence of portal detection</td></tr>
  <tr><td><code>duration_seconds</code></td><td>float</td><td>Time taken for this application</td></tr>
  <tr><td><code>error</code></td><td>str</td><td>Error message if failed</td></tr>
  <tr><td><code>timestamp</code></td><td>str</td><td>UTC ISO timestamp</td></tr>
</table>

<h3>Batch Summary Output</h3>
<pre>
══════════════════════════════════════════════════════════════════
  BATCH APPLY SUMMARY — 6 jobs
══════════════════════════════════════════════════════════════════
  ✅ Success : 4
  ❌ Failed  : 1
  ⏭  Skipped : 1
──────────────────────────────────────────────────────────────────
  ✅  [greenhouse     ]  https://boards.greenhouse.io/...
  ✅  [lever          ]  https://jobs.lever.co/...
  ⏭   [workday        ]  https://company.wd5.myworkdayjobs.com/...
  ✅  [generic        ]  https://careers.somecompany.com/...
  ✅  [smartrecruiters]  https://jobs.smartrecruiters.com/...
  ❌  [bamboohr       ]  https://company.bamboohr.com/...
══════════════════════════════════════════════════════════════════</pre>


<!-- ═══════════ 14. SECURITY ═══════════ -->
<h2>12. Security &amp; Privacy</h2>

<p>All personal data is gitignored and never committed to version control:</p>

<table>
  <tr><th>Pattern</th><th>What it protects</th></tr>
  <tr><td><code>company_apply/profile.json</code></td><td>Name, email, phone, CTC, all personal details</td></tr>
  <tr><td><code>company_apply/results/</code></td><td>Apply logs (which jobs you applied to + outcomes)</td></tr>
  <tr><td><code>company_apply/*.pdf</code></td><td>Resume, marksheets, certificates</td></tr>
  <tr><td><code>company_apply/*.docx</code></td><td>Any Word documents</td></tr>
  <tr><td><code>company_apply/*.txt</code></td><td>Cover letter</td></tr>
  <tr><td><code>company_apply/*.jpg/png</code></td><td>ID card images</td></tr>
  <tr><td><code>*.pdf</code> (global)</td><td>Any PDF anywhere in the repo</td></tr>
</table>


<!-- ═══════════ 15. ANTI-BOT ═══════════ -->
<h2>13. Anti-Bot Detection — Naukri vs Company Websites</h2>

<div class="danger-box">
  <strong>Critical Rule:</strong> NaukriBot (scraper) must always run as a single instance.
  Multiple Naukri sessions from the same account = account ban risk.
</div>

<table>
  <tr><th>Bot Type</th><th>Target</th><th>Naukri Risk</th><th>Safe to Parallelize?</th></tr>
  <tr>
    <td><code>company_apply</code></td>
    <td>Company websites (Greenhouse, Lever, etc.)</td>
    <td><span class="badge badge-green">Zero</span></td>
    <td><span class="badge badge-green">✅ Yes — up to 5 workers</span></td>
  </tr>
  <tr>
    <td><code>NaukriBot</code></td>
    <td>naukri.com</td>
    <td><span class="badge badge-red">High</span></td>
    <td><span class="badge badge-red">❌ Keep single-threaded</span></td>
  </tr>
</table>

<h3>Anti-Detection Measures (already built-in)</h3>
<ul>
  <li><code>navigator.webdriver</code> flag removed via <code>add_init_script()</code></li>
  <li>Realistic user-agent string (Chrome 122 on Windows)</li>
  <li>Human-like viewport (1440×900) and locale (en-US)</li>
  <li><code>slow_mo=50ms</code> delay between Playwright actions</li>
  <li>Character-by-character typing (<code>delay=20ms</code>) for SPA compatibility</li>
  <li><code>window.chrome.runtime</code> set to avoid headless detection</li>
</ul>


<!-- ═══════════ FOOTER ═══════════ -->
<div class="footer">
  Company Portal Auto-Apply — Technical Documentation v1.0<br>
  Part of the NaukriBot project — standalone service with zero external dependencies
</div>

</body>
</html>
"""


async def generate_pdf():
    from playwright.async_api import async_playwright

    output_dir = Path(__file__).parent
    html_path = output_dir / "docs_temp.html"
    pdf_path = output_dir / "Company_Portal_AutoApply_Documentation.pdf"

    # Write HTML
    html_path.write_text(HTML_CONTENT, encoding="utf-8")
    print(f"  HTML written to: {html_path}")

    # Render to PDF via Playwright
    async with async_playwright() as pw:
        browser = await pw.chromium.launch(headless=True)
        page = await browser.new_page()
        await page.goto(f"file:///{html_path.resolve().as_posix()}", wait_until="networkidle")
        await page.pdf(
            path=str(pdf_path),
            format="A4",
            margin={"top": "20mm", "bottom": "20mm", "left": "15mm", "right": "15mm"},
            print_background=True,
        )
        await browser.close()

    # Cleanup temp HTML
    html_path.unlink(missing_ok=True)

    print(f"\n  ✅ PDF generated: {pdf_path}")
    print(f"     Size: {pdf_path.stat().st_size / 1024:.0f} KB\n")


if __name__ == "__main__":
    asyncio.run(generate_pdf())
