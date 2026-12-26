# Environment Variables Audit

Compared `core/config.py` + docker-compose + actual implementation vs `.env.example`. No secret values printed — names and status only.

## Implementation-verified variables (all used by real code)

| Variable | Used by | Status in .env.example |
|---|---|---|
| APP_NAME, APP_ENV, APP_DEBUG, APP_URL, API_URL, FRONTEND_URL, TIMEZONE, API_PREFIX | core config | ✅ |
| SECRET_KEY, JWT_SECRET_KEY, JWT_ALGORITHM, ACCESS_TOKEN_EXPIRE_MINUTES, REFRESH_TOKEN_EXPIRE_DAYS, ENCRYPTION_KEY | auth/encryption (production boot refuses without JWT+ENCRYPTION) | ✅ |
| CORS_ORIGINS, SECURE_COOKIES, RATE_LIMIT_DEFAULT | main.py / rate limiting | ✅ |
| DATABASE_URL, DATABASE_SYNC_URL, DATABASE_POOL_SIZE, DATABASE_MAX_OVERFLOW, POSTGRES_* | db | ✅ |
| REDIS_URL, CELERY_BROKER_URL, CELERY_RESULT_BACKEND, CELERY_WORKER_CONCURRENCY, REDIS_PASSWORD | worker/cache | ✅ |
| META_APP_ID, META_APP_SECRET, META_GRAPH_API_VERSION, META_REDIRECT_URI, META_WEBHOOK_VERIFY_TOKEN, META_WEBHOOK_APP_SECRET | meta client/oauth/webhooks | ✅ |
| META_ADS_ACCESS_TOKEN | ads module | ✅ |
| AI_PROVIDER, AI_API_KEY, AI_MODEL, AI_FALLBACK_PROVIDER, AI_FALLBACK_API_KEY | ai/registry | ✅ |
| IMAGE_PROVIDER, IMAGE_API_KEY, IMAGE_MODEL | media/image_service | ✅ |
| TELEGRAM_BOT_TOKEN, TELEGRAM_WEBHOOK_SECRET, TELEGRAM_ALLOWED_USER_IDS, TELEGRAM_API_BASE | telegram | ✅ |
| STORAGE_BACKEND, STORAGE_ENDPOINT, STORAGE_BUCKET, STORAGE_ACCESS_KEY, STORAGE_SECRET_KEY, STORAGE_REGION, LOCAL_MEDIA_DIR | media/storage | ✅ (S3 path needs boto3 — G3) |
| EMAIL_BACKEND, SMTP_HOST, SMTP_PORT, SMTP_USERNAME, SMTP_PASSWORD, SMTP_USE_TLS, EMAIL_FROM | email | ✅ |
| LOG_LEVEL | logging | ✅ |
| SENTRY_DSN | **placeholder — no sentry-sdk (G4)** | ⚠️ |
| BILLING_PROVIDER, BILLING_API_KEY, BILLING_WEBHOOK_SECRET | **placeholder — billing disabled** | ⚠️ |
| API_PORT, WEB_PORT | docker-compose | ✅ |

## Variables referenced by the brief but NOT in the implementation

| Variable | Verdict |
|---|---|
| `META_AD_ACCOUNT_ID` | Not used — the ads module discovers accounts from the token (`/ads/status`, `/ads/accounts`). Optional convenience; do not add without code change. |
| `OPENAI_API_KEY` / `OPENAI_TEXT_MODEL` / `OPENAI_IMAGE_MODEL` | Equivalent existing names are `AI_API_KEY`/`AI_MODEL` and `IMAGE_API_KEY`/`IMAGE_MODEL`. Use the existing names; do not duplicate. |
| `AI_COMPAT_BASE_URL` | **Used by code** (`ai/providers.py` custom backend) but missing from .env.example → add below. |
| `GOOGLE_MAPS_API_KEY` | No code reads it. Only add if/when Maps integration is built. |
| `RESEND_API_KEY` | Email goes through **SMTP**, so Resend is configured via SMTP_* — no API key needed unless you switch the backend to Resend's REST API. |
| `AFRICASTALKING_*`, `TURNSTILE_*` | Not implemented. Add only with implementation. |

## Recommended additions (implemented code, currently undocumented)

```
AI_COMPAT_BASE_URL=
MEDIA_S3_ENABLED=        # check media/storage driver switch name at implementation time
```

## Complete production template

See `assessment/.env.example` (full, comment-free values, all implemented variables). Production boot hard-fails without: `JWT_SECRET_KEY`, `SECRET_KEY`, `ENCRYPTION_KEY`, a `DATABASE_URL` without `change_me`; warns without `SECURE_COOKIES=true`; disables docs/OpenAPI; requires `APP_ENV=production`.
