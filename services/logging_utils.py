"""
Structured Application & GenAI Logging Utilities for Debate Intelligence Hub.

Feature Overview:
    Provides centralized INFO-level observability across every backend service,
    database helper, and route handler in Debate Intelligence Hub. Every
    instrumented function call logs its name and sanitized parameters, while
    every GenAI / local LLM call logs the provider, model name, prompt,
    configuration parameters, and response output with inline binary/media data
    safely stripped.

Use Cases:
    1. Function Call Auditing: Decorate public service and database functions
       with `@log_call` to trace execution flow and parameters at INFO level.
    2. GenAI Observability: Wrap local Ollama or external GenAI invocations
       with `log_genai_call()` so prompt engineering, model choices, and
       outputs are transparently auditable.
    3. Inline Data Stripping: Automatically replaces raw audio/video `bytes`,
       `bytearray`, `memoryview`, base64 data URIs, and oversized payloads with
       compact size descriptors (`<bytes: 124800 bytes>`) so logs remain fast
       and human-readable.
"""

import functools
import inspect
import json
import logging
import os
import re
from typing import Any, Callable, Dict, Optional

import config

_DATA_URI_RE = re.compile(r"data:[^;]+;base64,[A-Za-z0-9+/=]{32,}")
_CONFIGURED = False


def get_app_logger(name: str = "debate_hub") -> logging.Logger:
    """Configure (once) and return a named application logger at the configured level."""
    global _CONFIGURED
    root_logger = logging.getLogger("debate_hub")

    if not _CONFIGURED:
        level = getattr(logging, config.LOG_LEVEL, logging.INFO)
        root_logger.setLevel(level)
        formatter = logging.Formatter(
            "%(asctime)s [%(levelname)s] %(name)s: %(message)s",
            datefmt="%Y-%m-%d %H:%M:%S",
        )

        stream_handler = logging.StreamHandler()
        stream_handler.setFormatter(formatter)
        root_logger.addHandler(stream_handler)

        try:
            os.makedirs(os.path.dirname(config.LOG_FILE), exist_ok=True)
            file_handler = logging.FileHandler(config.LOG_FILE, encoding="utf-8")
            file_handler.setFormatter(formatter)
            root_logger.addHandler(file_handler)
        except OSError:
            pass

        root_logger.propagate = False
        _CONFIGURED = True

    if name == "debate_hub" or name.startswith("debate_hub."):
        return logging.getLogger(name)
    return logging.getLogger(f"debate_hub.{name}")


def strip_inline_data(value: Any, max_chars: Optional[int] = None) -> Any:
    """Recursively sanitize a value for logging by stripping binary/inline data and truncating long strings."""
    limit = max_chars if max_chars is not None else config.LOG_MAX_PARAM_CHARS

    if isinstance(value, (bytes, bytearray, memoryview)):
        return f"<{type(value).__name__}: {len(value)} bytes stripped>"

    if isinstance(value, str):
        cleaned = _DATA_URI_RE.sub("<inline-data-uri stripped>", value)
        if len(cleaned) > limit:
            return f"{cleaned[:limit]}... <truncated {len(cleaned)} chars>"
        return cleaned

    if isinstance(value, dict):
        sanitized: Dict[str, Any] = {}
        for k, v in list(value.items())[:25]:
            key_low = str(k).lower()
            if key_low in {"inline_data", "media_bytes", "audio_bytes", "wav_bytes", "pcm_bytes", "raw"}:
                sanitized[str(k)] = f"<inline-data stripped: {len(v) if hasattr(v, '__len__') else 'blob'}>"
            else:
                sanitized[str(k)] = strip_inline_data(v, max_chars=limit)
        if len(value) > 25:
            sanitized["..."] = f"+{len(value) - 25} more keys"
        return sanitized

    if isinstance(value, (list, tuple)):
        if len(value) > 8:
            head = [strip_inline_data(item, max_chars=min(limit, 100)) for item in value[:4]]
            return head + [f"... ({len(value)} items total)"]
        return [strip_inline_data(item, max_chars=min(limit, 120)) for item in value]

    return value


def log_call(fn: Callable) -> Callable:
    """Decorator that logs every call to `fn` at INFO level along with its sanitized arguments."""
    sig = inspect.signature(fn)
    logger = get_app_logger(fn.__module__)

    @functools.wraps(fn)
    def wrapper(*args: Any, **kwargs: Any) -> Any:
        try:
            bound = sig.bind_partial(*args, **kwargs)
            bound.apply_defaults()
            params = {k: strip_inline_data(v) for k, v in bound.arguments.items()}
            logger.info("CALL %s(%s)", fn.__qualname__, json.dumps(params, default=str))
        except Exception:
            logger.info("CALL %s()", fn.__qualname__)
        return fn(*args, **kwargs)

    return wrapper


def log_genai_call(
    provider: str,
    model: str,
    prompt: str,
    genai_config: Optional[Dict[str, Any]] = None,
    output: Any = None,
    status: str = "ok",
    error: Optional[str] = None,
) -> None:
    """Log a GenAI / LLM invocation at INFO level with model, prompt, config, and output (stripping inline data)."""
    logger = get_app_logger("genai")
    payload = {
        "provider": provider,
        "model": model,
        "config": strip_inline_data(genai_config or {}, max_chars=500),
        "prompt": strip_inline_data(prompt, max_chars=2000),
        "status": status,
        "output": strip_inline_data(output, max_chars=2000),
    }
    if error:
        payload["error"] = str(error)
    logger.info("GENAI_CALL %s", json.dumps(payload, default=str))
