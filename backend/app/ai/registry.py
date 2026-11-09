"""AI provider registry: build the configured provider graph from settings."""

from functools import lru_cache

from app.ai.interfaces import (
    AIProviderUnavailable,
    CommentClassifier,
    ImageProvider,
    QualityEvaluator,
    ReplyGenerator,
    TextProvider,
)
from app.ai.providers import (
    OpenAICompatibleCommentClassifier,
    OpenAICompatibleQualityEvaluator,
    OpenAICompatibleReplyGenerator,
    OpenAICompatibleTextProvider,
)
from app.core.config import settings

TEXT_BACKENDS = ("openai", "groq", "custom")


class AIRegistry:
    """Lazily build provider instances; raises AIProviderUnavailable with
    actionable messaging when credentials are missing (never pretends)."""

    def __init__(self):
        self._text: TextProvider | None = None
        self._image: ImageProvider | None = None
        self._built = False

    def _build(self) -> None:
        if self._built:
            return
        if settings.AI_PROVIDER:
            if settings.AI_PROVIDER not in TEXT_BACKENDS:
                raise AIProviderUnavailable(
                    f"AI_PROVIDER '{settings.AI_PROVIDER}' not supported; use one of {TEXT_BACKENDS}"
                )
            if not settings.AI_API_KEY:
                raise AIProviderUnavailable("AI_PROVIDER is set but AI_API_KEY is missing")
            self._text = OpenAICompatibleTextProvider(
                settings.AI_API_KEY,
                settings.AI_MODEL or "gpt-4o-mini",
                base_url=None,  # custom endpoints: set via AI_COMPAT_BASE_URL
                name=settings.AI_PROVIDER,
            )
        self._built = True

    @property
    def text(self) -> TextProvider:
        self._build()
        if self._text is None:
            raise AIProviderUnavailable(
                "No AI text provider configured. Set AI_PROVIDER, AI_API_KEY and AI_MODEL in the environment "
                "(e.g. openai). Content generation is explicitly unavailable rather than simulated."
            )
        return self._text

    @property
    def quality(self) -> QualityEvaluator:
        try:
            return OpenAICompatibleQualityEvaluator(self.text)
        except AIProviderUnavailable as exc:
            raise AIProviderUnavailable(
                "Semantic quality evaluation unavailable (requires the text provider). "
                "Rule-based QC still runs - " + str(exc)
            )

    @property
    def classifier(self) -> CommentClassifier:
        return OpenAICompatibleCommentClassifier(self.text)

    @property
    def replies(self) -> ReplyGenerator:
        return OpenAICompatibleReplyGenerator(self.text)

    @property
    def text_configured(self) -> bool:
        return bool(settings.AI_PROVIDER and settings.AI_API_KEY)


@lru_cache
def get_registry() -> AIRegistry:
    return AIRegistry()


def ai_status() -> dict:
    """Operator/diagnostic view."""
    return {
        "text_provider_configured": bool(settings.AI_PROVIDER and settings.AI_API_KEY),
        "image_provider_configured": bool(settings.IMAGE_PROVIDER and settings.IMAGE_API_KEY),
        "provider": settings.AI_PROVIDER or None,
        "model": settings.AI_MODEL or None,
    }
