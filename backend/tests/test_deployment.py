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


def test_refresh_only_publishes_a_complete_index(tmp_path, monkeypatch):
    import pytest
    from langchain_chroma import Chroma
    from langchain_core.documents import Document
    from langchain_core.embeddings import Embeddings

    from app.config import settings
    from app.ingest import embedder
    from app.ingest.index_scope import repository_scope

    class FixedEmbedding(Embeddings):
        def embed_documents(self, texts):
            return [[1.0, 0.0] for _ in texts]

        def embed_query(self, text):
            return [1.0, 0.0]

    repository = "https://github.com/example/project"
    monkeypatch.setattr(settings, "chroma_persist_dir", str(tmp_path))
    store = Chroma(embedding_function=FixedEmbedding(), persist_directory=str(tmp_path))
    monkeypatch.setattr(embedder, "get_vector_store", lambda: store)
    store.add_documents([Document(page_content="old version", metadata={"repository": repository})])
    other = "https://github.com/example/other"
    store.add_documents([Document(page_content="unrelated", metadata={"repository": other})])
    replacement = [Document(page_content=f"new chunk {i}", metadata={"repository": repository})
                   for i in range(101)]

    def visible():
        with repository_scope(repository) as scope:
            return store.get(where=scope, include=["documents"])["documents"]

    add_documents = store.add_documents

    def interrupted(batch):
        assert visible() == ["old version"]
        if len(batch) == 1:
            raise RuntimeError("simulated interruption")
        return add_documents(batch)

    with patch.object(store, "add_documents", side_effect=interrupted):
        with pytest.raises(RuntimeError, match="simulated interruption"):
            embedder.embed_and_store(replacement, repo_name="project")

    assert visible() == ["old version"]
    assert store.get(where={"index_owner": repository}, include=[])["ids"] == []
    embedder.embed_and_store(replacement, repo_name="project")
    assert set(visible()) == {doc.page_content for doc in replacement}
    assert store.get(where={"repository": repository}, include=[])["ids"] == []
    assert store.get(where={"repository": other}, include=["documents"])["documents"] == ["unrelated"]


def test_loader_indexes_extensionless_readme():
    def populate(url, directory, depth):
        (Path(directory) / "README").write_text("Hello World!")
        return Mock(**{"head.commit.hexsha": "abc123"})

    with patch("app.ingest.loader.Repo.clone_from", side_effect=populate):
        docs = GitRepoLoader("https://github.com/example/hello").load_all()
    assert any(doc.page_content == "Hello World!" and doc.metadata["type"] == "documentation"
               for doc in docs)
