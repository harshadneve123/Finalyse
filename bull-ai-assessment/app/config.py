"""Application configuration and filesystem locations."""
from pathlib import Path
import os

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env")


class Settings:
    BASE_DIR = BASE_DIR
    APP_NAME = os.getenv("APP_NAME", "Bull AI Research Report Generator")
    APP_VERSION = os.getenv("APP_VERSION", "1.0.0")
    DEBUG = os.getenv("DEBUG", "false").lower() == "true"
    GROQ_API_KEY = os.getenv("GROQ_API_KEY", "")
    GROQ_MODEL = os.getenv("GROQ_MODEL", "llama-3.3-70b-versatile")
    LLM_TIMEOUT_SECONDS = int(os.getenv("LLM_TIMEOUT_SECONDS", "90"))
    LLM_TEMPERATURE = float(os.getenv("LLM_TEMPERATURE", "0"))
    LLM_TOP_P = float(os.getenv("LLM_TOP_P", "1"))
    LLM_MAX_RETRIES = int(os.getenv("LLM_MAX_RETRIES", "2"))
    # Per-agent budgets keep requests under a conservative TPM limit.
    CHUNK_SIZE_TOKENS = int(os.getenv("CHUNK_SIZE_TOKENS", "1800"))
    CHUNK_OVERLAP_TOKENS = int(os.getenv("CHUNK_OVERLAP_TOKENS", "180"))
    RETRIEVAL_CHUNKS_PER_AGENT = int(os.getenv("NUMBER_OF_RETRIEVED_CHUNKS", "2"))
    AGENT_MAX_COMPLETION_TOKENS = int(os.getenv("MAX_OUTPUT_TOKENS", "500"))
    MAX_CONTEXT_TOKENS = int(os.getenv("MAX_CONTEXT_TOKENS", "1600"))
    MAX_TOTAL_TOKENS_PER_REPORT = int(os.getenv("MAX_REPORT_TOKEN_BUDGET", "9000"))
    NUMBER_OF_AGENTS = int(os.getenv("NUMBER_OF_AGENTS", "4"))
    TOKENIZER_ENCODING = os.getenv("TOKENIZER_ENCODING", "cl100k_base")
    EMBEDDING_DIMENSIONS = int(os.getenv("EMBEDDING_DIMENSIONS", "768"))
    MAX_UPLOAD_MB = int(os.getenv("MAX_UPLOAD_MB", "20"))
    UPLOAD_DIR = BASE_DIR / "app" / "uploads"
    REPORT_DIR = BASE_DIR / "app" / "generated_reports"
    CHART_DIR = BASE_DIR / "app" / "charts"
    LOG_DIR = BASE_DIR / "app" / "logs"
    DEBUG_RUN_DIR = BASE_DIR / "debug_runs"
    TEMPLATE_DIR = BASE_DIR / "app" / "templates"
    STATIC_DIR = BASE_DIR / "app" / "static"


settings = Settings()
for directory in (settings.UPLOAD_DIR, settings.REPORT_DIR, settings.CHART_DIR, settings.LOG_DIR, settings.DEBUG_RUN_DIR):
    directory.mkdir(parents=True, exist_ok=True)
