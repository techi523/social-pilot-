# SocialPilot AI — Complete Repository & Integration Assessment

Date: 2026-11-15 · Repo: techi523/socialpilot-ai · Method: read-only source inspection + live-stack verification (117 tests passing) + official documentation checks (Meta changelog v27.0, OpenAI pricing, Resend pricing, Cloudflare R2 pricing — all verified November 2026).

---

## 1. Repository assessment

**Stack:** FastAPI 0.115 + SQLAlchemy 2 async + PostgreSQL 16 + Redis 7 + Celery 5 (worker + beat) backend (`backend/`); Next.js (App Router, client components) frontend (`apps/web/`); Docker Compose; Alembic migrations (head `b8d21f7c9044`, 38 tables, `alembic check` clean); pytest suite 117 passing; smoke test script `scripts/smoke_test.ps1` (17 PASS / 2 SKIP without external creds).

**Modules verified in source:**

| Module | Implementation status | External API |
|---|---|---|
| `auth/` | JWT + Argon2, email verification (hashed tokens), password reset, RBAC permissions | none |
| `organizations/` | multi-tenant orgs, memberships, roles, audit log | none |
| `integrations/meta/` | OAuth (state CSRF, long-lived token exchange, `debug_token`), page discovery (`/me/accounts`), page tokens (Fernet-encrypted), publish (`/feed`, `/photos`), insights, webhooks (X-Hub-Signature-256 HMAC verified) | Meta Graph API |
| `social_accounts/` | connect/disconnect/select pages, encrypted OAuth tokens, reconnection state machine | Meta Graph API |
| `content/` | AI generation pipeline, deterministic QC, approvals, scheduling, hashtag merge | AI provider |
| `publishing/` | Celery `publish_slot`: idempotent, retry w/ backoff, records real post ID, post-publish Graph readback verification | Meta Graph API |
| `hyperlocal/` | location profiles, per-page service areas, hyperlocal strategies, geo campaigns, source-labelled analytics, leads, recommendations | none (data model) |
| `ads/` | approval + budget-gated campaign manager, spending limits, pause-all, insights; **hardcodes Graph v21.0** | Meta Marketing API |
| `page_factory/` | eligibility check (honest: API creation restricted), assisted-manual creation, checklist, link-page, brand/strategy | Meta Graph API |
| `community/` | comment ingest worker, inbox, classification, AI reply suggestions, approval-gated replies | Meta Graph API + AI |
| `analytics/` | verified Graph insights pull, deprecated-metric guard, evidence-based recommendations | Meta Graph API |
| `ai/` + `media/` | OpenAI-compatible `chat/completions` (openai / groq / custom base); image gen via `/images/generations` with SSRF-guarded fetch; honest 503 when unconfigured | AI providers |
| `telegram/` | bot API client, webhook secret-token validation, org-scoped commands | Telegram Bot API |
| `notifications/email.py` | console (dev) / SMTP (smtplib) | SMTP |
| `media/storage.py` | local filesystem driver; **S3 driver exists but boto3 is not in requirements.txt** | Cloudflare R2 (S3 API) |

**Gaps and risks found during inspection (no production code was modified):**

| # | Finding | Severity | Where |
|---|---|---|---|
| G1 | Ads client hardcodes `https://graph.facebook.com/v21.0` — Graph v21.0 is deprecated and removed **Jan 21, 2027** | High | `backend/app/ads/meta_client.py:20` |
| G2 | Image-model fallback default is `gpt-image-1` — **retired by OpenAI on Oct 23, 2026**; current models are gpt-image-2.x | Medium | `backend/app/media/image_service.py:99` |
| G3 | boto3 absent from `requirements.txt` → S3/R2 storage backend cannot start | Medium | `backend/requirements.txt`, `backend/app/media/storage.py:81` |
| G4 | `SENTRY_DSN` setting exists but sentry-sdk is not installed/initialized — placeholder only | Low | `backend/app/core/config.py:102` |
| G5 | No geo-location lookup/autocomplete service — locations are free-text user-entered (honest, works, but no coordinate validation) | Optional | `hyperlocal/` |
| G6 | Billing module is a disabled placeholder (`BILLING_*` envs) — no payment provider implemented | Deferred | `core/config.py:104+` |
| G7 | Marketing API access-tier change (2026): "Limited access" = 500 calls / 15 days until **Full access** is approved — affects ads at scale | Medium | Meta changelog 05/04/2026 |

---

## 2. Executive summary

**What already works (machine-verified):** auth/orgs/RBAC, publishing engine (idempotent + verified readback), page factory assisted flow, hyperlocal data model + honest analytics, community pipeline, telegram webhook security, security hardening (rate limits, headers, tenant isolation — all probed), migrations clean, 117/117 tests.

**What is incomplete (code-level):** G1–G4 above (version pinning, stale image model default, boto3 dependency, sentry wiring). All are small, isolated fixes.

**What is BLOCKED BY EXTERNAL CREDENTIALS (not code):**
- Facebook OAuth, Page connection, publishing to real Pages → needs **META_APP_ID / META_APP_SECRET + App Review**
- Geo-targeted advertising → needs **META_ADS_ACCESS_TOKEN** (+ Marketing API access tier)
- AI content & graphics → needs **AI_API_KEY / IMAGE_API_KEY**
- Real email delivery → needs SMTP credentials (or Resend)
- Telegram notifications → needs **TELEGRAM_BOT_TOKEN**

**Accounts you must personally create:** Meta developer app + Business Manager; one AI provider; SMTP provider (Resend or Brevo); Telegram bot (free, 2 min); optionally Cloudflare (R2 + Turnstile), Google Cloud (Maps), Sentry, Africa's Talking.

**Minimum monthly running cost (production, small scale): ~$0–25** — everything else is usage-based and cheap (estimates in THIRD_PARTY_SERVICES.md).

**Before production deployment:** complete INTEGRATION_ROADMAP.md checklist — primarily Meta App Review (longest lead time), G1 fix before Jan 2027, boto3/sentry wiring, HTTPS + secrets rotation.
