"""Provider-independent AI interfaces.

The application depends on these interfaces only; concrete providers are
wired by app.ai.registry from configuration, so switching providers (or
adding fallbacks) never touches business logic.
"""

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any


@dataclass
class GeneratedPost:
    caption: str
    hashtags: list[str]
    rationale: str = ""           # why this content fits the brief
    hashtags_source: str = ""     # metadata for QC
    meta: dict[str, Any] = field(default_factory=dict)


@dataclass
class GeneratedReply:
    reply_text: str
    confidence: float = 0.0       # 0..1 self-estimate; never used for auto-send alone
    meta: dict[str, Any] = field(default_factory=dict)


@dataclass
class Classification:
    category: str                  # one of CLASSIFICATION_CATEGORIES
    confidence: float
    reasoning: str = ""
    meta: dict[str, Any] = field(default_factory=dict)


CLASSIFICATION_CATEGORIES = [
    "general_question",
    "product_enquiry",
    "service_enquiry",
    "sales_lead",
    "complaint",
    "technical_support",
    "positive_feedback",
    "negative_feedback",
    "spam",
    "other",
]


class TextProvider(ABC):
    """Chat-style text generation interface."""

    provider_name: str = "abstract"
    model_name: str = "abstract"

    @abstractmethod
    async def generate_text(self, system_prompt: str, user_prompt: str) -> dict[str, Any]:
        """Return {'text': str, 'usage': {...}}."""


class ImageProvider(ABC):
    @abstractmethod
    async def generate_image(self, prompt: str, *, size: str, n: int = 1) -> list[bytes]:
        """Return image bytes for n images with the requested dimensions."""


class CommentClassifier(ABC):
    @abstractmethod
    async def classify(self, text: str, context: str = "") -> Classification:
        """Classify a comment/message into CLASSIFICATION_CATEGORIES."""


class ReplyGenerator(ABC):
    @abstractmethod
    async def generate_reply(
        self,
        *,
        comment_text: str,
        context: str,
        brand_profile: dict[str, Any],
        verified_facts: dict[str, str],
        tone: str,
        conversation_history: list[dict[str, str]] | None = None,
    ) -> GeneratedReply:
        """Produce a reply suggestion grounded ONLY in supplied verified facts."""


class QualityEvaluator(ABC):
    """Semantic QC pass over generated content (in addition to rule checks)."""

    @abstractmethod
    async def evaluate(self, caption: str, brief: dict[str, Any], brand: dict[str, Any]) -> dict[str, Any]:
        """Return {'ok': bool, 'issues': [str], 'score': float}."""


class PerformanceAnalyzer(ABC):
    """Growth insight generation over real metric snapshots (evidence-based)."""

    @abstractmethod
    async def analyze(self, snapshots: list[dict[str, Any]], page_profile: dict[str, Any]) -> dict[str, Any]:
        """Return {'recommendations': [{'title','evidence','action'}], 'summary': str}."""


class AIProviderUnavailable(Exception):
    """Raised when a requested provider is not configured."""
