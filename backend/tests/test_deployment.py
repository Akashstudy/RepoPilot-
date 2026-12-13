from pathlib import Path
from unittest.mock import patch, Mock

from app.ingest.loader import GitRepoLoader
from app.ingest.embedder import ChromaMiniLMEmbeddings


def test_loader_reads_regular_files_and_skips_links(tmp_path):
    outside = tmp_path / "outside.txt"
    outside.write_text("private text")

    def populate(url, directory, depth):
        root = Path(directory)
        (root / "README.md").write_text("public docs")
        (root / "link.md").symlink_to(outside)
        return Mock(**{"head.commit.hexsha": "abc123"})

    with patch("app.ingest.loader.Repo.clone_from", side_effect=populate):
        docs = GitRepoLoader("https://github.com/example/project").load_all()
    assert any(d.page_content == "public docs" for d in docs)
    assert any(d.metadata["url"].endswith("/blob/abc123/README.md") for d in docs)
    assert all("private text" not in d.page_content for d in docs)


def test_cpu_embedding_adapter_matches_query_and_document_shapes():
    import numpy as np
    with patch("chromadb.utils.embedding_functions.DefaultEmbeddingFunction") as model:
        model.return_value.return_value = [np.array([0.25, 0.75])]
        adapter = ChromaMiniLMEmbeddings()
        assert adapter.embed_query("query") == [0.25, 0.75]
        assert adapter.embed_documents(["document"]) == [[0.25, 0.75]]


def test_clone_failure_only_reuses_index_for_requested_repository(monkeypatch):
    from fastapi.testclient import TestClient
    from app import api
    from app.ingest.loader import RepositoryCloneError

    def fail_clone(_url):
        raise RepositoryCloneError("network unavailable")

    def lookup(*, where, include):
        assert include == []
        return {"ids": ["saved-chunk"] if where == {"repository": "https://github.com/owner/repo"} else []}

    monkeypatch.setattr(api, "ingest_git_repo", fail_clone)
    monkeypatch.setattr(api, "get_vector_store", lambda: Mock(get=lookup))
    client = TestClient(api.app)
    saved = client.post("/ingest", json={"repo_url": "https://github.com/Owner/Repo.git"})
    assert saved.status_code == 200
    assert saved.json()["reused_index"] and saved.json()["chunks_stored"] == 1
    missing = client.post("/ingest", json={"repo_url": "https://github.com/Other/Repo.git"})
    assert missing.status_code == 502
    assert "no saved index" in missing.json()["detail"]
