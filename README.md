<div align="center">

# InsightBoard Pro

**Turn CSV files and live APIs into dashboards you can share.**

Upload a dataset and it gets cleaned, profiled and scored for quality in the background. Then build charts, ask questions in plain English, and lay everything out on a drag-and-drop board.

[![CI/CD](https://github.com/Shafak07/Insightboard-pro/actions/workflows/deploy.yml/badge.svg)](https://github.com/Shafak07/Insightboard-pro/actions/workflows/deploy.yml)
![Next.js](https://img.shields.io/badge/Next.js-14-000000?logo=nextdotjs&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-0.111-009688?logo=fastapi&logoColor=white)
![Python](https://img.shields.io/badge/Python-3.11-3776AB?logo=python&logoColor=white)
![TypeScript](https://img.shields.io/badge/TypeScript-5-3178C6?logo=typescript&logoColor=white)
![Supabase](https://img.shields.io/badge/Supabase-auth%20%7C%20db%20%7C%20storage-3FCF8E?logo=supabase&logoColor=white)
![Status](https://img.shields.io/badge/status-early%20development-orange)

[Features](#features) · [How it works](#how-it-works) · [Quick start](#quick-start) · [Configuration](#configuration) · [API](#api) · [Tests](#tests) · [Deployment](#deployment) · [Limitations](#known-limitations)

</div>

---

## Highlights

- **Know your data first.** Every upload gets a quality score out of 100, so you know what you're charting before you chart it.
- **Real answers.** Plain-English questions become read-only SQL that DuckDB runs over every row, not over a sample.
- **Live dashboards.** Point it at a JSON API and the dashboard refreshes itself, with updates pushed over WebSocket.
- **Safe to share.** Public links show only the columns each widget uses, and viewers don't need an account.

## Features

### Datasets
- CSV upload up to **50 MB**, processed in the background with live progress
- Automatic detection of numeric and date columns
- Column statistics, correlations, trend detection and outlier counts
- **Data quality score** out of 100, based on missing values, duplicates, mixed types and outliers
- Export to CSV or Excel

### Charts and dashboards
- Line, area, bar, scatter and heatmap charts, plus metric cards
- Chart data grouped over every row, not just the first page
- Dashboard builder with draggable, resizable chart, metric, table and text widgets
- Export a dashboard to PDF or PNG
- Share links with QR codes and embed code

### AI insights
- Dataset summaries with key findings, anomalies and recommended charts, streamed as they're written
- Short written explanations of a single chart
- **Ask your data:** questions are answered by AI-written, read-only queries over the full dataset, with suggested follow-up questions
- Groq by default (`openai/gpt-oss-120b`), OpenAI (`gpt-4o-mini`) as a fallback

### Live data
- Connect any JSON REST API and refresh it anywhere from every 30 seconds to once a day
- Requests to private or internal network addresses are blocked, including through redirects
- Saved API headers are encrypted
- Built-in Bitcoin price demo that needs no API key

### Accounts and interface
- Email, Google and GitHub sign-in through Supabase
- Light, dark and system themes
- Keyboard first: command palette (`Ctrl/Cmd + K`), save (`Ctrl/Cmd + S`), shortcut help (`?`)

## How it works

```mermaid
flowchart LR
    Browser --> Next[Next.js]
    Next -->|API requests with user token| API[FastAPI]
    Browser <-->|WebSocket| API
    API --> DB[(Supabase Postgres)]
    API -->|queue jobs| Redis[(Redis)]
    Redis --> Worker[Celery worker]
    Worker --> DB
    Worker --> Storage[(Supabase Storage)]
    Worker -->|progress events| Redis
    Redis -->|events| API
    API --> LLM[Groq or OpenAI]
```

1. The browser talks to a Next.js proxy route, which adds the signed-in user's token and forwards the request to FastAPI.
2. An uploaded CSV is saved to a temporary folder and queued for a Celery worker.
3. The worker cleans and profiles the file, stores the result in Supabase and publishes progress through Redis.
4. FastAPI relays those events to the browser over WebSocket, so the progress bar moves in real time.
5. Celery beat refreshes live API connections on their schedule.

## Tech stack

| Layer | Tools |
| --- | --- |
| Frontend | Next.js 14, React 18, TypeScript 5, Tailwind CSS 3, Radix UI, cmdk |
| State and data | Zustand, TanStack Query |
| Charts and layout | Recharts, D3, react-grid-layout |
| Export and sharing | html2canvas, jsPDF, qrcode.react |
| Backend | FastAPI, SQLAlchemy 2 (async), Pydantic 2, Alembic |
| Data processing | Pandas, NumPy, DuckDB |
| Background jobs | Celery, Redis |
| Auth, database, storage | Supabase |
| AI | Groq or OpenAI (OpenAI-compatible API) |
| CI/CD | GitHub Actions, Railway (API), Vercel (frontend) |

## Project structure

```text
.
├── .github/workflows/      CI/CD: checks, then deploy
└── insightboard-pro/
    ├── backend/
    │   ├── api/            REST and WebSocket routes
    │   ├── core/           Config, auth, database, cache, Celery
    │   ├── models/         Database models
    │   ├── schemas/        Request and response schemas
    │   ├── services/       ETL, AI, queries, charts, live data, storage
    │   ├── tasks/          Background jobs
    │   ├── alembic/        Database migrations
    │   └── tests/
    ├── frontend/src/
    │   ├── app/            Pages and API proxy
    │   ├── components/     UI, charts, dashboards, datasets
    │   ├── hooks/
    │   ├── lib/            API clients and utilities
    │   └── store/          Zustand stores
    ├── shared/             Shared TypeScript types
    ├── supabase/           SQL migrations
    └── docker-compose.yml  Redis (and a local Postgres, see limitations)
```

## Quick start

**You need:** Node.js 20, Python 3.11, Redis 7 (or Docker), a [Supabase](https://supabase.com) project, and optionally a [Groq](https://console.groq.com/keys) or OpenAI key for the AI features.

```bash
# 1. Clone (longpaths avoids "Filename too long" on Windows)
git clone -c core.longpaths=true https://github.com/Shafak07/Insightboard-pro.git
cd Insightboard-pro/insightboard-pro
cp .env.example .env            # then fill it in, see Configuration

# 2. Redis
docker compose up -d redis

# 3. Backend API
cd backend
python -m venv venv
source venv/bin/activate        # Windows: venv\Scripts\activate
pip install -r requirements.txt
alembic upgrade head
uvicorn main:app --reload --port 8000
```

In two more terminals, from `backend/` with the virtual environment active:

```bash
celery -A core.celery_app worker --loglevel=info   # needed for uploads. Windows: add -P solo
celery -A core.celery_app beat --loglevel=info     # only needed for live API refresh
```

And the frontend:

```bash
cd frontend
npm ci
npm run dev
```

| Service | URL |
| --- | --- |
| App | http://localhost:3000 |
| API docs | http://localhost:8000/docs (only when `DEBUG=true`) |
| Health check | http://localhost:8000/health |

## Configuration

All settings live in one `.env` file in `insightboard-pro/`, read by both the backend and the frontend. Start from `.env.example`.

**Required**

| Variable | What it is |
| --- | --- |
| `DATABASE_URL` | Supabase pooler connection string (port 6543) |
| `DIRECT_URL` | Supabase session connection string (port 5432), used by migrations and workers |
| `SUPABASE_URL`, `NEXT_PUBLIC_SUPABASE_URL` | Your Supabase project URL |
| `SUPABASE_ANON_KEY`, `NEXT_PUBLIC_SUPABASE_ANON_KEY` | Supabase anon key |
| `SUPABASE_SERVICE_ROLE_KEY` | Service role key, used for file storage. Keep it private |
| `SECRET_KEY` | Long random string, used to encrypt saved API headers |

**Usually fine as they are**

| Variable | Default | What it is |
| --- | --- | --- |
| `NEXT_PUBLIC_API_URL` | `http://localhost:8000` | Where the frontend finds the API |
| `NEXT_PUBLIC_APP_URL` | `http://localhost:3000` | The app's own address |
| `CORS_ORIGINS` | `http://localhost:3000` | Comma-separated origins allowed to call the API |
| `REDIS_URL` | `redis://localhost:6379/0` | Cache and progress events |
| `CELERY_BROKER_URL`, `CELERY_RESULT_BACKEND` | Redis databases 1 and 2 | Job queue |
| `SUPABASE_DATASETS_BUCKET` | `datasets` | Storage bucket for processed files |
| `UPLOAD_TEMP_DIR` | system temp folder | Where uploads wait for the worker. The API and worker must share it |
| `DEBUG` | `true` | Turns on `/docs`. Set to `false` in production |

**Optional**

| Variable | What it is |
| --- | --- |
| `GROQ_API_KEY`, `GROQ_MODEL` | Groq key and model. Remove the placeholder key if you don't have one |
| `OPENAI_API_KEY`, `OPENAI_MODEL` | Used when no Groq key is set |
| `SUPABASE_JWT_SECRET` | Legacy JWT secret, if your project still uses one. New signing keys are picked up automatically |

> [!IMPORTANT]
> Use your Supabase `DATABASE_URL`, not the local Docker one from the example file. The migrations depend on Supabase's `auth` schema, so a plain Postgres database will not work.

For Google and GitHub sign-in, turn on both providers in Supabase and add `http://localhost:3000/auth/callback` as a redirect URL.

## API

Every route below starts with `/api/v1` and needs a Supabase access token as a Bearer token, except the health check, `/auth/verify` (token in the body) and the two public dashboard routes. With `DEBUG=true`, the full interactive docs are at `/docs`.

<details>
<summary><b>All routes</b></summary>

| Method | Route | Purpose |
| --- | --- | --- |
| `GET` | `/health` | API health |
| `POST` | `/auth/verify` | Verify a token |
| `GET` | `/auth/me` | Current user |
| `POST` | `/datasets/upload` | Upload a CSV |
| `GET` | `/datasets/` | List datasets |
| `GET`, `DELETE` | `/datasets/{id}` | Get or delete a dataset |
| `GET` | `/datasets/{id}/data` | Paginated rows |
| `GET` | `/datasets/{id}/chart-data` | Chart data, with optional grouping |
| `GET`, `POST` | `/dashboards/` | List or create dashboards |
| `GET`, `PUT`, `DELETE` | `/dashboards/{id}` | Get, update or delete a dashboard |
| `POST` | `/dashboards/{id}/publish` | Turn public sharing on or off |
| `POST` | `/dashboards/{id}/duplicate` | Copy a dashboard |
| `GET` | `/dashboards/public/{slug}` | View a public dashboard |
| `GET` | `/dashboards/public/{slug}/widgets/{widget_id}/data` | Data for one widget on a public dashboard, limited to the columns it shows |
| `POST` | `/ai/dataset/{id}/summary` | Dataset summary (event stream) |
| `POST` | `/ai/chart-insight` | Explain a chart |
| `POST` | `/ai/ask` | Ask a question about a dataset |
| `POST` | `/live/test` | Test an API connection |
| `POST` | `/live/connect` | Save an API connection |
| `POST` | `/live/demo` | Create the Bitcoin price demo |
| `GET` | `/live/connections` | List live connections |
| `GET` | `/live/connections/{id}/snapshot` | Latest data for a connection |

WebSocket: `/api/v1/ws/{user_id}?token=<access_token>`

</details>

## Tests

GitHub Actions runs every check below on each pull request and push to `main`.

```bash
# Frontend, from frontend/
npm run typecheck
npm run lint
npm run build

# Backend, from backend/ with .env set up
pip install pytest
pytest tests/ -q
```

The backend tests cover:

- Health endpoints and settings defaults
- Upload queueing
- Chart data grouped over every row
- Exact answers from real queries over the whole dataset
- The compact data profile sent to the AI, and dataset ownership on AI summaries
- Blocking internal addresses for live APIs
- Public dashboard data, limited to the columns each widget shows

## Deployment

The repository ships with config for the backend on **Railway** (`backend/railway.toml`) and the frontend on **Vercel** (`frontend/vercel.json`).

After the checks pass on a push to `main`, the workflow deploys both. Each deploy is skipped, with a notice in the run, until you add its secrets under **Settings → Secrets and variables → Actions**:

| Secret | Where to find it |
| --- | --- |
| `RAILWAY_TOKEN` | Railway project settings → Tokens (a project token) |
| `RAILWAY_SERVICE_ID` | ID of the backend service in Railway |
| `VERCEL_TOKEN` | Vercel account settings → Tokens |
| `VERCEL_ORG_ID`, `VERCEL_PROJECT_ID` | `.vercel/project.json` after running `vercel link` in `frontend/` |

Things to know:

- The Railway config starts the API only. The Celery worker and beat each need their own service, and the worker needs the same `UPLOAD_TEMP_DIR` as the API.
- The Vercel deploy runs from `frontend/`, so leave the Vercel project's Root Directory setting empty.
- In production, set `DEBUG=false` and put your real domains in `CORS_ORIGINS` and `NEXT_PUBLIC_APP_URL`.

## Known limitations

- The full Docker Compose stack does not run as is: its Postgres container has no SSL and no Supabase `auth` schema. Use Compose for Redis only and follow the steps above.
- Deleting an account from the settings page is not built yet.
- Uploads are CSV only.
