# InsightBoard Pro

InsightBoard Pro turns CSV files and REST APIs into interactive dashboards. Upload a dataset and it is cleaned, profiled and scored for quality in the background. From there you can build charts, ask questions about the data in plain English, and arrange everything on a drag-and-drop dashboard.

It is a full-stack project: a Next.js frontend, a FastAPI backend, Celery workers for background jobs, and Supabase for auth, Postgres and file storage.

> **Status:** early development. See [Known limitations](#known-limitations).

## Features

**Datasets**
- CSV upload up to 50 MB, processed in the background with live progress
- Automatic detection of numeric and date columns
- Column statistics, correlations, trend detection and outlier counts
- A data quality score out of 100, based on missing values, duplicates, mixed types and outliers
- Export to CSV or Excel

**Charts and dashboards**
- Line, area, bar, scatter and heatmap charts, plus metric cards
- Dashboard builder with draggable, resizable chart, metric, table and text widgets
- Dashboard export to PDF or PNG
- Share links with QR codes and embed code. Visitors don't need to sign in, and only the columns each widget shows are shared

**AI insights**
- Dataset summaries with key findings, anomalies and recommended charts
- Short written explanations of individual charts
- Questions and answers about a dataset, with a confidence score and follow-up questions
- Uses Groq by default, with OpenAI as a fallback

**Live data**
- Connect a JSON REST API and refresh it every 30 seconds or more
- Requests to private or internal network addresses are blocked, including through redirects
- Updates pushed to the browser over WebSocket
- Built-in Bitcoin price demo that needs no API key

**Accounts and interface**
- Email, Google and GitHub sign-in through Supabase
- Light, dark and system themes
- Command palette (`Ctrl/Cmd + K`), save (`Ctrl/Cmd + S`) and shortcut help (`?`)

## Tech stack

| Layer | Tools |
| --- | --- |
| Frontend | Next.js 14, React 18, TypeScript, Tailwind CSS, Radix UI |
| State and data | Zustand, TanStack Query |
| Charts and layout | Recharts, D3, react-grid-layout |
| Backend | FastAPI, SQLAlchemy 2, Pydantic 2, Alembic |
| Data processing | Pandas, NumPy |
| Background jobs | Celery, Redis |
| Auth, database, storage | Supabase |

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

1. The browser sends requests to a Next.js proxy route, which adds the signed-in user's token and forwards them to FastAPI.
2. An uploaded CSV is saved to a temporary folder and queued for a Celery worker.
3. The worker cleans and profiles the file, stores the result in Supabase, and publishes progress through Redis.
4. FastAPI passes those events to the browser over WebSocket.

## Project structure

```text
.
├── .github/workflows/      CI/CD workflow
└── insightboard-pro/
    ├── backend/
    │   ├── api/            REST and WebSocket routes
    │   ├── core/           Config, auth, database, cache, Celery
    │   ├── models/         Database models
    │   ├── schemas/        Request and response schemas
    │   ├── services/       ETL, AI, charts, live data, storage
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
    └── docker-compose.yml
```

## Getting started

### Requirements

- Node.js 20
- Python 3.11
- Redis 7 (or Docker, to run it in a container)
- A [Supabase](https://supabase.com) project
- A [Groq](https://console.groq.com/keys) or OpenAI API key (optional, for AI features)

### 1. Clone the repository

On Windows, the `longpaths` option avoids "Filename too long" errors.

```bash
git clone -c core.longpaths=true https://github.com/Shafak07/Insightboard-pro.git
cd Insightboard-pro/insightboard-pro
```

### 2. Configure the environment

Copy `.env.example` to `.env` in the same folder, then fill in these values:

| Variable | Description |
| --- | --- |
| `DATABASE_URL` | Supabase pooler connection string (port 6543) |
| `DIRECT_URL` | Supabase session connection string (port 5432), used by migrations and workers |
| `SUPABASE_URL`, `NEXT_PUBLIC_SUPABASE_URL` | Supabase project URL |
| `SUPABASE_ANON_KEY`, `NEXT_PUBLIC_SUPABASE_ANON_KEY` | Supabase anon key |
| `SUPABASE_SERVICE_ROLE_KEY` | Service role key, used for file storage. Keep it private |
| `SUPABASE_JWT_SECRET` | Legacy JWT secret, if your project uses one |
| `SECRET_KEY` | Long random string, used to encrypt saved API headers |
| `UPLOAD_TEMP_DIR` | Optional. Folder for uploads waiting to be processed; defaults to the system temp folder. The API and worker must share it |
| `GROQ_API_KEY` | Optional. Use `OPENAI_API_KEY` instead for OpenAI. Remove the placeholder if you have no Groq key |

Replace the local Docker `DATABASE_URL` from the example file with your Supabase one. The migrations depend on Supabase's `auth` schema, so a plain Postgres database will not work.

For Google and GitHub sign-in, enable both providers in Supabase and add `http://localhost:3000/auth/callback` as a redirect URL.

### 3. Start Redis

Use a local Redis server, or run one with Docker:

```bash
docker compose up -d redis
```

### 4. Start the backend

```bash
cd backend
python -m venv venv
source venv/bin/activate        # Windows: venv\Scripts\activate
pip install -r requirements.txt
alembic upgrade head
uvicorn main:app --reload --port 8000
```

### 5. Start the background workers

Run each command in its own terminal, from `backend/` with the virtual environment active.

```bash
celery -A core.celery_app worker --loglevel=info        # Windows: add -P solo
```

```bash
celery -A core.celery_app beat --loglevel=info
```

The worker is required for uploads. Beat is only needed to refresh live API connections.

### 6. Start the frontend

```bash
cd frontend
npm ci
npm run dev
```

| Service | URL |
| --- | --- |
| App | http://localhost:3000 |
| API docs | http://localhost:8000/docs (when `DEBUG=true`) |
| Health check | http://localhost:8000/health |

## API overview

All routes below start with `/api/v1`. Every route needs a Supabase access token as a Bearer token, except the health check, `/auth/verify` (which takes the token in the request body) and the two public dashboard routes.

| Method | Route | Purpose |
| --- | --- | --- |
| `GET` | `/health` | API health |
| `POST` | `/auth/verify` | Verify a token |
| `GET` | `/auth/me` | Current user |
| `POST` | `/datasets/upload` | Upload a CSV |
| `GET` | `/datasets/` | List datasets |
| `GET`, `DELETE` | `/datasets/{id}` | Get or delete a dataset |
| `GET` | `/datasets/{id}/data` | Paginated rows |
| `GET` | `/datasets/{id}/chart-data` | Chart data, with optional aggregation |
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

## Checks

GitHub Actions runs these on every pull request and push to `main`.

Frontend, from `frontend/`:

```bash
npm run typecheck
npm run lint
npm run build
```

Backend, from `backend/` with `.env` configured:

```bash
pip install pytest
pytest tests/ -q
```

The backend tests cover the health endpoints, dataset ownership on AI summaries, blocking of internal addresses for live APIs, and public dashboard data.

## Deployment

The repository includes configuration for deploying the backend to Railway (`backend/railway.toml`) and the frontend to Vercel (`frontend/vercel.json`). The Railway config starts the API only, so the Celery worker and beat need their own services. The worker also needs access to the same `UPLOAD_TEMP_DIR` as the API.

After the checks pass on a push to `main`, the workflow deploys both apps. Each deploy is skipped, with a notice in the run, until you add its secrets under **Settings > Secrets and variables > Actions**:

| Secret | Where to find it |
| --- | --- |
| `RAILWAY_TOKEN` | Railway project settings, Tokens (a project token) |
| `RAILWAY_SERVICE_ID` | ID of the backend service in Railway |
| `VERCEL_TOKEN` | Vercel account settings, Tokens |
| `VERCEL_ORG_ID`, `VERCEL_PROJECT_ID` | `.vercel/project.json` after running `vercel link` in `frontend/` |

The Vercel deploy runs from `frontend/`, so leave the Vercel project's Root Directory setting empty.

## Known limitations

- The full Docker Compose stack does not run as is, because its Postgres container lacks SSL and the Supabase `auth` schema. Use it for Redis and follow the steps above.
- Deleting an account from the settings page is not implemented.
- Uploads support CSV files only.
