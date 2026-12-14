"""
FastAPI server — the HTTP interface to the RepoPilot agent.

Endpoints:
  GET  /health       — Basic health check
  GET  /api/status   — Local configuration and vector store status
  POST /ask          — Ask a question about the repository (JSON response)
  POST /ask/stream   — Ask a question with Server-Sent Events (SSE streaming)
  POST /ingest       — Ingest a GitHub repository into the vector store
"""

import time
import re
import logging
import uuid
import asyncio
import json
from collections import deque
from threading import Lock
from contextlib import asynccontextmanager
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from typing import Literal, Optional, Dict, Any, List

from app.config import settings
from app.agent.llm import provider, model_name, configuration_error
from app.agent.answers import events
from app.agent.graph import get_agent
from app.agent.state import GraphState
from app.ingest.embedder import ingest_git_repo, get_vector_store, get_vector_store_stats
from app.ingest.index_scope import repository_scope
from app.ingest.loader import RepositoryCloneError, validate_git_repo_url

# ── Logging ──────────────────────────────────────────────
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger(__name__)


demo_requests = deque()
demo_requests_lock = Lock()


def validate_target(url: str) -> str:
    url = validate_git_repo_url(url)
    if settings.demo_repository and not re.fullmatch(
        r"https://github[.]com/[A-Za-z0-9-]+/(?![.]+$)[A-Za-z0-9_.-]+", url, re.I | re.ASCII
    ):
        raise ValueError("Paste a public GitHub repository URL such as https://github.com/owner/repo.")
    return url


def enforce_demo_limit():
    now = time.monotonic()
    with demo_requests_lock:
        while demo_requests and now - demo_requests[0] >= 3600:
            demo_requests.popleft()
        if len(demo_requests) >= 12:
            raise HTTPException(status_code=429, detail="The demo has reached its hourly request limit.")
        demo_requests.append(now)


def indexed_chunks(repo, store=None, limit=None):
    with repository_scope(repo) as scope:
        store = get_vector_store() if store is None else store
        kwargs = {"limit": limit} if limit is not None else {}
        return len(store.get(where=scope, include=[], **kwargs)["ids"])


def seed_demo_repository():
    repo = settings.demo_repository
    if not indexed_chunks(repo, limit=1):
        ingest_git_repo(repo)


# ── Lifespan ─────────────────────────────────────────────
@asynccontextmanager
async def lifespan(app: FastAPI):
    """Startup / shutdown lifecycle."""
    logger.info("RepoPilot backend starting up...")
    logger.info(f"LLM model: {model_name()}")
    logger.info(f"Embedding provider: {settings.embedding_provider}")
    if settings.demo_repository:
        await asyncio.to_thread(seed_demo_repository)
    yield
    logger.info("RepoPilot backend shutting down...")


# ── App ──────────────────────────────────────────────────
app = FastAPI(
    title="RepoPilot Backend",
    description="Agentic RAG codebase assistant for GitHub repositories",
    version="0.2.0",
    lifespan=lifespan,
)

cors_origins = [o.strip() for o in settings.cors_origins.split(",") if o.strip()] if settings.cors_origins != "*" else ["*"]

app.add_middleware(
    CORSMiddleware,
    allow_origins=cors_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


# ── Request / Response Models ────────────────────────────
class AskRequest(BaseModel):
    mode: Optional[Literal["fast", "balanced", "deep"]] = None
    question: str = Field(..., min_length=1, pattern=r"\S", description="The question to ask")
    repo_url: str = Field(..., description="The repository URL to query against")
    session_id: Optional[str] = Field(
        default=None, description="Session ID (auto-generated if not provided)"
    )
    history: Optional[List[Dict[str, Any]]] = Field(
        default_factory=list, description="Prior conversation message turns for context continuity"
    )


class Citation(BaseModel):
    source: str
    url: str
    type: str
    lines: Optional[int] = 0


class AskResponse(BaseModel):
    answer: str
    citations: List[Citation]
    confidence: Optional[float] = None
    verified: Optional[bool] = None
    cached: bool = False
    session_id: str


class IngestRequest(BaseModel):
    repo_url: str = Field(
        ...,
        description="The full Git clone URL (e.g., https://github.com/owner/repo.git)",
    )


class IngestResponse(BaseModel):
    message: str
    repo: str
    chunks_stored: int
    reused_index: bool = False


# ── Endpoints ────────────────────────────────────────────
@app.get("/health")
async def health():
    """Basic health check endpoint."""
    return {"status": "healthy"}


@app.get("/api/status")
async def api_status():
    """Read configuration and vector storage without using AI quota."""
    start_time = time.time()
    error = configuration_error()
    llm_status = {"configured": error is None, "error": error}
    if settings.demo_repository:
        if error:
            llm_status["error"] = "The demo model is unavailable."
    else:
        llm_status["provider"] = {"gemini": "Gemini", "groq": "Groq", "local": "Local"}[provider()]
        llm_status["model"] = model_name()

    # 2. Test Chroma Vector Store
    vector_stats = get_vector_store_stats()

    # 3. Check Embeddings
    embedding_status = {
        "provider": settings.embedding_provider,
        "model": settings.local_embedding_model if settings.embedding_provider == "local" else "text-embedding-3-small",
        "ready": True,
    }

    # 4. Check Tavily
    tavily_status = {
        "configured": bool(settings.tavily_api_key),
        "status": "ready" if settings.tavily_api_key else "not_configured",
    }

    total_latency = round((time.time() - start_time) * 1000, 1)
    is_connected = vector_stats.get("status") == "ready"

    return {
        "connected": is_connected,
        "status": "error" if not is_connected else "degraded" if error else "connected",
        "checked_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "total_latency_ms": total_latency,
        "llm": llm_status,
        "vector_store": vector_stats,
        "embeddings": embedding_status,
        "tavily": tavily_status,
    }


@app.post("/ingest", response_model=IngestResponse)
async def ingest(request: IngestRequest):
    """
    Ingest a git repository by cloning, analyzing codebase architecture,
    chunking source files, and indexing vectors in Chroma DB.
    """
    try:
        validated_url = validate_target(request.repo_url)
    except ValueError as val_err:
        raise HTTPException(status_code=400, detail=str(val_err))

    if settings.demo_repository:
        enforce_demo_limit()

    try:
        logger.info(f"Starting deep codebase ingestion for repo URL {validated_url}...")
        
        vector_store = await asyncio.to_thread(ingest_git_repo, validated_url)
        count = await asyncio.to_thread(indexed_chunks, validated_url, vector_store)
        return IngestResponse(
            message=f"Successfully analyzed and indexed {validated_url}",
            repo=validated_url,
            chunks_stored=count,
        )
    except RepositoryCloneError as error:
        logger.warning("Repository download failed", exc_info=True)
        count = await asyncio.to_thread(indexed_chunks, validated_url)
        if count:
            return IngestResponse(message="Repository download failed. Using the saved index.",
                                  repo=validated_url, chunks_stored=count, reused_index=True)
        raise HTTPException(status_code=502, detail=(
            "Could not download this repository. Check that it is public and that GitHub is reachable. "
            "This repository has no saved index."
        )) from error
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Ingestion failed: {e}", exc_info=True)
        if settings.demo_repository:
            raise HTTPException(status_code=500, detail="Unable to index this repository.") from e
        raise HTTPException(status_code=500, detail=f"Ingestion failed: {str(e)}")


def prepare(request):
    try:
        request.repo_url = validate_target(request.repo_url)
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error)) from error
    if error := configuration_error():
        raise HTTPException(status_code=503, detail="The demo model is unavailable." if settings.demo_repository else error)
    if settings.demo_repository:
        if len(request.question) > 1000:
            raise HTTPException(status_code=422, detail="Keep demo questions under 1,000 characters.")
        enforce_demo_limit()
        request.mode = "fast" if request.mode == "fast" else "balanced"
    return request.session_id or str(uuid.uuid4())


def answer_events(request, session_id):
    try:
        # Preserve the original LangGraph contract for clients that omit mode.
        if request.mode is None:
            state: GraphState = {
                "question": request.question.strip(), "repo_url": request.repo_url,
                "chat_history": request.history or [], "session_id": session_id,
                "documents": [], "generation": "", "web_search_needed": False,
                "confidence_score": 0.0, "citations": [], "trace_events": [],
                "retry_count": 0, "route_decision": "",
            }
            for update in get_agent().stream(state, stream_mode="updates"):
                for node, data in update.items():
                    state.update(data)
                    yield {"type": "node_update", "node": node,
                           "data": {k: v for k, v in data.items() if k != "documents"}}
            yield {"type": "done", "session_id": session_id, "answer": state["generation"],
                   "citations": state["citations"], "confidence": state["confidence_score"]}
            return
        for event in events(request):
            if event["type"] == "done":
                event = {**event, "session_id": session_id}
            yield event
    except Exception as error:
        logger.error("Answer failed (%s)", type(error).__name__)
        status = getattr(error, "status_code", None)
        if status in (500, 502, 503, 504):
            message = f"The model service is temporarily unavailable (HTTP {status}). Try again shortly."
        elif status == 429:
            message = "The model provider reached a rate or quota limit. Wait before retrying."
        elif status in (401, 403):
            message = (
                "The demo model is unavailable."
                if settings.demo_repository
                else "The provider denied access. Check your backend API key and model permissions."
            )
        else:
            message = "The answer was interrupted. Try again or check the backend logs."
        yield {"type": "error", "message": message}


@app.post("/ask", response_model=AskResponse)
def ask(request: AskRequest):
    for event in answer_events(request, prepare(request)):
        if event["type"] == "done":
            return AskResponse(**event)
        if event["type"] == "error":
            raise HTTPException(status_code=502, detail=event["message"])


@app.post("/ask/stream")
def ask_stream(request: AskRequest):
    session_id = prepare(request)

    def stream():
        for event in answer_events(request, session_id):
            yield f"data: {json.dumps(event, default=str)}\n\n"

    return StreamingResponse(stream(), media_type="text/event-stream", headers={
        "Cache-Control": "no-store, no-transform", "X-Accel-Buffering": "no",
        "X-Session-ID": session_id,
    })
