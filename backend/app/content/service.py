"""Content generation pipeline.

Strategy → copywriting → hashtags → deterministic QC → (optional) semantic QC.
Facts rule: only the brief/brand's verified facts may be asserted; the
provider prompts enforce this and rule checks catch placeholders.
"""

import hashlib
import json

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai import quality
from app.ai.interfaces import AIProviderUnavailable
from app.ai.registry import get_registry
from app.content.models import AIUsage, ContentKind, ContentStatus, GeneratedContent
from app.core.logging import get_logger

log = get_logger(__name__)

FORMAT_INSTRUCTIONS = {
    "text": "A text-only update: single short caption, no links needed.",
    "link_post": "A short caption that introduces and adds context to one link (include exactly one URL from the brief).",
    "image_post": "A caption for an image post; describe VisualType briefly in [brackets] at the start.",
    "event_announcement": "An announcement for an event: what, when, where (only facts supplied), and one CTA.",
    "educational": "An educational post: one clear tip or fact, 2-4 short paragraphs max.",
    "promotional": "A promotional post: clear offer, CTA; do not invent discounts or prices.",
}


def _system_prompt() -> str:
    return (
        "You are a professional social media copywriter for a business Facebook Page. "
        "Follow the brand tone and content pillars. HARD RULES: "
        "(1) assert ONLY facts present in the supplied verified facts - never invent prices, "
        "testimonials, dates, addresses or statistics; (2) forbid engagement-bait that promises "
        "fan growth or rewards for sharing; (3) hyperlocal rule: only reference places, events, "
        "businesses, prices, statistics or community facts supplied in the brief or verified_facts - "
        "never invent local events, local statistics, other businesses, prices or community facts; "
        "(4) output strict JSON with keys "
        '{"caption": str, "hashtags": [str], "rationale": str, "visual_brief": str|null}. '
        "Caption under 800 characters. Hashtags 3-8, lowercase, no duplicates."
    )


def _user_prompt(brief: dict, brand: dict, strategy: dict | None, post_format: str) -> str:
    payload = {
        "brief": brief,
        "brand_profile": brand,
        "content_strategy": strategy or {},
        "format_instructions": FORMAT_INSTRUCTIONS.get(post_format, FORMAT_INSTRUCTIONS["text"]),
    }
    return json.dumps(payload, ensure_ascii=False)


async def generate_post_content(
    db: AsyncSession,
    *,
    organization_id,
    page_id,
    user_id,
    brief: dict,
    brand_profile: dict,
    content_strategy: dict | None,
    post_format: str = "text",
    extra_hashtags: list[str] | None = None,
) -> dict:
    """Generate content for one post; runs on approvals pipeline stages."""
    registry = get_registry()
    text_provider = registry.text  # raises AIProviderUnavailable if unconfigured

    validated_brief = {
        "topic": (brief.get("topic") or "")[:500],
        "objective": (brief.get("objective") or "engagement")[:80],
        "audience": (brief.get("audience") or "")[:500],
        "tone": (brief.get("tone") or brand_profile.get("tone") or "professional")[:120],
        "language": (brief.get("language") or "en")[:16],
        "links": [link[:400] for link in (brief.get("links") or [])][:3],
        "verified_facts": {str(k)[:80]: str(v)[:400] for k, v in (brief.get("verified_facts") or {}).items()},
        "product_details": (brief.get("product_details") or "")[:1000],
        "campaign_objective": brief.get("campaign_objective"),
        "campaign_id": brief.get("campaign_id"),
        "page": brief.get("page"),
    }

    system_prompt = _system_prompt()
    user_prompt = _user_prompt(validated_brief, brand_profile, content_strategy, post_format)

    result = await text_provider.generate_text(system_prompt, user_prompt)
    parsed = _extract_first_json(result.get("text", ""))
    caption = (parsed.get("caption") or "").strip()
    hashtags = [str(tag)[:60] for tag in (parsed.get("hashtags") or [])][:12]
    rationale = (parsed.get("rationale") or "")[:1000]
    visual_brief = parsed.get("visual_brief")

    if not caption:
        raise RuntimeError("Provider produced empty caption")

    # Deterministic extra hashtags (e.g. operator-entered location tags) are
    # merged before QC so the persisted row matches what callers see.
    if extra_hashtags:
        for tag in extra_hashtags:
            tag = str(tag)[:60]
            if tag and tag.lower() not in {h.lower() for h in hashtags}:
                hashtags.append(tag)
        hashtags = hashtags[:12]

    # Seed hash pool from recent content on this org (duplicate detection)
    recent = (
        await db.execute(
            select(GeneratedContent.content_hash)
            .where(
                GeneratedContent.organization_id == organization_id,
                GeneratedContent.content_hash.is_not(None),
                GeneratedContent.deleted_at.is_(None),
            )
            .order_by(GeneratedContent.created_at.desc())
            .limit(200)
        )
    ).scalars().all()
    existing_hashes = {h for h in recent if h}
    qc = quality.quality_check(
        caption, hashtags, brief=validated_brief, brand=brand_profile, existing_hashes=existing_hashes
    )

    semantic_qc = None
    try:
        evaluator = registry.quality
        semantic_qc = await evaluator.evaluate(caption, validated_brief, brand_profile)
    except AIProviderUnavailable as exc:
        log.info("semantic QC unavailable: %s", exc)

    content = GeneratedContent(
        organization_id=organization_id,
        page_id=page_id,
        author_user_id=user_id,
        kind=ContentKind.POST,
        status=ContentStatus.DRAFT,
        body=caption,
        hashtags=hashtags,
        language=validated_brief["language"],
        ai_provider=getattr(text_provider, "provider_name", None),
        ai_model=getattr(text_provider, "model_name", None),
        generation_meta={
            "rationale": rationale,
            "visual_brief": visual_brief,
            "format": post_format,
            "qc": qc,
            "semantic_qc": semantic_qc,
        },
        brief=validated_brief,
    )
    content.content_hash = qc["content_hash"]
    db.add(content)
    await db.flush()

    usage = result.get("usage") or {}
    db.add(
        AIUsage(
            organization_id=organization_id,
            user_id=user_id,
            content_id=content.id,
            usage_kind="text",
            provider=content.ai_provider,
            model=content.ai_model,
            prompt_tokens=usage.get("prompt_tokens"),
            completion_tokens=usage.get("completion_tokens"),
        )
    )
    await db.flush()

    return {
        "content_id": str(content.id),
        "caption": caption,
        "hashtags": hashtags,
        "rationale": rationale,
        "visual_brief": visual_brief,
        "qc": qc,
        "semantic_qc": semantic_qc,
        "status": content.status.value,
    }


def _extract_first_json(text: str) -> dict:
    from app.ai.providers import extract_json_object

    return extract_json_object(text) or {}
