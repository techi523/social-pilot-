# SocialPilot AI — Deployment & Operations

Production deployment guide, backup/restore procedures, load baseline, and
the external credentials matrix (what is intentionally disabled until the
owner provides real keys).

## 1. Stack

| Service     | Image/build          | Notes                                        |
|-------------|----------------------|----------------------------------------------|
| postgres    | postgres:16          | named volume `socialpilotai_postgres_data`   |
| redis       | redis:7              | cache + rate limits + Celery broker          |
| api         | build `./backend`    | uvicorn, must run with multiple workers in prod |
| worker      | build `./backend`    | Celery (publishing, community, schedule_tick) |
| scheduler   | build `./backend`    | Celery beat (heartbeat, schedule_tick 30s)   |
| web         | build `./apps/web`   | Next.js (never built in dev sessions so far) |

## 2. Required environment (production)

`.env` values must be comment-free (inline comments are parsed as values).

### Always required
- `JWT_SECRET_KEY` / `SECRET_KEY` — strong random value. Production refuses to boot without them.
- `ENCRYPTION_KEY` — Fernet key used for OAuth token encryption at rest. Production refuses to boot without it.
- `DATABASE_URL` — must not contain the default dev password (`change_me`) in production.
- `REDIS_URL`, `CORS_ORIGINS`, `SECURE_COOKIES=true` (warning logged otherwise).

### Honest-failure features (503 with actionable env-var names until set)
- Meta OAuth / publishing: `META_APP_ID`, `META_APP_SECRET`, `META_GRAPH_API_VERSION`.
  - Permissions required on the Meta app: `pages_show_list`, `pages_read_engagement`,
    `pages_manage_posts`, `pages_manage_metadata`, `read_insights`, plus
    `business_management` if operating pages owned by a Business Manager.
  - Webhook verify: `META_VERIFY_TOKEN` (set the same value in the Meta App dashboard).
- AI content: `AI_PROVIDER` (openai-compatible base), `AI_API_KEY`, `AI_MODEL`.
- AI images: `IMAGE_PROVIDER`, `IMAGE_API_KEY`, `IMAGE_MODEL`.
- Meta Ads (M12 hyperlocal module): all of the above plus
  `META_ADS_ACCESS_TOKEN` — a Marketing API access token from a user who authorized
  `ads_management` + `ads_read` (token owner must have ad account access). Without it the
  `/api/v1/ads/*` endpoints return 503 with an explanation; organic publishing and the rest of
  the hyperlocal module (locations, areas, campaigns, leads, recommendations) keep working.
- Telegram bot: `TELEGRAM_BOT_TOKEN`, `TELEGRAM_WEBHOOK_SECRET` (same value set as the
  webhook `secret_token` in BotFather/setWebhook), optional `TELEGRAM_ALLOWED_USER_IDS` CSV
  (empty = allow all; strongly recommended to restrict linking in production).

### Hyperlocal module (M12) safety model
- Ad launch requires: campaign `approved`, `budget_confirmed=true`, an approval record, a
  configured spending limit that covers the budget, and the launching user holding
  `billing_manage` permission. Ads are created PAUSED on Meta and activated explicitly.
- AI hyperlocal content may only use places from user-entered location profiles/areas; the
  system prompt forbids inventing local events, statistics, businesses, prices or community facts.
- Geographic analytics rows are labelled `verified` (Meta Insights), `aggregated` or
  `user_entered`; nothing is fabricated. Organic reach never geographically excludes anyone.

## 3. Security posture (M11)

- Security headers on every response: `X-Content-Type-Options`, `X-Frame-Options: DENY`,
  `Referrer-Policy: no-referrer`, CSP `default-src 'none'`, `Cache-Control: no-store`
  (skipped for media files + health endpoints). Implemented as a pure-ASGI middleware.
- Redis-backed fixed-window rate limits on: register (10/5min), login (20/5min),
  resend-verification (5/10min), forgot-password (5/10min), verify-email (10/5min),
  reset-password (10/5min). Fail-open on Redis blips (logged).
- Production boot refuses: missing JWT/ENCRYPTION keys, default DB password.
- Tokens/OAuth secrets never logged; audit trail records destructive/sensitive actions.
- Docs/OpenAPI disabled in production.

## 4. Backups & restore

Backup (custom-format dump, gzipped):
```bash
./scripts/backup.sh ./backups
# cron: 30 2 * * * cd /srv/socialpilot-ai && ./scripts/backup.sh && find ./backups -name '*.dump.gz' -mtime +14 -delete
```

Restore (validated scratch DB first, then explicit `--drop` to promote):
```bash
./scripts/restore.sh backups/socialpilot-YYYYMMDDTHHMMSSZ.dump.gz        # dry run
./scripts/restore.sh backups/socialpilot-YYYYMMDDTHHMMSSZ.dump.gz --drop # destructive promote
```
Verified end-to-end: backup 784K, scratch restore OK, 25 tables, 1 alembic_version row.

Media assets live in the `socialpilotai_local_media` volume (or S3 in prod) — back up
that volume separately; it is not part of pg_dump.

## 5. Load baseline (dev stack caveat)

`backend/scripts/load_test.py` (httpx asyncio, N virtual users):
- 1 user, 5s: p50 ≈ 44ms, p95 ≈ 147ms, 0 errors
- 10 users, 20s: p50 ≈ 280ms, p95 ≈ 1010ms, p99 ≈ 1520ms, 0 errors, ~2.7 rps effective

Caveats: this baseline is from the DEV stack (single uvicorn worker with `--reload`,
Windows bind mount, container-shared client). Dev-mode noise (reload watcher, bind-mount
polling) inflates latency; transient ReadTimeouts were observed when the watcher restarts.
Production expectation: multiple workers (`--workers 4` or per-vCPU), no reload, native
volume. Re-run the same script after deploy for a comparable prod baseline.

## 6. Deployment steps

```bash
# 1. Configure .env (section 2), then:
docker compose build
docker compose up -d
# 2. Migrations:
docker compose exec -T api alembic upgrade head
# 3. Smoke checks:
curl -fsS http://localhost:8100/health
docker compose exec -T api pytest tests/ -q   # optional; NOT on prod volume
# 4. Register the Telegram webhook (if bot enabled):
#    setWebhook with secret_token = TELEGRAM_WEBHOOK_SECRET
# 5. Connect a Facebook account via the web app; verify token refresh job heartbeat.
```

## 7. Known gaps / follow-ups

- Web UI is built and serves all core modules (auth, dashboard, pages, studio,
  approvals, publishing, inbox, analytics). Email verification links point at
  `FRONTEND_URL` (`/verify-email`, `/reset-password` pages included).
- BUNDLES insight metrics (`app/analytics/service.py`) need a live-token verification pass
  against the pinned `META_GRAPH_API_VERSION`; deprecated metrics were deliberately avoided
  (no `page_fans`, no `impressions`).
- Real Meta OAuth not yet exercised end-to-end (needs owner-provided `META_APP_ID`/`META_APP_SECRET`).
