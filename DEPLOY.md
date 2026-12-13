# Run RepoPilot with Docker Compose

This setup runs on a laptop or a private Linux server. Only the frontend listens on the host, at 127.0.0.1 on port 3000. FastAPI stays on the Compose network. Neither a browser extension nor a hosting plugin is required.

## 1. Get the project

Install Git and Docker with Compose v2. In a terminal run

```sh
git clone -b deploy/backend-connection https://github.com/Akashstudy/RepoPilot-.git
cd RepoPilot-
cp .env.example .env
```

Skip the copy if you already have a working .env file.

## 2. Configure the backend

Edit the root .env file locally. Use a [Groq API key](https://console.groq.com/keys) for chat. Add a [Tavily key](https://app.tavily.com/) for the optional web search fallback or leave TAVILY_API_KEY empty. Questions and retrieved snippets may be sent to Groq. Web searches send the query to Tavily.

Keep EMBEDDING_PROVIDER=local and CHROMA_PERSIST_DIR=./chroma_db. Docker uses Chroma's CPU version of all-MiniLM-L6-v2. It downloads the model on first use. Leave NEXT_PUBLIC_API_URL unset so the browser uses /backend. Never put keys in NEXT_PUBLIC variables or Git.

## 3. Start and check both services

```sh
docker compose config --quiet
docker compose up --build -d
docker compose ps
curl -fsS http://127.0.0.1:3000/backend/health
curl -fsS http://127.0.0.1:3000/backend/api/status
```

Health checks whether FastAPI is running. Status checks the vector database and makes a small Groq request if a key is set. A healthy backend can still report a missing or invalid key.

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
