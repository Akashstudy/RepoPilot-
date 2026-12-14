from types import SimpleNamespace
from unittest.mock import Mock
import pytest
from fastapi.testclient import TestClient
from langchain_core.documents import Document

from app.api import app
from app.agent import answers
from app.config import settings
from app.ingest.chunker import chunk_documents
from app.ingest.loader import repo_key

client = TestClient(app)
payload = {"repo_url": "https://github.com/a/b.git", "question": "Where is load_config?"}


@pytest.fixture
def setup(monkeypatch):
    answers._cache.clear()
    monkeypatch.setattr(settings, "llm_provider", "local")
    doc = Document(page_content="def load_config(): pass",
                   metadata={"source": "config.py", "revision": "v1", "url": "https://github.com/a/b/blob/v1/config.py"})
    model = Mock()
    model.return_value.stream.return_value = [SimpleNamespace(content="See "), SimpleNamespace(content="config.py")]
    check = Mock(return_value={"is_grounded": True})
    monkeypatch.setattr(answers, "search", lambda *_: [doc])
    monkeypatch.setattr(answers, "get_chat_llm", model)
    monkeypatch.setattr(answers, "check_hallucination", check)
    return doc, model, check


def test_fast_stream(setup):
    _, model, check = setup
    response = client.post("/ask/stream", json={**payload, "mode": "fast"})
    assert response.text.count('"type": "token"') == 2
    assert '"answer": "See config.py"' in response.text
    model.assert_called_once_with(lightweight=True)
    check.assert_not_called()


def test_cache_scope(setup):
    doc, model, check = setup
    def ask(**kwargs):
        return client.post("/ask", json={**payload, "mode": "balanced", **kwargs}).json()
    assert ask()["verified"]
    assert ask(session_id="another")["cached"]
    assert not ask(history=[{"role": "user", "content": "another question"}])["cached"]
    assert not ask(mode="deep")["cached"]
    model.assert_called_with(lightweight=False)
    doc.metadata["revision"] = "v2"
    assert not ask()["cached"]
    assert check.call_count == 4


def test_rejected_draft_is_not_cached(setup):
    _, model, check = setup
    check.return_value = {"is_grounded": False}
    model.return_value.stream.return_value = [SimpleNamespace(content="See config.py\nCONFIDENCE: 1")]
    for _ in range(2):
        data = client.post("/ask", json={**payload, "mode": "balanced"}).json()
        assert not data["verified"] and "See config.py" not in data["answer"]
        assert data["confidence"] is None
    assert model.call_count == 2


def test_repo_key_and_sources():
    assert repo_key(payload["repo_url"]) == "https://github.com/a/b"
    assert repo_key(payload["repo_url"]) != repo_key("https://github.com/c/b")
    doc = Document(page_content="def load_config():\n    pass", metadata={
        "source": "config.py", "url": "https://github.com/a/b/blob/v1/config.py"})
    other = Document(page_content="noise", metadata={"source": "other.py"})
    assert answers.lexical_rank("load_config", [other, doc])[0] == doc
    assert chunk_documents([doc])[0].metadata["url"].endswith("#L1-L2")


def test_validation():
    assert client.post("/ask", json={**payload, "mode": "invalid"}).status_code == 422
    assert client.post("/ask", json={**payload, "question": " "}).status_code == 422


@pytest.mark.parametrize("mode", ["fast", "balanced", "deep"])
def test_confidence_stream_and_cache(setup, mode):
    _, model, _ = setup
    model.return_value.stream.return_value = [
        SimpleNamespace(content=s) for s in ["See config.py\nCON", "FIDENCE:", " 0.", "87\n"]
    ]
    request = {**payload, "mode": mode}
    stream = client.post("/ask/stream", json=request).text
    assert '"confidence": 0.87' in stream
    assert "FIDENCE" not in stream and "CON" not in stream
    data = client.post("/ask", json=request).json()
    assert data["answer"] == "See config.py"
    assert data["cached"] and data["confidence"] == .87


@pytest.mark.parametrize("score, expected", [("0", 0), ("1", 1), ("1.1", None), ("NaN", None)])
def test_confidence_range(setup, score, expected):
    _, model, _ = setup
    model.return_value.stream.return_value = [SimpleNamespace(content=f"Answer\nCONFIDENCE: {score}")]
    response = client.post("/ask", json={**payload, "mode": "fast"}).json()
    assert response["confidence"] == expected
    assert response["answer"] == "Answer"


def test_failed_check_preserves_only_a_labeled_uncached_draft(setup):
    _, model, check = setup
    check.side_effect = RuntimeError("verification unavailable")
    for _ in range(2):
        result = client.post("/ask", json={**payload, "mode": "balanced"}).json()
        assert result["answer"].startswith("**Unverified draft.")
        assert "See config.py" in result["answer"]
        assert result["citations"] and not result["verified"]
        assert result["confidence"] is None and not result["cached"]
    assert model.call_count == 2


def test_gateway_error_does_not_blame_index(setup):
    _, model, _ = setup
    error = RuntimeError("private provider details")
    error.status_code = 502
    model.return_value.stream.side_effect = error
    response = client.post("/ask/stream", json={**payload, "mode": "fast"})
    assert "HTTP 502" in response.text
    assert "private provider details" not in response.text
    assert "Check the index" not in response.text
