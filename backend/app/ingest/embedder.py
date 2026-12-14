"""
Chroma vector store setup — embeds, indexes, and stores codebase chunks with collection management.
"""

import os
import logging
from threading import Lock
from uuid import uuid4
from typing import List, Optional, Dict, Any
from langchain_core.documents import Document
from langchain_core.embeddings import Embeddings
from langchain_chroma import Chroma

from app.config import settings
from app.ingest.index_scope import active_index, publication_lock, publish_index

logger = logging.getLogger(__name__)


class ChromaMiniLMEmbeddings(Embeddings):
    """Use Chroma's CPU MiniLM runtime in the smaller Docker image."""

    def __init__(self):
        from chromadb.utils.embedding_functions import DefaultEmbeddingFunction

        self.model = DefaultEmbeddingFunction()

    def embed_documents(self, texts: List[str]) -> List[List[float]]:
        return [vector.tolist() for vector in self.model(texts)]

    def embed_query(self, text: str) -> List[float]:
        return self.embed_documents([text])[0]


class LocalSentenceTransformerEmbeddings(Embeddings):
    """
    Direct, robust local sentence-transformers embeddings implementing
    LangChain's Embeddings interface. Completely free, fast, and offline.
    """

    def __init__(self, model_name: str = "all-MiniLM-L6-v2", device: str = "cpu"):
        from sentence_transformers import SentenceTransformer

        self.model_name = model_name
        self.device = device
        self.model = SentenceTransformer(model_name, device=device)

    def embed_documents(self, texts: List[str]) -> List[List[float]]:
        """Embed search/document chunks."""
        embeddings = self.model.encode(texts, normalize_embeddings=True)
        return embeddings.tolist()

    def embed_query(self, text: str) -> List[float]:
        """Embed a single user query."""
        embedding = self.model.encode(text, normalize_embeddings=True)
        return embedding.tolist()


_embedding_instance = None
_vector_store_instance = None


def get_embedding_function():
    """Get or reuse the embedding function based on settings."""
    global _embedding_instance
    if _embedding_instance is not None:
        return _embedding_instance

    if settings.embedding_provider == "openai" and settings.openai_api_key:
        from langchain_openai import OpenAIEmbeddings

        _embedding_instance = OpenAIEmbeddings(
            model="text-embedding-3-small",
            openai_api_key=settings.openai_api_key,
        )
    elif os.getenv("USE_CHROMA_MINILM") == "1":
        if settings.local_embedding_model != "all-MiniLM-L6-v2":
            raise ValueError("Docker MiniLM requires all-MiniLM-L6-v2")
        _embedding_instance = ChromaMiniLMEmbeddings()
    else:
        # Direct local sentence-transformers (free, offline, no API key required)
        _embedding_instance = LocalSentenceTransformerEmbeddings(
            model_name=settings.local_embedding_model,
            device="cpu",
        )
    return _embedding_instance


def get_vector_store() -> Chroma:
    """Get or reuse the Chroma vector store instance."""
    global _vector_store_instance
    if _vector_store_instance is not None:
        return _vector_store_instance

    embedding_fn = get_embedding_function()
    os.makedirs(settings.chroma_persist_dir, exist_ok=True)
    _vector_store_instance = Chroma(
        collection_name=settings.chroma_collection_name,
        embedding_function=embedding_fn,
        persist_directory=settings.chroma_persist_dir,
    )
    return _vector_store_instance


def get_vector_store_stats() -> Dict[str, Any]:
    """Retrieve statistics about the indexed collections in Chroma DB."""
    try:
        store = get_vector_store()
        count = store._collection.count()
        return {
            "collection_name": settings.chroma_collection_name,
            "total_chunks": count,
            "persist_dir": settings.chroma_persist_dir,
            "status": "ready",
        }
    except Exception as e:
        logger.warning(f"Error getting vector store stats: {e}")
        return {
            "collection_name": settings.chroma_collection_name,
            "total_chunks": 0,
            "persist_dir": settings.chroma_persist_dir,
            "status": "error",
            "error": str(e),
        }


_index_writer = Lock()


def embed_and_store(chunks: List[Document], repo_name: Optional[str] = None) -> Chroma:
    """Build an invisible replacement, then publish it after all batches succeed."""
    vector_store = get_vector_store()
    repository = chunks[0].metadata.get("repository") if chunks and repo_name else None
    index = f"index:{uuid4().hex}" if repository else None
    if index:
        chunks = [
            Document(page_content=doc.page_content, metadata={
                **doc.metadata, "repository": index, "index_owner": repository,
            })
            for doc in chunks
        ]

    with _index_writer:
        try:
            batch_size = 100
            for start in range(0, len(chunks), batch_size):
                vector_store.add_documents(chunks[start : start + batch_size])
            if index:
                with publication_lock:
                    previous = active_index(repository)
                    publish_index(repository, index)
        except Exception:
            if index:
                try:
                    vector_store.delete(where={"repository": index})
                except Exception:
                    logger.exception("Could not clean up an unpublished index")
            raise

        if index:
            with publication_lock:
                try:
                    if previous == repository:
                        vector_store.delete(where={"repository": repository})
                    vector_store.delete(where={"$and": [
                        {"index_owner": repository}, {"repository": {"$ne": index}},
                    ]})
                except Exception:
                    logger.exception("New index is active, but obsolete vectors could not be removed")

    logger.info("Indexed %s chunks in Chroma", len(chunks))
    return vector_store


def ingest_git_repo(repo_url: str) -> Chroma:
    """
    Full ingestion pipeline for a git repository:
    clone → analyze architecture → load code & docs → chunk → embed → store.
    """
    from app.ingest.loader import GitRepoLoader
    from app.ingest.chunker import chunk_documents

    loader = GitRepoLoader(repo_url=repo_url)
    documents = loader.load_all()

    if not documents:
        raise ValueError(
            f"No valid source or documentation files could be loaded from {repo_url}. "
            "Please ensure the URL is a valid, public Git repository."
        )

    chunks = chunk_documents(documents)
    vector_store = embed_and_store(chunks, repo_name=loader.repo_name)
    return vector_store
