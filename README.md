# Amy Team Chatbot

> Your tactical and regulatory companion.

Amy is an internal RAG-powered Assistant Coach for Amnesia Esports. It connects to the team's live documents (tournament rules, patch notes, tactical playbooks) and provides accurate, cited answers to help players and coaching staff prepare for competitive play.

Built with **FastAPI**, **LlamaIndex**, **React (Vite)**, and **Google Gemini**.

![Amy Chat Interface](docs/assets/app_screenshot.png)

---

## Table of Contents

- [Features](#features)
- [Technology Stack](#technology-stack)
- [Local Development](#local-development)
- [Running with Docker](#running-with-docker)
- [Google Cloud Run Deployment](#google-cloud-run-deployment)
- [Project Structure](#project-structure)
- [Code Quality](#code-quality)

---

## Features

- **Retrieval-Augmented Generation (RAG)** — Answers questions based strictly on the team's internal documents stored in a persistent vector database.
- **Source Citations** — Every answer includes exact references to the source files, making it easy to verify information.
- **Conversation Memory** - Follow-up questions work: the last exchanges of the chat are sent with each question, and the server keeps no conversation.
- **Web & Deep Search Grounding** — Integrated UI toggles for live Google Search grounding and Deep Search (`top_k=15`) for extensive research.
- **Esports-Tuned System Prompt** — The assistant is configured to behave as a professional esports coach: precise, direct, and scoped exclusively to the gaming domain.
- **Read Aloud** — Any answer can be played as speech with ElevenLabs text-to-speech. Markdown is stripped before synthesis, and repeated answers are served from an in-memory cache. Optional: the button appears only when the backend has it enabled.
- **Premium User Interface** — A modern, highly polished React frontend built with Tailwind CSS, shadcn/ui, and fluid micro-interactions designed to flagship standards.

---

## Technology Stack

| Layer            | Technology                                                        |
|------------------|-------------------------------------------------------------------|
| Backend API      | FastAPI (Python 3.14), dependencies managed with uv               |
| Frontend         | React 19, Vite, Tailwind CSS, shadcn/ui                           |
| LLM              | Google Gemini 3.5 Flash Lite (via `google-genai` SDK)             |
| Embeddings       | Google `gemini-embedding-2`                                       |
| Web Grounding    | Native Google Search Grounding (`types.GoogleSearch`)             |
| Vector Database  | ChromaDB (persistent local storage)                               |
| Orchestration    | LlamaIndex                                                        |
| Text-to-Speech   | ElevenLabs (optional, via the `elevenlabs` SDK)                   |

---

## Local Development

### Prerequisites

- **[uv](https://docs.astral.sh/uv/)** (it installs Python 3.14, the version pinned in `backend/.python-version`, if you don't have it), or **Docker** to run the backend in a container instead (see [Backend in Docker](#backend-in-docker))
- **Node.js 22** (for the frontend)
- A Google AI Studio API Key — [get one here](https://aistudio.google.com/app/apikey)

### 1. Setup Backend Environment

```bash
# Clone the repository
git clone https://github.com/Hevial/Amy-Team-Chatbot.git
cd Amy-Team-Chatbot/backend

# Create .venv and install the exact versions pinned in uv.lock, dev tools included
uv sync
```

Prefix backend commands with `uv run` (for example `uv run pytest`) to run them in that environment, or activate `.venv` yourself. To add or upgrade a dependency, use `uv add <package>` or `uv lock --upgrade-package <package>`, and commit the updated `uv.lock`.

### 2. Configure Settings

From `backend/`, copy the example environment file and insert your API key:

```bash
cp .env.example .env
```

Open `backend/.env` and set `GOOGLE_API_KEY` to the value you obtained from Google AI Studio.

Read aloud is optional. To turn it on, also set `ENABLE_TTS=true` and `ELEVENLABS_API_KEY` ([create a key here](https://elevenlabs.io/app/settings/api-keys)). Without them the app works the same and hides the button. The voice, model and length limit can be changed too: see `backend/.env.example`.

### 3. Ingest Documents

The `backend/data/samples/` directory ships with sample rulebooks and patch notes. To generate embeddings and store them in ChromaDB, run from `backend/`:

```bash
uv run python -m scripts.ingest
```

### 4. Start the Application

Start the backend and frontend in two separate terminal windows.

**Terminal 1: FastAPI Backend**
```bash
# From backend/
uv run uvicorn app.main:app --reload --port 8080
```
- API Docs: `http://localhost:8080/docs`

**Terminal 2: React Frontend**
```bash
cd frontend
npm ci
npm run dev
```
- Web App: `http://localhost:5173` (or the port specified by Vite)
- The Vite dev server proxies the API routes to `http://localhost:8080` (see `frontend/vite.config.ts`), so the app talks to a single origin, as in production.

### Backend in Docker

If Python can't run natively on your machine, run the backend in a container instead of steps 1, 3 and Terminal 1. It installs the dev tools too and reloads on every change. You still need `backend/.env` from step 2.

```bash
# From the repository root: build, start, and sync code changes into the container
docker compose -f docker-compose.dev.yml watch

# In another terminal, once: build the vector index (it is kept in a Docker volume)
docker compose -f docker-compose.dev.yml exec backend python -m scripts.ingest

# Tests run inside the container
docker compose -f docker-compose.dev.yml exec backend pytest
```

Then start the frontend as in Terminal 2. Change dependencies on the host (`uv add <package>` in `backend/`): the container rebuilds when `pyproject.toml` or `uv.lock` changes.

Ruff is a standalone program, so lint and format on the host, from `backend/`. Code changes flow one way, from your machine into the container, so commands that rewrite files must not run inside it:

```bash
uv run ruff check --fix .
uv run ruff format .
```

---

## Running with Docker

This project uses a **Unified Container Architecture** (Multi-stage build). The React frontend is compiled into static files and served directly by the FastAPI backend. This is the optimal architecture for production deployments.

```bash
# Ensure backend/.env exists with the GOOGLE_API_KEY set
docker-compose up --build
```

| Service          | URL                                       |
|------------------|-------------------------------------------|
| Web App & API    | [http://localhost:8080](http://localhost:8080)   |
| API Docs         | [http://localhost:8080/docs](http://localhost:8080/docs) |

> **Note:** Docker copies the source code into the image at build time. For rapid iteration during development, use the setup in [Local Development](#local-development) instead.

---

## Google Cloud Run Deployment

This project is optimized for deployment on **Google Cloud Run** as a scalable, serverless container, leveraging **Google Cloud Build** for the CI/CD pipeline.

### Why this architecture?
This project implements a **Multi-stage Dockerfile**:
1. **Frontend Builder**: Uses Node.js to compile the React/Vite app into highly optimized static files.
2. **Backend Builder**: Uses Python to install all dependencies securely.
3. **Unified Runtime**: A lightweight Python image that bundles FastAPI and the compiled React app. FastAPI serves the frontend on the root `/` path, acting as a single, stateless deployable unit. 

This ensures Cloud Run only needs to manage and scale **one container** per instance, listening on `$PORT`.

### Prerequisites

- A Google Cloud project with billing enabled.
- The Cloud Build, Cloud Run, Artifact Registry and Secret Manager APIs enabled.
- The service account that runs the builds needs these roles: Artifact Registry Writer, Cloud Run Admin, Service Account User and Secret Manager Secret Accessor.
- The Cloud Run service's runtime service account needs Secret Manager Secret Accessor on the `google_api_key` and `elevenlabs_api_key` secrets, mounted as `GOOGLE_API_KEY` and `ELEVENLABS_API_KEY`.

### CI/CD Deployment

This project uses `cloudbuild.yaml` to define a Continuous Deployment pipeline directly from GitHub.

1. Open `cloudbuild.yaml` and set the `substitutions` block at the bottom to your Artifact Registry repository name, Cloud Run service name and region.
2. Create a Docker repository in Artifact Registry, with the name and region you set in step 1.
3. Store your Google AI Studio API key in **Secret Manager** as `google_api_key`, and your ElevenLabs API key as `elevenlabs_api_key`. `cloudbuild.yaml` turns read aloud on and mounts both secrets, so the deploy fails if either is missing. To deploy without voice, remove `ENABLE_TTS=true` and the `ELEVENLABS_API_KEY` mapping from it.
4. In the GCP Console, go to **Cloud Run** -> **Create Service**, select **Continuously deploy from a repository**, connect your GitHub repo, and choose **Cloud Build (cloudbuild.yaml)** as the build type.
5. Remove the substitution variables the console adds to the generated trigger: `cloudbuild.yaml` is the single source of truth for them.

Every merge into `main` will now automatically trigger Cloud Build, compile the multi-stage Dockerfile, and update the Cloud Run service with zero downtime.

---

## Project Structure

```text
Amy-Team-Chatbot/
├── backend/
│   ├── app/
│   │   ├── config.py          Pydantic settings
│   │   ├── engine.py          Hybrid RAG engine (ChromaDB + Google Search)
│   │   ├── main.py            FastAPI application
│   │   ├── models.py          Pydantic schemas
│   │   └── tts.py             ElevenLabs text-to-speech service
│   ├── data/samples/          Demo source documents (Valorant rules, patch notes)
│   ├── scripts/ingest.py      Document embedding and ingestion pipeline
│   ├── tests/                 Pytest suite
│   ├── chroma_db/             Local vector database (generated, not tracked)
│   ├── .python-version        Python version (3.14)
│   ├── Dockerfile.dev         Development image (dev tools, auto-reload)
│   ├── pyproject.toml         Dependencies and Ruff/Pyright configuration
│   └── uv.lock                Exact versions of every dependency
├── frontend/                  React UI (Vite + Tailwind + shadcn/ui)
├── docs/                      Documentation assets
├── Dockerfile                 Single image: builds the frontend, serves it with FastAPI
├── cloudbuild.yaml            Cloud Build pipeline (ingest, build, push, deploy)
├── docker-compose.yml         Production-like local run of the full image
└── docker-compose.dev.yml     Backend dev container with auto-reload
```

---

## Code Quality

This project enforces strict engineering standards:

- **Linting and Formatting**: Enforced using [Ruff](https://docs.astral.sh/ruff/) for Python and ESLint/Prettier for TypeScript.
- **Git History**: Follows [Conventional Commits](https://www.conventionalcommits.org/).
- **Type Safety**: Strict Python type hints (Pydantic) and TypeScript interfaces on all boundaries.
