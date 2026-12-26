# Integration Roadmap

## Dependency map

```
Meta App (APP_ID/SECRET)
 ├── Facebook Login → Page connect/discover/publish/insights/comments/webhooks
 └── Business Manager → System User token → Marketing API (geo ads)
AI API key → content generation → approvals → publishing (needs Meta)
SMTP (Resend/Brevo) → email verification → user registration (blocks all prod signup)
Telegram token → notifications (depends on publishing/approvals events)
R2 creds → media storage (optional; local works)
Maps key → location UX (optional)
Sentry DSN → error monitoring (independent)
```

## Recommended order (adjusted from your draft based on actual architecture)

1. **SMTP email first** (Resend/Brevo) — nothing in production works without verified signup; 10 minutes.
2. **Meta app + Facebook Login** — longest lead time (App Review). Create day 1, run test-mode while review is pending.
3. **Meta Pages permissions + App Review submission** — record screencasts from the working UI.
4. **AI provider key** (Groq free tier or OpenAI) — unlocks content pipeline immediately, independent of Meta.
5. **Infrastructure secrets** (JWT/ENCRYPTION keys, DB password, CORS, HTTPS) — no third-party account needed.
6. **Cloudflare R2** — only when you outgrow local media storage (add boto3 first, G3).
7. **Telegram bot** — 15 minutes; wire webhook after public URL exists.
8. **Sentry** — before first real users.
9. **Google Maps** — only if free-text locations prove insufficient (not implemented).
10. **Africa's Talking** — only if SMS is a requirement (not implemented).
11. **Meta Marketing API (ads)** — last: needs Business Manager, System User token, and ideally the Marketing API access-tier upgrade. All safety gates already implemented.

## Pre-production checklist

- [ ] Fix G1: parametrize ads Graph version (`backend/app/ads/meta_client.py:20`) — **before Jan 21, 2027**
- [ ] Fix G2: set `IMAGE_MODEL` to a current model (gpt-image-1 retired Oct 2026)
- [ ] Fix G3: add `boto3` to requirements.txt when enabling R2
- [ ] Fix G4: wire sentry-sdk (backend + optionally web)
- [ ] Set `APP_ENV=production`, `APP_DEBUG=false`, `SECURE_COOKIES=true`
- [ ] Generate fresh `JWT_SECRET_KEY`, `SECRET_KEY`, `ENCRYPTION_KEY`, strong DB password
- [ ] `CORS_ORIGINS` + `FRONTEND_URL` = your HTTPS domain
- [ ] HTTPS reverse proxy; DB/Redis not publicly exposed
- [ ] Alembic `upgrade head` in deploy pipeline; `alembic check` clean
- [ ] `scripts/backup.sh` cron + one verified restore
- [ ] Meta App Review approved (or run with test users until then)
- [ ] End-to-end acceptance: connect real Page → generate → approve → schedule → verify published post ID → reply to real comment (§15 flow from the audit)

## Testing & verification plan (per integration, when creds arrive)

| Integration | Test | Success evidence |
|---|---|---|
| OAuth | connect test-user account | `/auth/me` shows account; tokens Fernet-encrypted in DB |
| Pages | discover + select your Page | Page row with real external_page_id |
| Publishing | schedule post → worker → Graph readback (already implemented) | real post ID + `verification.verified: true` |
| Images | generate graphic → publish photo post | Graph media id |
| Comments | real comment → inbox → AI suggest → approve → reply published | reply visible on Facebook |
| Webhooks | Meta webhook delivery (needs public URL) | signed events ingest 200 |
| Ads | draft → approve → confirm budget → launch PAUSED → activate with tiny budget | ad status from Meta, metrics source=verified |
| AI | generate with hyperlocal brief | content respects no-fabrication rule |
| Telegram | approval notification to your chat id | message received |
| Email | register real email | verification link delivered |
| R2 | upload asset | object in bucket, served via signed URL |
| Rate limits/token expiry | force expired token | honest "reconnect required", no crash |
