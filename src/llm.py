"""
llm.py — LLM client factory.

All LLM access in the codebase goes through get_llm().
To swap providers (e.g. Groq → Gemini), change the LLM_PROVIDER env var.
No other file needs to change.

Supported providers:
  - "groq"   → Groq API with Llama 3.3 70B (default, free tier)
  - "gemini" → Google Gemini Flash (free tier, requires GOOGLE_API_KEY)
"""

from __future__ import annotations

import logging
import os

from dotenv import load_dotenv

load_dotenv()

logger = logging.getLogger(__name__)

# Cache the LLM instance to avoid re-initialising on every node call
_llm_instance = None


def get_llm():
    """
    Return the configured LangChain chat model instance (cached after first call).

    Provider selection via LLM_PROVIDER env var:
      - "groq"   (default) → langchain_groq.ChatGroq
      - "gemini"           → langchain_google_genai.ChatGoogleGenerativeAI

    The returned object supports .with_structured_output(PydanticModel) for
    structured output — all agent LLM calls MUST use with_structured_output,
    never parse raw text with regex.

    GROQ FREE TIER NOTE: ~6,000 tokens/min on Llama 3.3 70B.
    Large PRs with many parallel agent calls may hit this limit.
    Retry with backoff is configured via LLM_MAX_RETRIES in config.py.
    """
    global _llm_instance
    if _llm_instance is not None:
        return _llm_instance

    provider = os.getenv("LLM_PROVIDER", "groq").lower()
    model = os.getenv("LLM_MODEL", "llama-3.3-70b-versatile")

    logger.info("Initialising LLM: provider=%s, model=%s", provider, model)

    if provider == "groq":
        _llm_instance = _make_groq_llm(model)
    elif provider == "gemini":
        _llm_instance = _make_gemini_llm(model)
    else:
        raise ValueError(
            f"Unknown LLM_PROVIDER: '{provider}'. "
            "Set LLM_PROVIDER to 'groq' or 'gemini' in your .env file."
        )

    return _llm_instance


def _make_groq_llm(model: str):
    """Initialise a Groq LLM via langchain-groq."""
    try:
        from langchain_groq import ChatGroq
    except ImportError as e:
        raise ImportError(
            "langchain-groq is not installed. Run: pip install langchain-groq"
        ) from e

    api_key = os.getenv("GROQ_API_KEY")
    if not api_key:
        raise EnvironmentError(
            "GROQ_API_KEY is not set. Copy .env.example to .env and add your key."
        )

    return ChatGroq(
        model=model,
        api_key=api_key,
        temperature=0,       # deterministic output for structured review findings
        max_retries=3,       # built-in retry for transient 429/5xx errors
    )


def _make_gemini_llm(model: str):
    """
    Initialise a Google Gemini LLM via langchain-google-genai.
    Default model: gemini-1.5-flash (free tier, requires GOOGLE_API_KEY).
    """
    try:
        from langchain_google_genai import ChatGoogleGenerativeAI
    except ImportError as e:
        raise ImportError(
            "langchain-google-genai is not installed. "
            "Run: pip install langchain-google-genai"
        ) from e

    api_key = os.getenv("GOOGLE_API_KEY")
    if not api_key:
        raise EnvironmentError(
            "GOOGLE_API_KEY is not set. Add it to your .env file."
        )

    gemini_model = model if model != "llama-3.3-70b-versatile" else "gemini-1.5-flash"
    return ChatGoogleGenerativeAI(
        model=gemini_model,
        google_api_key=api_key,
        temperature=0,
    )


def reset_llm_cache() -> None:
    """Clear the cached LLM instance (useful in tests to swap providers)."""
    global _llm_instance
    _llm_instance = None
