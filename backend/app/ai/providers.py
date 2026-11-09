"""Concrete AI providers.

Currently: OpenAI-compatible chat completions (openai, and any compatible
endpoint), used for text generation, classification, replies and QC. The
HTTP surface is implemented directly with httpx so additional providers
(anthropic, groq, custom gateways) only need a new class here.

Secretsare only read from settings; never logged.
"""

import json
from typing import Any
from urllib.parse import urljoin

import httpx

from app.ai.interfaces import (
    AIProviderUnavailable,
    Classification,
    CLASSIFICATION_CATEGORIES,
    GeneratedPost,
    GeneratedReply,
    QualityEvaluator,
    TextProvider,
)
from app.core.config import settings

OPENAI_BASE = "https://api.openai.com/v1"

PROVIDER_BACKENDS = {
    "openai": OPENAI_BASE,
    "groq": "https://api.groq.com/openai/v1",
    "custom": "",  # requires AI_COMPAT_BASE_URL env
}


class OpenAICompatibleTextProvider(TextProvider):
    provider_name = "openai_compatible"

    def __init__(self, api_key: str, model: str, *, base_url: str | None = None, name: str = "openai"):
        if not api_key:
            raise AIProviderUnavailable(f"{name}: API key not configured")
        self.provider_name = name
        self.model_name = model
        self.api_key = api_key
        self.base_url = (base_url or PROVIDER_BACKENDS.get(name, OPENAI_BASE)) or OPENAI_BASE

    async def generate_text(self, system_prompt: str, user_prompt: str) -> dict[str, Any]:
        payload = {
            "model": self.model_name,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            "temperature": 0.7,
            "max_tokens": 1200,
        }
        url = urljoin(self.base_url.rstrip("/") + "/", "chat/completions")
        async with httpx.AsyncClient(timeout=60) as client:
            res = await client.post(
                url,
                json=payload,
                headers={"Authorization": f"Bearer {self.api_key}"},
            )
        if res.status_code in (401, 403):
            raise AIProviderUnavailable(f"{self.provider_name}: invalid API key ({res.status_code})")
        if res.status_code >= 500:
            raise RuntimeError(f"{self.provider_name}: transient provider error {res.status_code}")
        body = res.json()
        if res.status_code >= 400:
            raise RuntimeError(f"{self.provider_name}: request rejected: {str(body)[:300]}")
        choice = (body.get("choices") or [{}])[0]
        text = (choice.get("message") or {}).get("content") or ""
        return {"text": text, "usage": body.get("usage", {})}


class OpenAICompatibleQualityEvaluator(QualityEvaluator):
    def __init__(self, text_provider: TextProvider):
        self._tp = text_provider

    async def evaluate(self, caption, brief, brand) -> dict[str, Any]:
        system = (
            "You are a cautious content quality reviewer for a business's social media. "
            "Report ONLY issues you are confident about. In particular flag FABRICATED facts, "
            "prices, testimonials or addresses not present in the supplied brief/brand facts. "
            'Reply with strict JSON: {"ok": bool, "issues": [..], "score": 0..1}'
        )
        user = json.dumps({"caption": caption, "brief": brief, "brand": brand}, ensure_ascii=False)
        try:
            result = await self._tp.generate_text(system, user)
        except Exception as exc:
            # QC is advisory-only: surface the failure but never block content silently
            return {"ok": True, "issues": [f"semantic QC skipped: {exc.__class__.__name__}"], "score": 0.5}
        text = result.get("text", "") or ""
        parsed = extract_json_object(text)
        if parsed is None:
            return {"ok": True, "issues": ["semantic QC could not parse provider output"], "score": 0.5}
        return {
            "ok": bool(parsed.get("ok", True)),
            "issues": list(parsed.get("issues", []))[:20],
            "score": float(parsed.get("score", 0.5)),
        }


class OpenAICompatibleCommentClassifier:
    provider_name = "openai_compatible"

    def __init__(self, text_provider: TextProvider):
        self._tp = text_provider

    async def classify(self, text: str, context: str = "") -> Classification:
        system = (
            "Classify this customer interaction for a business Page. Choose exactly one "
            f"category from: {', '.join(CLASSIFICATION_CATEGORIES)}. "
            'Reply with strict JSON: {"category": "...", "confidence": 0..1, "reasoning": "..."}'
        )
        user = json.dumps({"text": text, "context": context}, ensure_ascii=False)
        result = await self._tp.generate_text(system, user)
        parsed = extract_json_object(result.get("text", "")) or {}
        category = parsed.get("category", "other")
        if category not in CLASSIFICATION_CATEGORIES:
            category = "other"
        try:
            confidence = max(0.0, min(1.0, float(parsed.get("confidence", 0.5))))
        except (TypeError, ValueError):
            confidence = 0.5
        return Classification(category=category, confidence=confidence, reasoning=parsed.get("reasoning", ""))


class OpenAICompatibleReplyGenerator:
    provider_name = "openai_compatible"

    def __init__(self, text_provider: TextProvider):
        self._tp = text_provider

    async def generate_reply(
        self, *, comment_text, context, brand_profile, verified_facts, tone, conversation_history=None
    ) -> GeneratedReply:
        system = (
            "You are the community manager for a business Page. Draft one customer reply. "
            "STRICT RULES: use ONLY the supplied verified facts for anything factual; "
            "do not invent prices, dates, availability or policies; if a fact is unknown, "
            "invite the customer to a suitable contact channel instead. Keep it warm, "
            "human, concise (under 80 words) and appropriate for public view."
        )
        user = json.dumps(
            {
                "comment": comment_text,
                "context": context,
                "verified_facts": verified_facts,
                "brand_tone": tone,
                "brand_profile": brand_profile,
                "conversation_history": conversation_history or [],
                "output_format": {'{"reply_text": "...", "confidence": 0..1}'},
            },
            ensure_ascii=False,
        )
        result = await self._tp.generate_text(system, user)
        parsed = extract_json_object(result.get("text", "")) or {}
        reply = (parsed.get("reply_text") or "").strip()
        try:
            confidence = max(0.0, min(1.0, float(parsed.get("confidence", 0.5))))
        except (TypeError, ValueError):
            confidence = 0.5
        return GeneratedReply(reply_text=reply, confidence=confidence, meta={"provider": self.provider_name})


def extract_json_object(text: str) -> dict | None:
    """Extract the first JSON object from assistant output."""
    if not text:
        return None
    start = text.find("{")
    end = text.rfind("}")
    if start == -1 or end <= start:
        return None
    candidate = text[start : end + 1]
    try:
        return json.loads(candidate)
    except ValueError:
        return None
