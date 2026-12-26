# Security Audit Summary

Based on the live penetration/audit session (evidence in git `97936a6` audit fixes) plus this read-only inspection. No secrets were printed at any point.

## Verified controls (live probes, all passing)

| Control | Evidence |
|---|---|
| Authentication | All protected endpoints 401 unauthenticated; JWT + Argon2; refresh flow |
| Tenant isolation | Cross-org probes on 8 endpoints → 403; forged PATCH left data unchanged |
| OAuth token encryption | Fernet (`v1:` prefix), never plaintext; verification tokens hashed at rest (irreversible in DB) |
| Token leakage | Zero token strings in 2h of logs; tokens never sent to browser |
| Webhook integrity | Meta: wrong verify token → 403, unsigned POST → 403, X-Hub-Security-256 HMAC + `hmac.compare_digest`; Telegram: forged secret-token → 403 |
| Rate limiting | 25 rapid logins → 401×19 then 429×6 (Redis fixed-window); fail-open only on Redis blips (logged) |
| Injection | SQLi payload stored literally (parameterized ORM); users table intact |
| XSS | API returns JSON; React escapes; security headers (`X-Content-Type-Options`, `X-Frame-Options: DENY`, `Referrer-Policy`, CSP `default-src 'none'`) |
| Secrets management | `.env` gitignored; secrets only server-side; production boot refuses default/weak keys; docs disabled in prod |
| Upload validation | Media upload: content-type + size limits; image fetch SSRF-guarded (private/loopback blocked, host allowlist) |
| Audit logging | Destructive/sensitive actions recorded (`core/audit.py`) |
| Ad-spend safety | Launch requires approval + budget confirmation + spending limit + `billing_manage`; created PAUSED; pause-all endpoint |
| Network exposure | Postgres/Redis bound to 127.0.0.1 on host |

## Findings / recommendations

| # | Severity | Finding | Recommendation |
|---|---|---|---|
| S1 | Medium (prod) | API/web bound 0.0.0.0 (fine for dev) | Terminate behind HTTPS reverse proxy; never expose DB/Redis ports |
| S2 | Medium | sentry-sdk not wired (G4) — blind error detection | Add sentry-sdk before production |
| S3 | Medium | Graph v21.0 hardcode in ads client (G1) | Parametrize with `settings.META_GRAPH_API_VERSION`; removed Jan 2027 |
| S4 | Low | R2 storage driver requires boto3, absent from requirements (G3) | Add `boto3` pin when enabling R2 |
| S5 | Low | No bot protection on register (rate limiting only) | Optional: Cloudflare Turnstile |
| S6 | Info | Backup/restore verified earlier (custom-format dump, scratch restore, 25 tables) | Schedule `scripts/backup.sh` via cron in prod; back up media volume separately |
| S7 | Info | No CSRF token (JWT header auth, state-changing via API) | Acceptable for header-token API + SameSite cookies; keep `SECURE_COOKIES=true` in prod |

## Secrets-handling rules for you (account creation phase)

- Create credentials in each provider's dashboard; paste into `.env` only; never into chat, screenshots, or git.
- Rotate `JWT_SECRET_KEY`/`SECRET_KEY`/`ENCRYPTION_KEY` when moving to production (rotating ENCRYPTION_KEY invalidates stored OAuth tokens — rotate once before first real connection).
- Meta App Secret, System User token, SMTP password: treat as production secrets; the app only reads them server-side.
