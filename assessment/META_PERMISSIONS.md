# Meta Permissions & Requirements Matrix

Verified against Meta Graph API / Marketing API changelog v27.0 (Nov 2026) and the code's actual Graph calls.

## Operations → permissions (exactly what the code calls)

| Operation (code path) | Graph endpoint used | Permission required | Access level | App Review? |
|---|---|---|---|---|
| OAuth login | `/oauth/access_token`, `/debug_token` | (public) | — | No |
| Discover accessible Pages | `GET /me/accounts` | `pages_show_list` | Standard | **Yes (Advanced/Full access)** |
| Page identity/metadata | `GET /{page}` | `pages_read_engagement` | Standard | **Yes** |
| Publish text post | `POST /{page}/feed` | `pages_manage_posts` | Standard | **Yes** |
| Publish photo/image | `POST /{page}/photos` | `pages_manage_posts` | Standard | **Yes** |
| Read engagement/insights | `GET /{page}/insights` | `read_insights` | Standard | **Yes** |
| Read comments | `GET /{post}/comments` | `pages_read_engagement` | Standard | **Yes** |
| Reply to comments | `POST /{comment}/comments` | `pages_manage_engagement` (only if code replies as Page — current design replies via user-approved flow; confirm at live test) | Standard | **Yes** |
| Page webhooks (feed, comments) | `GET/POST /integrations/webhooks/meta` | `pages_manage_metadata` (+ app subscribed to `page`, `feed`, `comments` fields) | Standard | **Yes** |
| Business Manager-owned Pages | page discovery + tokens | `business_management` | Standard | **Yes** |
| Marketing API (campaigns, adsets, geo targeting, budgets, insights, pause) | `/{ad-account-id}/campaigns|adsets|insights`, `/{campaign-id}` | `ads_management`, `ads_read` (token from Business Manager **System User** with ad-account access) | Marketing API Access Tier: Limited (500 calls/15d) → Full access application | Token: no; **Full access tier: application** |
| Page creation via API | `POST /{user-id}/accounts` | **Restricted**: only test users / Partner-allowlisted apps. Our Page Factory reports this honestly and provides the assisted-manual flow | — | Not available to standard apps |

## Required permission list (copy into App Review submission)

```
pages_show_list
pages_read_engagement
pages_manage_posts
pages_manage_metadata
read_insights
business_management        (only if managing Business Manager-owned Pages)
pages_manage_engagement    (only for Page-identity comment replies)
```

Marketing API (separate system-user token, not OAuth scope):
```
ads_management
ads_read
```

## Review & eligibility requirements

1. **Business verification** of your Meta Business Manager (business.facebook.com/settings → Security Center) — required for Advanced/Full access.
2. **Privacy policy URL**, app icon, data-deletion callback/URL — required for App Review.
3. **Screencast** for each permission showing the in-app flow (our UI already implements the flows to record).
4. **Marketing API Access Tier** (renamed May 2026): starts Limited (500 calls / 15 days, error rate <15% rolling 500 requests); Full access auto-approval threshold lowered to 500 calls / 15 days — apply from App Dashboard → Marketing API.
5. **Test mode first:** while in Development mode the app works with your own Pages and app **test users** (Roles → Test users) — no review needed. Recommended path: build + verify everything with test users, submit review in parallel.

## v27.0 (Nov 4, 2026) notes that affect this project

- **`is_ai_generated` disclosure param** on `POST /{post-id}` — optional AI-content disclosure; consider surfacing in the approval UI.
- **New apps cannot use** multi-ID requests, date/time formatting, HTTP method override, field aliases, JSONP, async batch — our code uses none of these.
- **Deprecated metrics** (`total_video_consumption_rate`, 3-second viewers) — analytics module already guards deprecated metric names.
- **Lookalike audiences** can no longer take a location in spec (inherit from adsets) — our geo targeting is adset-level `geo_locations`, unaffected.
- **Graph v21.0 removed Jan 21, 2027** — fix G1 (`ads/meta_client.py` hardcode) before then.

## Explicitly NOT available / NOT done

- Creating Pages via API for real users (Partner-allowlist only) → assisted-manual creation flow (implemented, honest).
- Manufacturing followers/likes/comments/engagement pods → not implemented, violates Platform ToS; never will be.
- Unapproved ad spend → launch requires approval + budget confirmation + spending limit (implemented).
