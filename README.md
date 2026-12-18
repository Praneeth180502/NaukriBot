# AI Job Hunter Agent (Naukribot)

Production-grade autonomous job discovery, matching, auto-application, and tracking system for Naukri.com — powered by a multi-provider LLM chain with guardrails and Langfuse observability.

---

## 🆕 What's New

| Feature                                  | Description                                                                          |
| ---------------------------------------- | ------------------------------------------------------------------------------------ |
| ⚡ **Lightpanda fast-fetch**       | Job detail pages fetched 4–9× faster with zero Chromium overhead (Linux / Docker)   |
| 🤖 **LLM-powered chatbot answers** | Gemini / Groq now answer Naukri screening questions instead of static rules          |
| 🔄 **Multi-provider LLM fallback** | Gemini 2.0 Flash → Groq Llama 3.1 8B → Rule-based (all free)                       |
| 🛡️ **LLM Guardrails**            | Prompt injection protection, hallucination detection, sensitive data leak prevention |
| 🪢 **Langfuse observability**      | Trace every LLM call, cycle, and scoring step                                        |
| 🔐 **Centralised secrets**         | All credentials live in `user_data/` — nothing hardcoded                          |
| 📁 **`user_data/` folder**       | Single personal data folder, fully gitignored                                        |
| 🧠 **Centralized Caching**       | SQLite WAL cache (`cache_store.db`) for JDs, embeddings, LLM responses & scraping    |
| 📄 **JD-Aware Resume Tailor**    | Factual-guardrail LLM tailoring + Playwright A4 PDF export when match < threshold    |
| 🌐 **Company-Site Auto-Apply**   | Routes external apply links to `company_apply.ApplyEngine` (skips login-gated sites) |

---

## 🏗️ System Architecture

```mermaid
flowchart TB
    subgraph UserInterface["User & External Interfaces"]
        Telegram["Telegram Bot Client\n(Mobile / Desktop Alerts)"]
        Dashboard["Web Dashboard / API\n(FastAPI + Uvicorn)"]
    end

    subgraph EntryPoint["Application Entrypoint (main.py)"]
        CLI["CLI / System Runner"]
        Scheduler["APScheduler\n(Cron Discovery Cycles)"]
    end

    subgraph CoreAgent["Core Agent Layer (app/agents)"]
        Agent["JobHunterAgent\n(Cycle Orchestrator)"]
    end

    subgraph LLMLayer["LLM & Observability Layer"]
        LLMRouter["LLM Router\n(Gemini → Groq → Rule-based)"]
        Guardrails["LLM Guardrails\n(Injection / Hallucination / Leak)"]
        Langfuse["Langfuse\n(Trace / Eval / Monitor)"]
        Gemini["Google Gemini 2.0 Flash\n(Primary — 1,500 req/day free)"]
        Groq["Groq Llama 3.1 8B\n(Fallback — 14,400 req/day free)"]
        RuleBased["Rule-based Logic\n(Last resort — always available)"]
    end

    subgraph IntelligenceServices["AI & Matching Engine (app/services)"]
        ResumeParser["Resume Parser\n(PyMuPDF / SpaCy)"]
        ResumeTailor["Resume Tailor\n(Factual Guardrails + PDF)"]
        EmbeddingEngine["Embedding & Vector Search\n(SentenceTransformers / FAISS)"]
        RankingEngine["Ranking & Scoring Engine"]
        LearningEngine["Learning & Feedback Engine"]
        CacheManager[("Centralized Cache\n(cache_store.db + Metrics)")]
    end

    subgraph ScraperLayer["Scraper & Automation Layer (app/scrapers)"]
        NaukriScraper["Naukri Scraper\n(Playwright + Real Chrome)"]
        CompanyApply["Company Apply Engine\n(company_apply/)"]
        Stealth["Stealth & Fingerprint Spoofing"]
        SessionCache["Session Cache\n(naukri_session.json)"]
        ChatbotHandler["Chatbot Handler\n(LLM-powered + guardrailed)"]
        LightpandaFetcher["Lightpanda Fetcher\n(Fast read-only fetch CLI)"]

        subgraph JobSources["Job Discovery Sources"]
            KeywordSearch["Keyword Search\n(Role × Location Matrix)"]
            NotifCentre["Notification Centre\n(Naukri Recommended Jobs)"]
        end
    end

    subgraph DataLayer["Persistence Layer (app/db)"]
        Database[("SQLite Database\n(SQLAlchemy ORM)")]
        FAISSIndex[("FAISS Vector Index")]
    end

    CLI --> EntryPoint
    Scheduler -->|Every N min| Agent
    Scheduler -->|Midnight| LLMRouter

    Agent -->|LLM tasks| LLMRouter
    LLMRouter --> Guardrails
    Guardrails --> Gemini
    Guardrails -->|429 / quota| Groq
    Guardrails -->|Both exhausted| RuleBased
    LLMRouter -.->|Trace calls| Langfuse

    Agent --> KeywordSearch & NotifCentre
    KeywordSearch & NotifCentre --> NaukriScraper
    NaukriScraper --> Stealth & SessionCache
    NaukriScraper -->|job detail pages| LightpandaFetcher
    LightpandaFetcher -->|falls back to Playwright| NaukriScraper
    NaukriScraper -->|Raw jobs| Agent

    Agent --> ResumeParser & EmbeddingEngine & RankingEngine
    Agent --> Database
    EmbeddingEngine <--> FAISSIndex
    EmbeddingEngine & LLMRouter & NaukriScraper & ResumeTailor <--> CacheManager

    NaukriScraper -->|Answer screening Q's| ChatbotHandler
    NaukriScraper -->|Tailor & upload CV| ResumeTailor
    NaukriScraper -->|External apply| CompanyApply
    ChatbotHandler & ResumeTailor --> LLMRouter

    Agent --> Telegram
    Dashboard --> Database & CacheManager
    Telegram --> LearningEngine --> RankingEngine
```

---

## 🔄 LLM Fallback Chain

```mermaid
flowchart LR
    Task["LLM Task\n(chatbot answer)"]
    Task --> Guard1["🛡️ Input Guardrail\nSanitise + Injection check"]
    Guard1 -->|Safe| G["🥇 Gemini 2.0 Flash\n1,500 req/day FREE"]
    Guard1 -->|Injection detected| RB
    G -->|✅ Answer| Guard2["🛡️ Output Guardrail\nLength · Hallucination · Leak"]
    Guard2 -->|✅ Valid| Done["Type/click answer"]
    Guard2 -->|❌ Rejected| RB
    G -->|❌ 429| Gr["🥈 Groq Llama 3.1 8B\n14,400 req/day FREE"]
    Gr -->|✅ Answer| Guard2
    Gr -->|❌ 429| RB["📋 Rule-based\nOriginal keyword logic\n(always works)"]
    RB --> Done
    Done -.->|provider + tokens| Langfuse["🪢 Langfuse"]
    Scheduler["⏰ Midnight reset"] -->|Providers refresh| G
```

---

## 🛡️ LLM Guardrails

Every LLM call passes through `app/services/llm_guardrails.py`:

| Guardrail                         | What it blocks                                                                                |
| --------------------------------- | --------------------------------------------------------------------------------------------- |
| **Prompt injection**        | `"ignore previous instructions"`, `"act as"`, `"reveal system prompt"` and 20+ variants |
| **Hallucinated experience** | LLM inventing experience years outside your real range                                        |
| **Hallucinated CTC**        | LLM inventing salary numbers outside your real CTC range                                      |
| **Sensitive data leak**     | API keys, passwords, tokens appearing in answers                                              |
| **Garbage output**          | Answers > 200 chars, empty responses, markdown/HTML in form fields                            |
| **Invalid option index**    | Index out of bounds → falls back to rule-based                                               |

---

## 🔄 Detailed System Workflow

```mermaid
flowchart TD
    subgraph P1["Phase 1: Bootstrap"]
        A1["Launch main.py"] --> A2["Init SQLite DB"]
        A2 --> A3["Load user_data/.env + user_data/config.yaml"]
        A3 --> A4["Parse Resume (PyMuPDF / SpaCy)"]
        A4 --> A5["Load FAISS + Encode Resume"]
        A5 --> A6["Start Scheduler, Telegram Bot, FastAPI"]
    end

    subgraph P2["Phase 2: Job Discovery"]
        A6 --> B1["Trigger Discovery Cycle"]
        B1 --> B2["Launch Chrome (Playwright)"]
        B2 --> B3["Stealth + Session Cookie Load"]
        B3 --> B4A["Keyword Search\nRole × Location"] & B4B["Notification Centre\nBell → Panel → URLs"]
        B4A & B4B --> MERGE["Merge All Raw Jobs"]
    end

    subgraph P3["Phase 3: Filter & Persist"]
        MERGE --> C1["Deduplicate by Job ID"]
        C1 --> C2["Experience Filter\n(Search: skip exp≥2yr | Notif: no gate)"]
        C2 --> C3["Save to SQLite"]
    end

    subgraph P4["Phase 4: AI Scoring"]
        C3 --> D1["FAISS Embed Job Text"]
        D1 --> D2["Cosine Similarity vs Resume"]
        D2 --> D3["Skill + Location + Experience Score"]
        D3 --> D4["Learning Engine Boost"]
        D4 --> D5["Final Score (0–100%)"]
    end

    subgraph P5["Phase 5: Auto-Apply"]
        D5 --> E1A["Search: top 5\n(score≥threshold OR skill≥50%)"] & E1B["Notification: ALL jobs"]
        E1A & E1B --> E2["Navigate to Apply Page"]
        E2 --> E3["Click Direct Apply Button"]
        E3 --> E4["ChatbotHandler\n→ Guardrail → LLM → Answer\n→ Guardrail → Type/Click"]
        E4 --> E5["Save Application to DB"]
        E5 --> E6["Telegram Alert"]
    end

    subgraph P6["Phase 6: Learn & Reset"]
        E6 --> F1["Update Skill Gaps"]
        F1 --> F2["Save FAISS Index"]
        F2 --> F3["Telegram Feedback → Score Boost"]
        F3 --> F4["Midnight: Reset LLM Router\nGemini becomes primary again"]
    end
```

---

## 🔔 Notification Centre Discovery

Taps into Naukri's personalised **Notification Centre** (jobs Naukri's AI recommends for your profile):

1. Clicks the **notification bell icon** (15 CSS fallback selectors)
2. Scrolls panel → extracts all job URLs
3. Falls back to `naukri.com/notifications` if panel fails
4. Tags jobs as `source = "naukri_notification"` in DB

**Notification jobs apply rules:**

- **No experience gate** — Naukri already matched them
- **No per-cycle cap** — applies to all found (vs top 5 for search jobs)

---

## 🛠️ Stack

| Layer                      | Technology                                                    |
| -------------------------- | ------------------------------------------------------------- |
| **Web Automation**   | Playwright, `playwright-stealth`, Real Chrome               |
| **Fast Page Fetch**  | Lightpanda CLI (`lightpanda_fetcher.py`) — 9× faster, 16× less RAM |
| **LLM — Primary**   | Google Gemini 2.0 Flash (`google-generativeai`)             |
| **LLM — Fallback**  | Groq Llama 3.1 8B (`httpx`)                                 |
| **LLM Guardrails**   | Custom `llm_guardrails.py` (injection, hallucination, leak) |
| **Observability**    | Langfuse (tracing, evaluation, cost monitoring)               |
| **Embeddings**       | `sentence-transformers/all-MiniLM-L6-v2` + FAISS            |
| **Resume Parsing**   | PyMuPDF, spaCy                                                |
| **API & Server**     | FastAPI, Uvicorn                                              |
| **Database**         | SQLite, SQLAlchemy ORM                                        |
| **Scheduler**        | APScheduler                                                   |
| **Alerts & Bot**     | `python-telegram-bot`                                       |
| **Containerisation** | Docker, Docker Compose                                        |

---

## 🚀 Quick Start

### 1. Clone & install

```bash
git clone <repo>
cd Naukribot
pip install -r requirements.txt
```

### 2. Set up your personal data

```bash
# All your details go in user_data/ — fully gitignored
cp .env.example         user_data/.env
cp config.example.yaml  user_data/config.yaml
# Copy your resume PDF into user_data/
```

### 3. Fill in `user_data/.env`

```
TELEGRAM_BOT_TOKEN=...
TELEGRAM_CHAT_ID=...
NAUKRI_EMAIL=...
NAUKRI_PASSWORD=...
GEMINI_API_KEY=...      # aistudio.google.com — free
GROQ_API_KEY=...        # console.groq.com — free
LANGFUSE_PUBLIC_KEY=... # cloud.langfuse.com — optional
LANGFUSE_SECRET_KEY=...
```

### 4. Edit `user_data/config.yaml`

```yaml
naukri:
  resume_path: "user_data/your_resume.pdf"
  chatbot_answers:
    total_experience_years: 1.5
    current_ctc_lpa: "4"
    expected_ctc_lpa: "8"
    current_location: "Hyderabad"
```

### 5. Run

```bash
python main.py                  # full run (Windows — Lightpanda fallback active)
python main.py --once           # single cycle (test)
python main.py --bootstrap-only # parse resume only

# Docker (recommended — Lightpanda fast-fetch enabled automatically)
docker-compose build --no-cache   # builds image + downloads Lightpanda binary
docker-compose up -d              # starts in background
docker-compose logs -f            # follow logs
```

> **Docker vs Windows native:**
> Lightpanda only ships a Linux binary. Running via Docker or WSL2 enables
> the fast-fetch path (~1–2 s per job detail vs ~6 s with Playwright).
> On Windows native, the bot automatically falls back to Playwright — no
> configuration needed, nothing breaks.

---

## 🔐 Environment Variables

All secrets live in `user_data/.env` (gitignored). Never hardcode them.

| Variable                | Description                 | Where to get                                      |
| ----------------------- | --------------------------- | ------------------------------------------------- |
| `TELEGRAM_BOT_TOKEN`  | Telegram bot token          | [@BotFather](https://t.me/botfather)               |
| `TELEGRAM_CHAT_ID`    | Your Telegram user/chat ID  | [@userinfobot](https://t.me/userinfobot)           |
| `NAUKRI_EMAIL`        | Naukri.com login email      | Your account                                      |
| `NAUKRI_PASSWORD`     | Naukri.com password         | Your account                                      |
| `GEMINI_API_KEY`      | Google Gemini API key       | [aistudio.google.com](https://aistudio.google.com) |
| `GROQ_API_KEY`        | Groq API key (fallback LLM) | [console.groq.com](https://console.groq.com)       |
| `LANGFUSE_PUBLIC_KEY` | Langfuse observability      | [cloud.langfuse.com](https://cloud.langfuse.com)   |
| `LANGFUSE_SECRET_KEY` | Langfuse secret             | [cloud.langfuse.com](https://cloud.langfuse.com)   |
| `LANGFUSE_HOST`       | Langfuse host               | `https://cloud.langfuse.com`                    |

---

## 📁 Project Structure

```
Naukribot/
├── main.py                          # Entry point (CLI + async runner)
├── .env.example                     # Template — copy to user_data/.env
├── config.example.yaml              # Template — copy to user_data/config.yaml
│
├── user_data/                       # ⚠️ ALL personal files (gitignored)
│   ├── .env                         # Your credentials & API keys
│   ├── config.yaml                  # Your personal config
│   ├── your_resume.pdf              # Your resume
│   └── README.md                    # Setup instructions
│
├── app/
│   ├── agents/
│   │   └── job_hunter_agent.py      # Main cycle orchestrator
│   ├── scrapers/
│   │   ├── naukri_scraper.py        # Playwright: login, search, apply
│   │   └── lightpanda_fetcher.py    # ✨ Fast stateless fetch (Lightpanda CLI wrapper)
│   ├── services/
│   │   ├── llm_router.py            # ✨ Multi-provider LLM fallback chain
│   │   ├── llm_guardrails.py        # ✨ Input/output guardrails
│   │   ├── chatbot_handler.py       # ✨ LLM-powered screening Q&A
│   │   ├── embedding_engine.py      # SentenceTransformers + FAISS
│   │   ├── ranking_engine.py        # Multi-factor job scoring
│   │   ├── learning_engine.py       # Feedback score boosting
│   │   ├── profile_engine.py        # Resume parse + profile build
│   │   └── telegram_service.py      # Bot alerts & commands
│   ├── api/
│   │   └── main.py                  # FastAPI dashboard
│   ├── core/
│   │   ├── config.py                # Pydantic settings (loads user_data/)
│   │   ├── logging.py               # Loguru logger
│   │   ├── scheduler.py             # APScheduler + midnight LLM reset
│   │   └── network.py               # Network health checks
│   └── db/
│       ├── models.py                # SQLAlchemy ORM models
│       └── session.py               # DB session manager
│
├── data/                            # Runtime data (gitignored)
│   ├── cache/                       # Session cookies + debug screenshots
│   ├── faiss_index/                 # Persisted FAISS vectors
│   └── job_hunter.db                # SQLite database
└── docs/
```

---

## 📊 Dashboard & Telegram Commands

- **Web Dashboard:** `http://localhost:8000`

| Command        | Description                 |
| -------------- | --------------------------- |
| `/jobs`      | Latest matched jobs         |
| `/topjobs`   | Top 20 ranked jobs          |
| `/newjobs`   | Jobs found in last hour     |
| `/stats`     | Application stats & metrics |
| `/companies` | Top hiring companies        |
| `/skillgaps` | Skill gap analysis          |
