# SocialPilot AI

SocialPilot AI is a Facebook-first, hyperlocal social media management platform for businesses that serve real neighbourhoods and towns. It combines AI-assisted content creation, human approval workflows, timezone-aware publishing, Meta ads management, inbox triage, and evidence-based analytics in a single multi-tenant workspace.

> Status: active alpha. Core publishing/content/analytics flows are implemented; some integrations (billing, S3 wiring, Sentry wiring) are intentionally partial or optional and are documented below.

## What it does

- **Hyperlocal targeting** — Location profiles (county, town, estate, postal code, radius) and multiple service areas per Facebook Page, with primary/secondary area weighting.
- **AI Content Studio** — Generates Facebook-ready copy with a deterministic quality-control pass, hashtag merge, and an approvals queue before anything is published.
- **Human-approved publishing** — Timezone-aware scheduling and idempotent Celery workers that publish to Facebook Pages (`/feed`, `/photos`) and record/verify the real post ID after publish.
- **Meta integrations** — Facebook OAuth (CSRF state, long-lived token exchange, `debug_token`), Page discovery/connection, encrypted Page tokens, insights, and webhook ingestion (HMAC-verified).
- **Meta Ads (guarded)** — Approval + budget-gated campaign drafts, explicit budget confirmation before launch, spending limits, one-click pause-all, and insights pull.
- **Inbox & leads** — Comment ingestion, community inbox classification, AI-suggested replies (approval-gated), and local lead tracking per area.
- **Analytics** — Verified Graph insights pull with deprecated-metric guarding and evidence-based recommendations (no fabricated audience data).
- **Page Factory** — Honest eligibility check (Meta API page creation is restricted), assisted-manual creation checklist, Page linking, and brand/strategy setup.
- **Media library** — Local or S3-compatible media storage; AI image generation via an OpenAI-compatible `/images/generations` provider (explicitly unavailable when not configured).
- **Telegram (optional)** — Bot webhook with secret-token validation and org-scoped commands.
- **Multi-tenant auth & RBAC** — JWT + Argon2 auth, email verification / password reset, organizations, memberships/roles, and audit logging.

## Tech stack

| Layer | Technology |
|---|---|
| Frontend | Next.js 15 (App Router), React 19, TypeScript, Tailwind CSS |
| Backend API | FastAPI 0.115, Python 3.12, Pydantic v2, SQLAlchemy 2 (async) |
| Data | PostgreSQL 16, Redis 7 |
| Background jobs | Celery 5 (worker + beat scheduler) |
| Migrations | Alembic |
| Auth/Security | JWT (HS256), Argon2 password hashing, Fernet-encrypted OAuth tokens, HMAC webhook verification |
| Integrations | Meta Graph API (Facebook Pages, Insights, Marketing), OpenAI-compatible AI providers (text/image), Telegram Bot API, SMTP email |
| Infra/Packaging | Docker Compose, Nginx (optional proxy profile) |

## Repository layout

```text
.
├── apps/
│   └── web/                 # Next.js frontend (App Router)
│       └── app/             # Routes: login, register, verify/reset, workspace
├── backend/
│   ├── app/
│   │   ├── api/             # API router wiring
│   │   ├── auth/            # JWT auth, verification, password reset, RBAC
│   │   ├── organizations/   # Multi-tenant orgs, memberships, audit
│   │   ├── integrations/    # Meta OAuth/callback/webhooks
│   │   ├── social_accounts/ # Connected Pages, token storage
│   │   ├── content/         # AI generation, QC, approvals, scheduling
│   │   ├── publishing/      # Idempotent publish worker + verification
│   │   ├── hyperlocal/      # Locations, service areas, strategies, leads
│   │   ├── ads/             # Meta Ads drafts/launch/pause/insights
│   │   ├── page_factory/    # Page eligibility/checklist/linking
│   │   ├── community/       # Inbox, comment ingest, reply suggestions
│   │   ├── analytics/       # Graph insights + recommendations
│   │   ├── ai/              # Text provider abstraction (OpenAI/Groq/custom)
│   │   ├── media/           # Media storage + image generation
│   │   ├── telegram/        # Telegram bot/webhook
│   │   ├── notifications/   # Email (console/SMTP)
│   │   ├── scheduler/       # Celery beat/scheduling helpers
│   │   └── core/            # Config, logging, security, errors
│   ├── alembic/             # Database migrations
│   ├── tests/               # Pytest suite
│   └── requirements.txt
├── infrastructure/
│   └── nginx/               # Optional reverse-proxy config
├── scripts/
│   └── smoke_test.ps1       # End-to-end smoke test against a running stack
├── assessment/              # Integration/security/environment assessment docs
├── docker-compose.yml
├── .env.example
└── README.md
```

## Quick start (Docker)

### Prerequisites

- Docker + Docker Compose
- A copy of `.env` based on `.env.example`

### 1. Configure environment

```powershell
Copy-Item .env.example .env
```

Edit `.env` and set real secrets (the app refuses unsafe defaults in production). At minimum for local dev, review:

- `SECRET_KEY` / `JWT_SECRET_KEY`
- `ENCRYPTION_KEY` (base64-encoded 32-byte key)
- `DATABASE_URL` / `DATABASE_SYNC_URL` / `POSTGRES_*`
- `CORS_ORIGINS`, `APP_URL`, `API_URL`, `FRONTEND_URL`

Generate secrets (examples):

```powershell
python -c "import secrets; print(secrets.token_urlsafe(48))"
python -c "import base64,os; print(base64.urlsafe_b64encode(os.urandom(32)).decode())"
```

### 2. Start the stack

```powershell
docker compose up --build
```

Services started by default: `postgres`, `redis`, `api`, `worker`, `scheduler`, `web`.
An optional `nginx` reverse proxy is available behind the `proxy` profile:

```powershell
docker compose --profile proxy up --build
```

### 3. Open the app

- Web: `http://localhost:3000` (or `${WEB_PORT}`)
- API: `http://localhost:8000` (or `${API_PORT}`)
- Health: `GET http://localhost:8000/health`

> The API runs with `--reload` in the provided compose config for local development. For production, run behind a proper reverse proxy, disable debug/reload, and set strong secrets.

## Local development (without full compose)

Backend:

```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
uvicorn app.main:app --reload --port 8000
```

Frontend:

```powershell
cd apps/web
npm install
npm run dev
```

You still need PostgreSQL and Redis available (and matching `DATABASE_*` / `REDIS_*` / `CELERY_*` in `.env`).

Run migrations (from `backend/` with the environment configured):

```powershell
alembic upgrade head
```

## Configuration

All configuration is environment-driven (see `backend/app/core/config.py` and `.env.example`). Key groups:

| Group | Key variables |
|---|---|
| Core | `APP_ENV`, `APP_URL`, `API_URL`, `FRONTEND_URL`, `TIMEZONE`, `CORS_ORIGINS` |
| Security | `SECRET_KEY`, `JWT_SECRET_KEY`, `ENCRYPTION_KEY`, `SECURE_COOKIES`, `RATE_LIMIT_DEFAULT` |
| Database/Queue | `DATABASE_URL`, `DATABASE_SYNC_URL`, `REDIS_URL`, `CELERY_BROKER_URL`, `CELERY_RESULT_BACKEND` |
| Meta / Facebook | `META_APP_ID`, `META_APP_SECRET`, `META_GRAPH_API_VERSION`, `META_REDIRECT_URI`, `META_WEBHOOK_*`, `META_ADS_ACCESS_TOKEN` |
| AI (text) | `AI_PROVIDER`, `AI_API_KEY`, `AI_MODEL`, `AI_FALLBACK_*` |
| AI (images) | `IMAGE_PROVIDER`, `IMAGE_API_KEY`, `IMAGE_MODEL` |
| Storage | `STORAGE_BACKEND` (`local`/`s3`), `STORAGE_*`, `LOCAL_MEDIA_DIR` |
| Email | `EMAIL_BACKEND` (`console`/`smtp`), `SMTP_*`, `EMAIL_FROM` |
| Telegram | `TELEGRAM_BOT_TOKEN`, `TELEGRAM_WEBHOOK_SECRET`, `TELEGRAM_ALLOWED_USER_IDS` |
| Observability | `LOG_LEVEL`, `SENTRY_DSN` |

Notes:
- Never commit `.env` or real credentials. `.env.example` is a template only.
- `APP_ENV=production` enforces required secrets and rejects default DB passwords.
- AI/image features return an explicit "not configured" error when provider keys/models are missing (no simulated output).

## Testing & verification

Backend tests (from `backend/`):

```powershell
pytest
```

Smoke test against a running stack (from repo root):

```powershell
powershell -ExecutionPolicy Bypass -File scripts\smoke_test.ps1
# or point at non-default ports
powershell -ExecutionPolicy Bypass -File scripts\smoke_test.ps1 -ApiBase http://127.0.0.1:8100 -WebBase http://127.0.0.1:3100
```

The smoke test covers a real user journey (register → verify email → login → org setup → pages/meta status → content/approvals/publish history/inbox → CORS preflight) and reports `PASS/FAIL/SKIP` (skips mean a provider is not configured).

## Security & operational notes

- **Secrets:** OAuth/API tokens are encrypted at rest (Fernet). Do not log or expose tokens. Rotate any credential that has ever been shared in plaintext.
- **Webhooks:** Meta webhook payloads are HMAC-verified; Telegram webhook uses a secret token.
- **Publishing safety:** publish jobs are idempotent and record the real remote post ID; post-publish verification reads back from Graph.
- **Ads safety:** ad launch is approval- and budget-gated with spending limits and pause-all controls.
- **Honest degradation:** unconfigured providers (AI, image gen, Meta) fail explicitly rather than returning simulated data.
- **Production hardening:** set `APP_ENV=production`, `SECURE_COOKIES=true`, strong unique secrets, a real DB password, HTTPS-only origins, and run behind Nginx/TLS. Review `assessment/SECURITY_AUDIT.md` and `assessment/ENVIRONMENT_VARIABLES.md` before going live.

## Known gaps / roadmap

- Ads client currently targets a pinned Meta Graph API version; confirm `META_GRAPH_API_VERSION` against the currently supported Meta release before production ads use.
- S3-compatible storage driver exists in code but `boto3` must be present and configured (`STORAGE_BACKEND=s3`) for object storage deployments.
- Sentry is optional and only activates when `SENTRY_DSN` is set and the SDK is installed.
- Billing is a placeholder (disabled) until a payment provider is implemented.
- Geo/location autocomplete is manual entry (no external geocoding dependency).

See `assessment/` for the detailed integration roadmap, API assessment, Meta permissions, and security audit.

## License

No license file is currently included in this repository. Add a `LICENSE` file before distributing or accepting external contributions.
