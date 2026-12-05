"""
Centralized Configuration Module for Debate Intelligence Hub.

Feature Overview:
    This module serves as the single source of truth for every configurable
    parameter across the Debate Intelligence Hub application. Centralizing
    configuration ensures that deployment settings, AI/GenAI model names,
    audio processing thresholds, YouTube ingestion options, logging policies,
    and default news sources/topics can be tuned from one file or overridden
    via environment variables without touching business logic.

Use Cases:
    1. Localhost Server Deployment: Adjust host, port, and debug flags via
       `DIH_HOST`, `DIH_PORT`, and `DIH_DEBUG`.
    2. Local GenAI / LLM Integration: Point the Editorial Bot and Q&A Search
       Engine at a local Ollama model (e.g. `DIH_OLLAMA_MODEL=llama3.2`) and
       configure endpoint URL, timeout, temperature, and token limits.
    3. Speech Audio & STT Tuning: Tune maximum speech duration (7m + 1m buffer),
       full-debate recording limit (65m), parallel STT worker concurrency,
       VAD silence thresholds, and acoustic delivery WPM targets.
    4. YouTube Ingestion Configuration: Configure preferred caption languages
       and download timeouts for debate videos.
    5. News Collection Defaults: Manage default RSS outlets, request timeouts,
       and initial policy topics seeded into SQLite.
"""

import os

# ---------------------------------------------------------------------------
# Paths & Database
# ---------------------------------------------------------------------------
BASE_DIR = os.path.abspath(os.path.dirname(__file__))
DATA_DIR = os.path.join(BASE_DIR, "data")
DB_PATH = os.environ.get("DIH_DB_PATH", os.path.join(DATA_DIR, "debate_hub.db"))
SQLITE_BUSY_TIMEOUT_SEC = float(os.environ.get("DIH_SQLITE_TIMEOUT", "15.0"))

# ---------------------------------------------------------------------------
# Flask Server Settings
# ---------------------------------------------------------------------------
FLASK_HOST = os.environ.get("DIH_HOST", "127.0.0.1")
FLASK_PORT = int(os.environ.get("DIH_PORT", "5000"))
DEBUG = os.environ.get("DIH_DEBUG", "false").lower() == "true"

# ---------------------------------------------------------------------------
# Logging Settings
# ---------------------------------------------------------------------------
LOG_LEVEL = os.environ.get("DIH_LOG_LEVEL", "INFO").upper()
LOG_FILE = os.environ.get("DIH_LOG_FILE", os.path.join(DATA_DIR, "debate_hub.log"))
LOG_MAX_PARAM_CHARS = int(os.environ.get("DIH_LOG_MAX_PARAM_CHARS", "260"))

# ---------------------------------------------------------------------------
# GenAI / Local LLM Configuration (Optional Ollama — Zero Paid APIs)
# ---------------------------------------------------------------------------
OLLAMA_MODEL = os.environ.get("DIH_OLLAMA_MODEL", "").strip()
OLLAMA_BASE_URL = os.environ.get("DIH_OLLAMA_BASE_URL", "http://127.0.0.1:11434").rstrip("/")
OLLAMA_TIMEOUT_SEC = float(os.environ.get("DIH_OLLAMA_TIMEOUT", "8.0"))
OLLAMA_TEMPERATURE = float(os.environ.get("DIH_OLLAMA_TEMPERATURE", "0.2"))

# ---------------------------------------------------------------------------
# Speech-to-Text (STT), Audio Processing & Session Cache Configuration
# ---------------------------------------------------------------------------
STT_DEFAULT_LANGUAGE = os.environ.get("DIH_STT_LANGUAGE", "en-US")
STT_TARGET_CHUNK_SECONDS = int(os.environ.get("DIH_STT_CHUNK_SECONDS", "34"))
STT_MAX_PARALLEL_WORKERS = int(os.environ.get("DIH_STT_MAX_WORKERS", "8"))
STT_SILENCE_RMS_THRESHOLD = int(os.environ.get("DIH_STT_SILENCE_RMS", "140"))

STANDARD_SPEECH_SECONDS = int(os.environ.get("DIH_STANDARD_SPEECH_SEC", "420"))   # 7 min
MAX_SPEECH_SECONDS = int(os.environ.get("DIH_MAX_SPEECH_SEC", "480"))             # 8 min (7m + 1m buffer)
FULL_DEBATE_MAX_SECONDS = int(os.environ.get("DIH_FULL_DEBATE_MAX_SEC", "3900"))  # 65 min
SPEECH_SESSION_TTL_SECONDS = int(os.environ.get("DIH_SESSION_TTL_SEC", "3600"))   # 60 min cache
SPEECH_SESSION_MAX_ITEMS = int(os.environ.get("DIH_SESSION_MAX_ITEMS", "12"))

# Vocal Delivery Coaching Thresholds
DELIVERY_OPTIMAL_WPM_MIN = 130.0
DELIVERY_OPTIMAL_WPM_MAX = 175.0
DELIVERY_FAST_WPM_THRESHOLD = 188.0
DELIVERY_SLOW_WPM_THRESHOLD = 112.0
DELIVERY_STRATEGIC_PAUSE_MIN_SEC = 0.6
DELIVERY_HESITATION_PAUSE_MIN_SEC = 2.8

# ---------------------------------------------------------------------------
# YouTube Ingestion Configuration
# ---------------------------------------------------------------------------
YOUTUBE_PREFERRED_LANGS = ["en", "en-US", "en-GB", "en-AU", "en-CA"]
YOUTUBE_DOWNLOAD_TIMEOUT_SEC = int(os.environ.get("DIH_YT_TIMEOUT", "120"))

# ---------------------------------------------------------------------------
# News Collection, NLP Caching & HTTP Client Pool Settings
# ---------------------------------------------------------------------------
REQUEST_TIMEOUT = int(os.environ.get("DIH_HTTP_TIMEOUT", "12"))
HTTP_POOL_CONNECTIONS = int(os.environ.get("DIH_HTTP_POOL_CONN", "16"))
HTTP_POOL_MAXSIZE = int(os.environ.get("DIH_HTTP_POOL_MAX", "24"))
NEWS_COLLECT_MAX_WORKERS = int(os.environ.get("DIH_NEWS_MAX_WORKERS", "6"))
NLP_LRU_CACHE_SIZE = int(os.environ.get("DIH_NLP_CACHE_SIZE", "2048"))
SQLITE_CACHE_SIZE_KB = int(os.environ.get("DIH_SQLITE_CACHE_KB", "16000"))
USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/124.0.0.0 Safari/537.36 DebateIntelligenceHub/1.0"
)

DEFAULT_SOURCES = [
    {
        "name": "Reuters",
        "url": "https://news.google.com/rss/search?q=site:reuters.com+when:2d&hl=en-US&gl=US&ceid=US:en",
        "active": 1,
    },
    {
        "name": "Associated Press",
        "url": "https://news.google.com/rss/search?q=site:apnews.com+when:2d&hl=en-US&gl=US&ceid=US:en",
        "active": 1,
    },
    {
        "name": "BBC",
        "url": "https://feeds.bbci.co.uk/news/world/rss.xml",
        "active": 1,
    },
    {
        "name": "Al Jazeera",
        "url": "https://www.aljazeera.com/xml/rss/all.xml",
        "active": 1,
    },
    {
        "name": "NPR",
        "url": "https://feeds.npr.org/1001/rss.xml",
        "active": 1,
    },
    {
        "name": "CNBC",
        "url": "https://www.cnbc.com/id/100003114/device/rss/rss.html",
        "active": 1,
    },
    {
        "name": "The Guardian",
        "url": "https://www.theguardian.com/world/rss",
        "active": 1,
    },
    {
        "name": "Financial Times",
        "url": "https://www.ft.com/world?format=rss",
        "active": 1,
    },
    {
        "name": "DW News",
        "url": "https://rss.dw.com/rdf/rss-en-world",
        "active": 1,
    },
]

DEFAULT_TOPICS = [
    {
        "name": "AI Governance",
        "keywords": "ai, artificial intelligence, algorithm, frontier model, red-teaming, compute, open-weight, automation, tech, digital, cyber",
        "active": 1,
    },
    {
        "name": "Climate & Energy",
        "keywords": "climate, energy, grid, renewable, solar, wind, carbon, emissions, fossil, electricity, power, net zero, environment",
        "active": 1,
    },
    {
        "name": "Education Policy",
        "keywords": "school, schools, education, student, students, teacher, teachers, tuition, university, curriculum, classroom, private school",
        "active": 1,
    },
    {
        "name": "Economy & Markets",
        "keywords": "economy, inflation, central bank, interest rate, gdp, tariff, trade, market, stocks, fiscal, recession, treasury, bond",
        "active": 1,
    },
    {
        "name": "Geopolitics & Security",
        "keywords": "diplomacy, treaty, sanctions, military, defense, border, summit, security, conflict, nato, un, foreign policy, maritime, shipping",
        "active": 1,
    },
    {
        "name": "Healthcare & Bioethics",
        "keywords": "health, hospital, vaccine, medicine, pharmaceutical, clinic, disease, mental health, public health, who",
        "active": 1,
    },
]
