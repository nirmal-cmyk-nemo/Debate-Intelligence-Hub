"""
Shared Connection-Pooled HTTP Client Module for Debate Intelligence Hub.

Feature Overview:
    Provides a process-wide, thread-safe `requests.Session` configured with
    keep-alive connection pooling (`HTTPAdapter`) and standardized `User-Agent`
    headers from `config.py`. Reusing persistent TCP/TLS sockets across
    concurrent RSS pulls, Google News queries, GDELT archive fetches, and
    local Ollama GenAI requests eliminates redundant TLS handshakes and cuts
    network latency substantially.

Use Cases:
    1. Concurrent RSS & Google News Ingestion: Shares warm HTTPS keep-alive
       connections across worker threads in `services/news_collector.py`.
    2. Single-Article Web Scraping: Reuses pooled connections when fetching
       public news URLs.
    3. Local GenAI Requests: Provides low-overhead localhost HTTP pooling for
       optional Ollama calls in `editorial_bot.py` and `qa_search_engine.py`.
"""

import threading
import requests
from requests.adapters import HTTPAdapter

import config

_SESSION_LOCK = threading.Lock()
_SHARED_SESSION: requests.Session = None  # type: ignore[assignment]


def get_http_session() -> requests.Session:
    """Return a singleton thread-safe `requests.Session` with connection pooling enabled."""
    global _SHARED_SESSION
    if _SHARED_SESSION is None:
        with _SESSION_LOCK:
            if _SHARED_SESSION is None:
                session = requests.Session()
                adapter = HTTPAdapter(
                    pool_connections=config.HTTP_POOL_CONNECTIONS,
                    pool_maxsize=config.HTTP_POOL_MAXSIZE,
                    max_retries=1,
                )
                session.mount("https://", adapter)
                session.mount("http://", adapter)
                session.headers.update({"User-Agent": config.USER_AGENT})
                _SHARED_SESSION = session
    return _SHARED_SESSION
