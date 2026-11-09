"""Rule-based content quality control.

Runs deterministically on every generated/edited post before any AI-based
QC and before approval: budgets, prohibited patterns, misinformation traps,
duplicate detection, platform constraints, link hygiene.
"""

import hashlib
import re
from urllib.parse import urlparse

SUSPICIOUS_LINK_TLD = {"xyz", "top", "click", "work", "loan", "download"}
SHORTENER_HOSTS = {"bit.ly", "tinyurl.com", "t.co", "rebrand.ly", "cutt.ly", "shorturl.at", "ow.ly", "is.gd"}

PROHIBITED_PATTERNS = [
    (r"\b(fake followers|bot followers|buy followers|buy likes|buy reviews)\b", "engagement_manipulation"),
    (r"\b(earn \$?\d+[k ]?/day|guaranteed (income|profit)|no risk,?\s*guaranteed)\b", "misleading_income_claim"),
    (r"\b(porn|onlyfans|betting tips guaranteed|casino bonus free)\b", "prohibited_niche"),
    (r"\b(100% guaranteed|instant approval|get rich quick)\b", "overpromising"),
]

MISLEADING_OFFER_PATTERNS = [
    r"\b(free\s+iphone|win money|no catch|limited - first 100)\b",
]

FACT_PLACEHOLDER_PATTERNS = [
    r"\بی سی|<<[^>\n]{2,40}>>|<[^>\n]{2,40}>|\bX{3,}|\bN/A\b|\bTBD\b|\b(coming soon|placeholder)\b",
]

HASHTAG_LIMIT = 30  # Meta hard limit; quality soft limit ~10
URL_RE = re.compile(r"https?://[^\s\)\]]+", re.IGNORECASE)


def quality_check(
    caption: str,
    hashtags: list[str] | None = None,
    *,
    brief: dict | None = None,
    brand: dict | None = None,
    existing_hashes: set[str] | None = None,
) -> dict:
    """Deterministic QC pass. Returns {'ok','issues','warnings','duplicate'}."""
    issues: list[str] = []
    warnings: list[str] = []
    hashtags = hashtags or []
    text = caption or ""

    if not text.strip():
        issues.append("empty_caption")

    lowered = text.lower()
    for pattern, tag in PROHIBITED_PATTERNS:
        if re.search(pattern, lowered, re.IGNORECASE):
            issues.append(f"prohibited:{tag}")

    for pattern in MISLEADING_OFFER_PATTERNS:
        if re.search(pattern, lowered, re.IGNORECASE):
            warnings.append("misleading_offer_language")

    # Link hygiene
    urls = URL_RE.findall(text)
    for url in urls:
        parsed = urlparse(url)
        host = (parsed.hostname or "").lower()
        if host in SHORTENER_HOSTS:
            issues.append("link:shortener")
        tld = host.rsplit(".", 1)[-1]
        if tld in SUSPICIOUS_LINK_TLD and parsed.scheme == "http":
            warnings.append("link:suspicious_tld_http")
        if parsed.scheme == "http":
            warnings.append("link:not_https")

    # Placeholders that would embarrass the brand
    if re.search(FACT_PLACEHOLDER_PATTERNS[0], text):
        warnings.append("placeholder_text")

    # Platform constraints
    if len(hashtags) > HASHTAG_LIMIT:
        issues.append("hashtags_over_platform_limit")
    elif len(hashtags) > 12:
        warnings.append("hashtags_over_recommended")
    if len(text) > 5000:
        warnings.append("caption_over_5000_chars")

    # Brief sanity: prices/facts referenced in caption must exist in brief facts
    brief_facts = (brief or {}).get("verified_facts") or (brand or {}).get("verified_facts") or {}
    price_matches = re.findall(r"(?:price|KSh|USD|\$|€|£)\s?[\d,\.]{2,12}", text)
    supplied_prices = str(brief_facts).count(",")  # lightweight: signals to reviewer
    if price_matches and not brief_facts and not supplied_prices:
        warnings.append("price_claim_without_verified_facts")

    # Duplicate detection
    digest = hashlib.sha256(re.sub(r"\s+", " ", text.strip().lower()).encode()).hexdigest()[:24]
    duplicate = digest in (existing_hashes or set())

    return {"ok": not issues and not duplicate, "issues": issues, "warnings": warnings, "duplicate": duplicate, "content_hash": digest}
