"""Image generation via configured provider.

The image provider is independent of the text provider (IMAGE_PROVIDER,
IMAGE_API_KEY, IMAGE_MODEL). Generation is refused with an actionable
error when unconfigured - never silently simulated.
"""

import base64
import hashlib
import ipaddress
import socket
from urllib.parse import urlparse

import httpx

from app.core.config import settings
from app.core.logging import get_logger
from app.media.storage import get_storage

log = get_logger(__name__)

IMAGE_SIZES = {
    "1024x1024": (1024, 1024),
    "1536x1024": (1536, 1024),   # landscape (OpenAI gpt-image-1 supports)
    "1024x1536": (1024, 1536),   # portrait
}

# Allowlisted hostnames for image fetch (only provider-controlled URLs).
_ALLOWED_IMAGE_HOSTS = frozenset({
    "api.openai.com",
    "api.anthropic.com",
    "api.groq.com",
    "image_generation.replicate.ai",
    "api.stability.ai",
})


def _is_safe_url(url: str) -> bool:
    """Block private/loopback/link-local addresses and non-allowlisted hosts."""
    try:
        parsed = urlparse(url)
    except ValueError:
        return False
    if parsed.scheme not in ("http", "https"):
        return False
    host = (parsed.hostname or "").lower()
    if not host or host not in _ALLOWED_IMAGE_HOSTS:
        return False
    try:
        # Resolve and block private ranges
        for info in socket.getaddrinfo(host, parsed.port or 443):
            ip = ipaddress.ip_address(info[4][0])
            if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_multicast:
                return False
    except socket.gaierror:
        return False
    return True


def image_status() -> dict:
    return {
        "image_provider_configured": bool(settings.IMAGE_PROVIDER and settings.IMAGE_API_KEY),
        "provider": settings.IMAGE_PROVIDER or None,
        "model": settings.IMAGE_MODEL or None,
    }


class ImageNotConfigured(Exception):
    pass


class ImageGenerationError(Exception):
    pass


async def generate_and_store(
    db,
    *,
    organization_id,
    user_id,
    page_id,
    prompt: str,
    size: str = "1024x1024",
    n: int = 1,
) -> list[dict]:
    """Generate via configured provider; persist assets; no provider simulation."""
    if not (settings.IMAGE_PROVIDER and settings.IMAGE_API_KEY and settings.IMAGE_MODEL):
        raise ImageNotConfigured(
            "No image provider configured. Set IMAGE_PROVIDER, IMAGE_API_KEY and IMAGE_MODEL in the "
            "environment (e.g. IMAGE_MODEL=gpt-image-1.5 with IMAGE_PROVIDER=openai). Graphics "
            "generation stays explicitly unavailable rather than simulated."
        )
    if size not in IMAGE_SIZES:
        raise ImageGenerationError(f"unsupported size {size!r}; choose one of {sorted(IMAGE_SIZES)}")

    provider = settings.IMAGE_PROVIDER.lower()
    if provider in ("openai", "groq", "custom"):
        payload = {
            "model": settings.IMAGE_MODEL,
            "prompt": prompt,
            "size": size,
            "n": n,
        }
        base = "https://api.openai.com/v1"
        async with httpx.AsyncClient(timeout=300) as client:
            res = await client.post(
                base.rstrip("/") + "/images/generations",
                json=payload,
                headers={"Authorization": f"Bearer {settings.IMAGE_API_KEY}"},
            )
        if res.status_code in (401, 403):
            raise ImageNotConfigured("image provider rejected the API key")
        if res.status_code >= 400:
            raise ImageGenerationError(f"image provider error {res.status_code}: {str(res.text)[:300]}")
        body = res.json()
        items = []
        storage = get_storage()
        for index, item in enumerate(body.get("data", [])):
            b64 = item.get("b64_json") or ""
            if not b64:
                url = item.get("url")
                if not url:
                    continue
                if not _is_safe_url(url):
                    raise ImageGenerationError("image provider returned an unsafe URL; refusing to fetch")
                async with httpx.AsyncClient(timeout=120) as client:
                    fetched = await client.get(url)
                data = fetched.content
            else:
                data = base64.b64decode(b64)
            checksum = hashlib.sha256(data).hexdigest()[:32]
            stored = await storage.put(
                organization_id=organization_id,
                filename=f"gen-{index}.png",
                content_type="image/png",
                data=data,
            )
            items.append(
                {
                    "storage_key": stored["storage_key"],
                    "url": stored["url"],
                    "size_bytes": len(data),
                    "checksum": checksum,
                    "width": IMAGE_SIZES[size][0],
                    "height": IMAGE_SIZES[size][1],
                    "provider": provider,
                    "model": payload["model"],
                    "prompt": prompt,
                    "content_type": "image/png",
                }
            )
        return items
    raise ImageGenerationError(f"unknown IMAGE_PROVIDER {provider!r}")
