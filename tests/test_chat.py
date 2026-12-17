"""Tests for bottom-right shopping chatbot and free LLM integrations (Gemini, Groq, Ollama, Built-in)."""

from __future__ import annotations

from pathlib import Path
import json
import httpx
import pytest
from aiohttp.test_utils import TestClient, TestServer

from app.main import create_app

pytestmark = pytest.mark.anyio


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


async def test_builtin_chatbot_answers_grounded_questions(tmp_path: Path) -> None:
    # Mock transport that refuses connections so Ollama probe fails fast and uses Built-in Assistant
    def fail_transport(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("No local Ollama in unit test", request=request)

    mock_http = httpx.AsyncClient(transport=httpx.MockTransport(fail_transport))
    app = create_app(db_path=tmp_path / "chat_builtin.db", llm_http_client=mock_http)
    client = TestClient(TestServer(app))
    await client.start_server()
    try:
        cmp_resp = await client.post(
            "/api/compare",
            json={
                "products": [{"name": "rice", "quantity": 1}],
                "selected_sites": ["flipkart", "amazon_in", "zepto", "blinkit", "bigbasket"],
                "location": {"pincode": "560043", "city": "Bengaluru"},
            },
        )
        assert cmp_resp.status == 200
        cid = (await cmp_resp.json())["comparison_id"]

        for q, expected_word in [
            ("Which option is best overall?", "₹"),
            ("What is the cheapest price?", "lowest landed cost"),
            ("Does it deliver fast to my pincode?", "Bengaluru"),
            ("Compare Flipkart vs Amazon.in", "Flipkart"),
            ("How are scores calculated?", "Bayesian"),
        ]:
            r = await client.post("/api/chat", json={"message": q, "comparison_id": cid})
            assert r.status == 200
            data = await r.json()
            assert data["provider"] == "builtin"
            assert expected_word.lower() in data["reply"].lower()
    finally:
        await client.close()
        await mock_http.aclose()


async def test_gemini_groq_and_ollama_free_llm_providers_and_fallback(tmp_path: Path) -> None:
    seen_models: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if "generativelanguage.googleapis.com/v1/interactions" in url:
            body = json.loads(request.content.decode("utf-8"))
            seen_models.append(body["model"])
            assert "Bengaluru" in body["system_instruction"]
            if request.headers.get("x-goog-api-key") == "bad_key":
                return httpx.Response(429, json={"error": "rate_limited"})
            return httpx.Response(
                200,
                json={
                    "status": "completed",
                    "steps": [
                        {
                            "type": "model_output",
                            "content": [
                                {"type": "text", "text": "Gemini recommends Amazon.in based on your data."}
                            ],
                        }
                    ],
                },
            )
        if "api.groq.com/openai/v1/chat/completions" in url:
            return httpx.Response(
                200,
                json={
                    "choices": [
                        {"message": {"content": "Groq says Flipkart SuperComNet is cheapest."}}
                    ]
                },
            )
        if url.endswith("/api/tags"):
            return httpx.Response(200, json={"models": [{"name": "llama3.2:latest"}]})
        if url.endswith("/api/chat"):
            return httpx.Response(
                200,
                json={"message": {"content": "Ollama local model says Zepto delivers today."}},
            )
        return httpx.Response(404)

    mock_http = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    app = create_app(db_path=tmp_path / "chat_llm.db", llm_http_client=mock_http)
    client = TestClient(TestServer(app))
    await client.start_server()
    try:
        cmp_resp = await client.post(
            "/api/compare",
            json={
                "products": [{"name": "Sony WH-1000XM5", "quantity": 1}],
                "selected_sites": ["flipkart", "amazon_in", "zepto"],
                "location": {"pincode": "560001", "city": "Bengaluru"},
            },
        )
        cid = (await cmp_resp.json())["comparison_id"]

        # 1. Gemini Free key
        set_g = await client.post("/api/settings", json={"gemini_api_key": "valid_gemini_1234"})
        assert (await set_g.json())["settings"]["has_gemini_key"] is True
        g_chat = await (
            await client.post("/api/chat", json={"message": "Best deal?", "comparison_id": cid})
        ).json()
        assert g_chat["provider"] == "gemini_free"
        assert "Gemini recommends" in g_chat["reply"]
        assert seen_models[-1] == "gemini-3.5-flash-lite"

        # 2. Gemini fails (429) + Groq key configured -> falls over to Groq Free
        await client.post(
            "/api/settings",
            json={"gemini_api_key": "bad_key", "groq_api_key": "gsk_valid_9999"},
        )
        q_chat = await (
            await client.post("/api/chat", json={"message": "Cheapest?", "comparison_id": cid})
        ).json()
        assert q_chat["provider"] == "groq_free"
        assert "Groq says" in q_chat["reply"]

        # 3. Clear cloud keys -> auto-detects local Ollama when available
        await client.post("/api/settings", json={"clear_llm_keys": True})
        o_chat = await (
            await client.post("/api/chat", json={"message": "Fastest?", "comparison_id": cid})
        ).json()
        assert o_chat["provider"] == "ollama_local"
        assert "Ollama local" in o_chat["reply"]
    finally:
        await client.close()
        await mock_http.aclose()
