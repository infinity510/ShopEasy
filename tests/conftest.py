"""Pytest fixtures ensuring isolated test environments independent of local .env secrets."""

from __future__ import annotations

import pytest


@pytest.fixture(autouse=True)
def _isolate_env_api_keys(monkeypatch: pytest.MonkeyPatch) -> None:
    """Keep tests offline and deterministic unless a test explicitly injects API keys."""
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)
    monkeypatch.delenv("SERPAPI_KEY", raising=False)
    monkeypatch.delenv("SERPER_API_KEY", raising=False)
    monkeypatch.setenv("SHOPEASY_DISABLE_BROWSER_ENGINE", "1")
