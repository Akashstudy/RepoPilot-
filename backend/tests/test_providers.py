from unittest.mock import patch

from fastapi.testclient import TestClient
from app.api import app
from app.agent import llm
from app.config import settings


def test_auto_and_optional_fallback(monkeypatch):
    monkeypatch.setattr(settings, "llm_provider", "auto")
    monkeypatch.setattr(settings, "gemini_api_key", "")
    monkeypatch.setattr(settings, "groq_api_key", "test-groq")
    assert llm.provider() == "groq"
    monkeypatch.setattr(settings, "gemini_api_key", "test-gemini")
    assert llm.provider() == "gemini"
    assert llm.model_name(True) == settings.gemini_fast_model
    with patch.object(llm, "ChatOpenAI") as primary, patch.object(llm, "ChatGroq") as backup:
        monkeypatch.setattr(settings, "enable_groq_fallback", False)
        llm.get_chat_llm()
        backup.assert_not_called()
        monkeypatch.setattr(settings, "enable_groq_fallback", True)
        llm.get_chat_llm()
        backup.assert_called_once()
        primary.return_value.with_fallbacks.assert_called_once()


def test_status_does_not_call_model_or_expose_key(monkeypatch):
    monkeypatch.setattr(settings, "llm_provider", "gemini")
    monkeypatch.setattr(settings, "gemini_api_key", "test-only-value")
    with patch.object(llm, "ChatOpenAI") as client:
        response = TestClient(app).get("/api/status")
        client.assert_not_called()
    assert response.json()["llm"]["configured"]
    assert "test-only-value" not in response.text
    monkeypatch.setattr(settings, "gemini_api_key", "")
    assert llm.configuration_error()


def test_score_alone_is_not_an_answer(monkeypatch):
    from app.agent.nodes import generator
    from langchain_core.runnables import RunnableLambda

    fake = RunnableLambda(lambda _: "CONFIDENCE: 0.95")
    monkeypatch.setattr(generator, "get_chat_llm", lambda **kwargs: fake)
    result = generator.generate({"question": "What is RepoPilot?"})
    assert "no answer" in result["generation"]
    assert result["confidence_score"] == 0
