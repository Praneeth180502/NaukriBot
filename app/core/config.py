"""
Central configuration — loads user_data/config.yaml + user_data/.env
All components import `settings` from here.
"""
from __future__ import annotations

import os
from pathlib import Path
from typing import List, Optional

import yaml
from pydantic import BaseModel, field_validator
from pydantic_settings import BaseSettings


# ─────────────────────────────────────────────────────────────────────────────
# Sub-models
# ─────────────────────────────────────────────────────────────────────────────

class AppConfig(BaseModel):
    name: str = "AI Job Hunter"
    version: str = "1.0.0"
    debug: bool = False
    log_level: str = "INFO"


class ChatbotAnswersConfig(BaseModel):
    auto_answer: bool = True
    total_experience_years: float = 1.0
    notice_period_days: int = 0
    current_ctc_lpa: str = "4"
    expected_ctc_lpa: str = "6"
    current_location: str = "Hyderabad"
    willing_to_relocate: bool = True
    highest_qualification: str = "B.Tech"
    default_text: str = "Yes"


class NaukriConfig(BaseModel):
    email: str = ""
    password: str = ""
    profile_url: str = "https://www.naukri.com/mnjuser/profile"
    resume_path: str = "data/resume.pdf"
    crawl_interval_minutes: int = 15
    max_jobs_per_cycle: int = 100
    headless: bool = True
    auto_answer_chatbot: bool = True
    chatbot_answers: ChatbotAnswersConfig = ChatbotAnswersConfig()



class SearchConfig(BaseModel):
    target_roles: List[str] = [
        "Full Stack Developer", "Software Engineer", "Backend Developer",
        "Python Developer", "AI Engineer", "GenAI Engineer",
        "LLM Engineer", "RAG Engineer", "Machine Learning Engineer",
    ]
    locations: List[str] = ["Hyderabad", "Bangalore", "Chennai", "Pune", "Remote"]
    experience_min: int = 0
    experience_max: int = 2


class RankingConfig(BaseModel):
    resume_match: float = 0.40
    skill_match: float = 0.20
    location_match: float = 0.15
    experience_match: float = 0.15
    company_reputation: float = 0.10
    top_n: int = 20
    alert_threshold: float = 65.0


class TelegramConfig(BaseModel):
    bot_token: str = ""
    chat_id: str = ""


class ModelsConfig(BaseModel):
    embedding_model: str = "sentence-transformers/all-MiniLM-L6-v2"
    faiss_index_path: str = "data/faiss_index"
    models_cache_dir: str = "data/models"


class DatabaseConfig(BaseModel):
    url: str = "sqlite:///data/job_hunter.db"


class ApiConfig(BaseModel):
    host: str = "0.0.0.0"
    port: int = 8000
    reload: bool = False


class CacheConfig(BaseModel):
    enabled: bool = True
    cache_dir: str = "data/cache"
    db_path: str = "data/cache/cache_store.db"
    job_description_ttl_seconds: int = 86400
    embedding_ttl_seconds: int = 604800
    llm_response_ttl_seconds: int = 86400
    scraping_ttl_seconds: int = 900
    prompt_version: str = "v1"


class ReputableCompanies(BaseModel):
    tier1: List[str] = []
    tier2: List[str] = []
    tier3: List[str] = []

    def all_companies(self) -> dict[str, int]:
        """Returns {company_name: tier_score}"""
        result = {}
        for c in self.tier1:
            result[c.lower()] = 100
        for c in self.tier2:
            result[c.lower()] = 70
        for c in self.tier3:
            result[c.lower()] = 50
        return result


# ─────────────────────────────────────────────────────────────────────────────
# Root settings
# ─────────────────────────────────────────────────────────────────────────────

class LLMConfig(BaseModel):
    gemini_api_key: str = ""
    groq_api_key: str = ""


class GuardrailsConfig(BaseModel):
    """Settings for the app/guardrails safety layer (see GUARDRAILS.md)."""
    enabled: bool = True
    block_threshold: int = 60
    warn_threshold: int = 25
    max_text_chars: int = 8000
    allowed_apply_domains: List[str] = ["naukri.com"]
    extra_blocked_terms: List[str] = []
    rate_limits: dict = {}
    audit_log_path: str = "data/logs/guardrail_audit.jsonl"
    state_path: str = "data/cache/rate_limits.json"


# ─────────────────────────────────────────────────────────────────────────────
# Root settings
# ─────────────────────────────────────────────────────────────────────────────

class Settings(BaseModel):
    app: AppConfig = AppConfig()
    naukri: NaukriConfig = NaukriConfig()
    search: SearchConfig = SearchConfig()
    ranking: RankingConfig = RankingConfig()
    telegram: TelegramConfig = TelegramConfig()
    models: ModelsConfig = ModelsConfig()
    database: DatabaseConfig = DatabaseConfig()
    api: ApiConfig = ApiConfig()
    cache: CacheConfig = CacheConfig()
    reputable_companies: ReputableCompanies = ReputableCompanies()
    llm: LLMConfig = LLMConfig()
    guardrails: GuardrailsConfig = GuardrailsConfig()


def _load_yaml(path: str) -> dict:
    p = Path(path)
    if not p.exists():
        return {}
    with open(p) as f:
        return yaml.safe_load(f) or {}


def _load_env(path: str):
    """Load a .env file into os.environ if it exists."""
    from dotenv import load_dotenv
    p = Path(path)
    if p.exists():
        load_dotenv(dotenv_path=p, override=True)
        return True
    return False


def load_settings(config_path: str = None) -> Settings:
    # ── Load .env from user_data/ first, then root fallback ──
    if not _load_env("user_data/.env"):
        _load_env(".env")

    # ── Load config.yaml from user_data/ first, then config/ fallback ──
    if config_path is None:
        config_path = os.environ.get("CONFIG_PATH", None)
        if config_path is None:
            if Path("user_data/config.yaml").exists():
                config_path = "user_data/config.yaml"
            else:
                config_path = "config/config.yaml"

    data = _load_yaml(config_path)

    # ── Secrets — always loaded from .env (override any yaml values) ──
    if os.environ.get("TELEGRAM_BOT_TOKEN"):
        data.setdefault("telegram", {})["bot_token"] = os.environ["TELEGRAM_BOT_TOKEN"]
    if os.environ.get("TELEGRAM_CHAT_ID"):
        data.setdefault("telegram", {})["chat_id"] = os.environ["TELEGRAM_CHAT_ID"]
    if os.environ.get("NAUKRI_EMAIL"):
        data.setdefault("naukri", {})["email"] = os.environ["NAUKRI_EMAIL"]
    if os.environ.get("NAUKRI_PASSWORD"):
        data.setdefault("naukri", {})["password"] = os.environ["NAUKRI_PASSWORD"]

    # ── LLM API keys ──
    if os.environ.get("GEMINI_API_KEY"):
        data.setdefault("llm", {})["gemini_api_key"] = os.environ["GEMINI_API_KEY"]
    if os.environ.get("GROQ_API_KEY"):
        data.setdefault("llm", {})["groq_api_key"] = os.environ["GROQ_API_KEY"]

    return Settings(**data)


# Singleton
settings: Settings = load_settings()

