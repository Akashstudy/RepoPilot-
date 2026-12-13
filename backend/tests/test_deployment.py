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
