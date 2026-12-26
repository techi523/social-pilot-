# Third-Party Services Register

All pricing verified November 2026 from official pages; re-check at setup time.

## Register

| Provider | Registration URL | Dashboard | Docs | Purpose in SocialPilot AI | Required? | Credentials | Permissions/Scopes | Est. cost | Setup complexity | Integration status | Outstanding |
|---|---|---|---|---|---|---|---|---|---|---|---|
| **Meta for Developers** | developers.facebook.com/apps/create | developers.facebook.com/apps | developers.facebook.com/docs/graph-api | OAuth login, multi-Page connect/discover, publish text+images, insights, comments, webhooks | **REQUIRED** | META_APP_ID, META_APP_SECRET | see META_PERMISSIONS.md | Free | Medium (App Review days–weeks) | Implemented (`integrations/meta/`), BLOCKED on creds | App Review; G1 version fix |
| **Meta Marketing API** | (same app) | business.facebook.com/settings | developers.facebook.com/documentation/ads-commerce/marketing-api | Geo-targeted campaigns, budgets, insights, pause controls | Optional | META_ADS_ACCESS_TOKEN (System User token) | ads_management, ads_read | Free (ad spend is yours, owner-controlled) | Medium | Implemented (`ads/`), BLOCKED on token | Marketing API access tier upgrade; G1 |
| **OpenAI** (or Groq) | platform.openai.com/api-keys | platform.openai.com | developers.openai.com/api/docs | Captions, local strategies, comment classification, reply suggestions, recommendations | **REQUIRED** (core product) | AI_API_KEY | — | Text ≈ $0.10–0.60 / 1M tokens (see costs below) | Low | Implemented (`ai/providers.py`, OpenAI-compatible) | None (model name configurable) |
| **OpenAI Images** (same key) | — | — | developers.openai.com/api/docs/guides/image-generation | Promotional graphics | Optional | IMAGE_API_KEY (same org) | — | ≈ $0.006–0.21 per image (quality-dependent) | Low | Implemented (`media/image_service.py`) | Set IMAGE_MODEL to a current model (gpt-image-1 retired Oct 2026) |
| **Groq** (text alternative, free tier) | console.groq.com/keys | console.groq.com | console.groq.com/docs | Cheaper AI text provider, supported backend | Optional | AI_API_KEY | — | Free tier available | Low | Implemented backend `groq` | None |
| **Resend** (SMTP/API email) | resend.com | app.resend.com | resend.com/docs | Verification, password reset, security alerts | **REQUIRED** (prod) | SMTP_HOST/USERNAME/PASSWORD (use Resend SMTP) | verify sending domain | Free 3,000/mo (100/day cap) → Pro $20/mo | Low | SMTP backend implemented (`notifications/email.py`) | Domain verification |
| **Telegram Bot API** | t.me/BotFather (in Telegram) | — | core.telegram.org/bots/api | Approval/error/performance notifications | Optional (recommended) | TELEGRAM_BOT_TOKEN, TELEGRAM_WEBHOOK_SECRET | — | Free | Low (15 min) | Implemented (`telegram/`), BLOCKED on token | Register webhook |
| **Cloudflare R2** | dash.cloudflare.com | dash.cloudflare.com | developers.cloudflare.com/r2 | Media/graphics storage (S3 API, zero egress) | Optional (local storage works) | STORAGE_ACCESS_KEY, STORAGE_SECRET_KEY, STORAGE_ENDPOINT | R2 token w/ Object Read & Write | 10 GB free tier; $0.015/GB-mo after | Low | Implemented (`media/storage.py` S3 driver) | **boto3 dependency missing (G3)** |
| **Google Maps Platform** | console.cloud.google.com | console.cloud.google.com | developers.google.com/maps/documentation | Location autocomplete/validation, coordinates | Optional (not implemented) | GOOGLE_MAPS_API_KEY | Places API enabled | $200/mo credit; ~$17/1k autocomplete after | Medium | **NOT implemented** — locations are honest free-text | Build if geo UX needs it |
| **Sentry** | sentry.io | sentry.io | docs.sentry.io | Error monitoring backend+frontend | Recommended | SENTRY_DSN | — | Free 5k errors/mo | Low | **NOT implemented** — env placeholder only (G4) | Add sentry-sdk + init |
| **Cloudflare Turnstile** | dash.cloudflare.com (Turnstile) | dash.cloudflare.com | developers.cloudflare.com/turnstile | Bot protection on register/login | Optional | TURNSTILE_SITE_KEY, TURNSTILE_SECRET_KEY | — | Free | Medium (frontend widget + backend siteverify) | **NOT implemented** | Rate limiting already covers basic abuse |
| **Africa's Talking** | africastalking.com | account.africastalking.com | developers.africastalking.com | Kenyan SMS notifications | Optional (not implemented) | AFRICASTALKING_USERNAME, AFRICASTALKING_API_KEY | — | ~KES 0.80/SMS baseline, volume-negotiated | Medium | **NOT implemented** | Decide if SMS needed (email+Telegram may suffice) |
| **IntaSend / Pesapal** | intasend.com / pesapal.com | — | docs.intasend.com / developer.pesapal.com | Future SaaS subscriptions | **Not needed yet** | — | — | % + fixed per txn | High | **NOT implemented** (BILLING_* placeholder disabled) | Defer until monetization |

## You must personally create these accounts

1. **Meta developer** account (personal FB account required) → App → Business Manager (free)
2. **OpenAI** (or Groq) account + payment method
3. **Resend** (or Brevo/Zoho) account + your sending domain (DNS records)
4. **Telegram** — 2-minute BotFather chat (free)
5. Optional: Cloudflare (R2 + Turnstile), Google Cloud, Sentry, Africa's Talking

## Verified cost notes (Nov 2026)

- **OpenAI text:** GPT-6 Luna $0.10/$0.50 per 1M in/out (recommended); gpt-4o-mini $0.15/$0.60 (leaves API Jan 14, 2027); gpt-5-nano $0.05/$0.40. 100 posts/mo ≈ **<$1**.
- **OpenAI images:** gpt-image-2.x — $5/M text-in, $8/M image-in, $30/M image-out. Per 1024×1024 image: low ~$0.006, medium ~$0.03–0.05, high ~$0.13–0.21. gpt-image-1 retired Oct 23, 2026; gpt-image-1-mini/1.5 retire Dec 1, 2026. 100 images/mo at medium quality ≈ **$3–5**.
- **Resend:** Free 3,000/mo, hard 100/day cap (a signup burst hits it); Pro $20/50k; overage $0.90/1k. If >100 verification emails/day expected, go Pro before launch.
- **R2:** free 10 GB-month + 1M writes + 10M reads/mo; after: $0.015/GB-mo, writes $4.50/M, reads $0.36/M, egress always free. Media at your scale ≈ **$0–3/mo**.
- **Telegram, Turnstile, Sentry (free tier), Meta APIs:** free.
- **Marketing API access tier (2026 rename):** "Limited access" = 500 API calls / 15 days; upgrade to Full access is auto-approved at ≥500 calls/15 days with error rate <15% (rolling 500-request window). Plan for the upgrade application once ads go live.

## Meta platform-policy compliance (verified against source)

- No fake profiles/followers/likes/comments — code has no such mechanisms; engagement is organic-only + owner-approved ads.
- AI content carries a no-fabrication system prompt; v27.0's new `is_ai_generated` post-edit disclosure parameter is an optional future compliance feature worth adopting.
- Automatic publishing never bypasses human approval (approvals gate; ads additionally gated by budget confirmation + spending limits).
- Page creation: API-restricted; assisted manual flow with honest messaging (no fake success).
- No unsolicited bulk messaging; inbox replies are human-approved; FAQ auto-replies are opt-in with quiet hours and rate limits.
