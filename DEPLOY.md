# Run RepoPilot with Docker Compose

This setup runs on a laptop or a private Linux server. Only the frontend listens on the host, at 127.0.0.1 on port 3000. FastAPI stays on the Compose network. Neither a browser extension nor a hosting plugin is required.

## 1. Get the project

Install Git and Docker with Compose v2. In a terminal run

```sh
git clone -b feat/gemini https://github.com/Akashstudy/RepoPilot-.git
cd RepoPilot-
cp .env.example .env
```

Skip the copy if you already have a working .env file.

## 2. Configure the backend

Set GEMINI_API_KEY in the root .env file using [Google AI Studio](https://aistudio.google.com/apikey). Confirm the project is on the free tier and check its model quotas. GEMINI_MODEL handles answers and verification. GEMINI_FAST_MODEL handles routing and grading. Change these IDs if needed for your project.

LLM_PROVIDER=auto prefers Gemini when configured and otherwise uses GROQ_API_KEY from [Groq](https://console.groq.com/keys). You can explicitly choose gemini or groq. Questions and retrieved code go to your selected provider. ENABLE_GROQ_FALLBACK=true also allows sending them to Groq after Gemini connection failures, rate limits or server errors if both keys are set. Leave this off to limit access to one provider. TAVILY_API_KEY optionally enables web search and sends queries to Tavily.

For local inference, set LLM_PROVIDER=local, LOCAL_CHAT_MODEL and LOCAL_CHAT_URL to match a running OpenAI-compatible server accessible from the backend. The default URL is http://127.0.0.1:8111/v1 inside the backend's own network namespace.

Keep EMBEDDING_PROVIDER=local and CHROMA_PERSIST_DIR=./chroma_db. Docker uses Chroma's CPU version of all-MiniLM-L6-v2. It downloads the model on first use. Leave NEXT_PUBLIC_API_URL unset so the browser uses /backend. Never put keys in NEXT_PUBLIC variables or Git.

## 3. Start and check both services

```sh
docker compose config --quiet
docker compose up --build -d
docker compose ps
curl -fsS http://127.0.0.1:3000/backend/health
curl -fsS http://127.0.0.1:3000/backend/api/status
```

Health checks whether FastAPI is running. Status checks the vector database and model configuration without consuming model quota. Ask a question to verify authentication and quota.

## 4. Try a repository

Open http://localhost:3000 on the Docker host. Paste https://github.com/Akashstudy/RepoPilot- and click **Analyze & Index Codebase**. Wait until indexing finishes, then ask “What does the router do?” and check the cited files.

For a private server, run `ssh -L 3000:127.0.0.1:3000 user@server` on your computer using your actual SSH destination. Keep that terminal open and use the same localhost link. Keep the app private until you have access controls, usage limits and isolation for repository data. Public access could consume your API quota.

## 5. Troubleshoot and stop

- For startup failures run `docker compose logs --tail 80 backend frontend`.
- After changing .env run `docker compose up -d --build`. Frontend routes are set at build time. Outside Docker, set BACKEND_URL to the internal FastAPI address before building if it differs from http://127.0.0.1:8000.
- Run `docker compose down` to stop both services. The index stays in backend/chroma_db on the host.

## Developer checks

With Node 24, run `node --test frontend/test-api.mjs` from the repository root with NEXT_PUBLIC_API_URL unset. For backend tests, use Python 3.12 in a virtual environment.

```sh
cd backend
python -m pip install -r requirements-api.txt pytest pytest-asyncio
USE_CHROMA_MINILM=1 python -m pytest -q
```

The container build uses the Next.js standalone server and packages the FastAPI runtime separately. Evaluation and event pipeline dependencies remain in backend/requirements.txt. For a network with a private certificate authority, both Dockerfiles accept an optional BuildKit secret named ca containing the trusted PEM bundle for package downloads.

## Answer modes and index migration

Re-index each repository after upgrading. New indexes include the full repository URL and the checked-out commit. Existing name-only indexes cannot safely distinguish two owners with the same repository name. To pick up future commits, ingest the repository again.

The browser defaults to Balanced. Both POST endpoints accept a mode. Fast streams a short answer without a verification call. Balanced uses the lightweight model to draft and check the answer. Deep retrieves more context and uses the larger model for generation. These modes use indexed repository evidence only. Clients that omit mode retain the original LangGraph workflow, including optional web search.

The streaming endpoint sends status, token and done events. Treat tokens as a provisional draft. Only the final done event contains the accepted answer and source links. An error or interrupted stream invalidates the draft. The verified flag records a model check, which can still miss errors. Fast returns null for this field.

Hybrid retrieval combines embedding matches and BM25 over up to 3,000 chunks, with filename boosts. A per-process cache holds up to 128 successful answers for ten minutes. Each lookup still retrieves evidence and checks the revision, context, provider, models, mode and conversation history. Failed checks are never cached. Restarts clear the cache.
