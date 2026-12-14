<div align="center">

# 🚀 RepoPilot
### A codebase assistant with source citations

[![Python](https://img.shields.io/badge/Python-3.12%20%7C%203.13-3776AB?style=for-the-badge&logo=python&logoColor=white)](https://python.org)
[![FastAPI](https://img.shields.io/badge/FastAPI-005571?style=for-the-badge&logo=fastapi)](https://fastapi.tiangolo.com)
[![Next.js](https://img.shields.io/badge/Next.js-16-black?style=for-the-badge&logo=next.js&logoColor=white)](https://nextjs.org)
[![LangGraph](https://img.shields.io/badge/LangGraph-Agentic%20RAG-FF6B6B?style=for-the-badge)](https://langchain-ai.github.io/langgraph/)
[![ChromaDB](https://img.shields.io/badge/ChromaDB-Vector%20Store-orange?style=for-the-badge)](https://trychroma.com)
[![Docker](https://img.shields.io/badge/Docker-Ready-2496ED?style=for-the-badge&logo=docker&logoColor=white)](https://docker.com)

<p align="center">
  <b>RepoPilot</b> indexes public GitHub repositories and answers questions with links to the relevant source files and lines.
</p>

</div>

## Live Demo

Paste the root URL of a public GitHub repository under **Ingest Repository**. Wait for indexing to finish, then ask a question. To try the pre-indexed example, select **RepoPilot** under **Quick Try**. Demo indexing and questions share a 12-request hourly limit per server process. [Open the RepoPilot demo](https://frontend-production-d7591365.up.railway.app/)

---

## Evaluate answer quality

Run the evaluation from `backend/`. It defaults to three questions to conserve the public demo’s shared quota.

```sh
python -m app.eval.run_demo_eval https://frontend-production-d7591365.up.railway.app --mode balanced
```

Use `--limit 10` for the full set, and run Fast and Balanced separately on the same indexed commit. Each JSON line records the answer, citations, time to the first streamed text, total response time, and whether the response was cached. The first-token time is empty for cached responses that arrive as a final event. The citation check looks for an expected file at the pinned commit. Review the cited lines and compare the answer to the expected result, especially for questions about features the repository lacks.

## 🌟 Key Highlights & Engineering Innovations

- 🧠 **Cyclic State Machine (LangGraph)**: Multi-node agentic workflow featuring query classification, batch document grading, dynamic web search fallbacks, and automated hallucination self-correction loops.
- **Configurable chat models** — Use Gemini, Groq or a local OpenAI-compatible server. See [deployment instructions](DEPLOY.md) for provider selection and optional fallback.
- 🔍 **Code-Aware Hierarchical Ingestion**: Clones Git repositories, profiles full tree hierarchies (`_REPO_ARCHITECTURE.md`), and splits code along structural boundaries (Python, TypeScript, Markdown, configs) with rich source and line metadata.
- 🛡️ **Grounded Hallucination Guardrails**: Evaluates generated answers against source vectors; automatically re-prompts if any claims lack supporting context.
- 📊 **Real-Time System Diagnostics**: Live health status monitoring for API keys, vector store chunk counts, and model latencies with a pulsing UI indicator.
- 🎨 **Glassmorphic Monochromatic UI**: Modern Next.js interface with dark mode, markdown code rendering, file citation badges, and interactive status modal.

---

## LangGraph Workflow

The self-hosted JSON endpoint can use this workflow. The live demo uses the streaming endpoint with Fast and Balanced modes.

```mermaid
graph TD
    User([👤 User Prompt]) --> Router[🧭 1. Router Node]
    
    Router -->|Out of Scope| Guardrail[🛡️ Guardrail Node]
    Router -->|Repo Specific| Retriever[🔍 2. Vector Retriever]
    
    Retriever --> Grader[⚖️ 3. Code-Aware Batch Grader]
    
    Grader -->|Relevant Docs Found| Generator[⚙️ 4. LLM Generator]
    Grader -->|Context Deficient| WebSearch[🌐 5. Tavily Search Fallback]
    WebSearch --> Generator
    
    Generator --> HallucinationChecker[🔬 6. Hallucination Checker]
    
    HallucinationChecker -->|Grounded / Passed| Response([✅ Final Output with Citations & Score])
    HallucinationChecker -->|Hallucination Detected & Retries < Max| Generator
    Guardrail --> Response
```

---

## 📁 Repository Structure

```text
RepoPilot/
├── backend/
│   ├── app/
│   │   ├── agent/                 # LangGraph Agent Core
│   │   │   ├── nodes/             # Router, Retriever, Grader, Generator, Checker
│   │   │   ├── graph.py           # Compiled StateGraph workflow
│   │   │   ├── state.py           # TypedDict GraphState definition
│   │   │   ├── edges.py           # Conditional routing logic
│   │   │   └── llm.py             # Resilient LLM factory & SSL handling
│   │   ├── ingest/                # Repository Ingestion Engine
│   │   │   ├── loader.py          # Git cloner & AST architecture profiler
│   │   │   ├── chunker.py         # Code-aware recursive text splitter
│   │   │   └── embedder.py        # ChromaDB vector store & local embeddings
│   │   ├── api.py                 # FastAPI server & endpoints
│   │   └── config.py              # Centralized environment settings
│   ├── tests/                     # Pytest suite (agent routing, API, chunker)
│   ├── requirements.txt           # Python dependencies
│   └── Dockerfile                 # Backend container definition
│
├── frontend/
│   ├── src/
│   │   ├── app/                   # Next.js 16 App Router
│   │   └── components/            # Sidebar, Chat, ApiStatusModal
│   ├── package.json               # Frontend dependencies
│   └── Dockerfile                 # Frontend container definition
│
├── docker-compose.yml             # Full-stack Docker orchestration
├── .env.example                   # Environment configuration template
└── README.md                      # Documentation
```

---

## 🚀 Quickstart Guide

### Option A: One-Click Docker Compose (Recommended)

See the [step-by-step deployment guide](DEPLOY.md) for API keys, health checks and private server access.

```bash
# 1. Clone repository
git clone https://github.com/Akashstudy/RepoPilot-.git
cd RepoPilot-

# 2. Configure environment
cp .env.example .env
# Set GEMINI_API_KEY or GROQ_API_KEY in .env. TAVILY_API_KEY is optional.

# 3. Launch full stack
docker compose up --build
```
Open **`http://localhost:3000`** in your browser.

---

### Option B: Local Manual Setup

Use Python 3.12 and Node 24. Start each terminal in the repository root. For manual setup, copy .env.example to backend/.env and set the provider key there. Keep existing environment files private.

#### 1. Backend (FastAPI)
```bash
cd backend
python3 -m venv venv
source venv/bin/activate
python -m pip install -r requirements-api.txt pytest pytest-asyncio
export USE_CHROMA_MINILM=1

# Start backend server
uvicorn app.api:app --host 0.0.0.0 --port 8000 --reload
```

#### 2. Frontend (Next.js)
```bash
cd frontend
npm ci
npm run dev -- -p 3000
```

---

## 🧪 Running Automated Tests

```bash
cd backend
source venv/bin/activate
USE_CHROMA_MINILM=1 python -m pytest -q

# From the repository root
cd ..
node --test frontend/test-api.mjs
```

---

## 🔌 API Reference

| Endpoint | Method | Description |
| :--- | :---: | :--- |
| `/health` | `GET` | Basic backend health check |
| `/api/status` | `GET` | Model configuration and vector store health |
| `/ask` | `POST` | Execute agentic workflow and return structured answer with citations |
| `/ask/stream` | `POST` | Real-time Server-Sent Events (SSE) token and step streaming |
| `/ingest` | `POST` | Clone, profile, chunk, and index a GitHub repository URL into ChromaDB |

---

## 📄 License
MIT License. Built with ❤️ for developers and AI engineers.
