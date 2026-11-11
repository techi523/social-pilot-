"""Security response headers (pure-ASGI middleware for low overhead).

Applied to every response (including errors). API specifics:
 - API returns JSON; framing/embedding must never be possible.
 - No caching of authenticated responses (tokens/org data in shared
   caches would be a data leak).
 - Referrers never leak paths or tokens.
"""

from starlette.types import ASGIApp, Message, Receive, Scope, Send

_CACHEABLE_PREFIXES = ("/api/v1/media/files", "/health", "/ready", "/status")


class SecurityHeadersMiddleware:
    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        path = scope.get("path", "")

        async def send_with_headers(message: Message) -> None:
            if message["type"] == "http.response.start":
                headers = message.setdefault("headers", [])
                additions = [
                    (b"x-content-type-options", b"nosniff"),
                    (b"x-frame-options", b"DENY"),
                    (b"referrer-policy", b"no-referrer"),
                    (b"content-security-policy", b"default-src 'none'; frame-ancestors 'none'"),
                    (b"permissions-policy", b"geolocation=(), camera=(), microphone=()"),
                ]
                if not any(path.startswith(p) for p in _CACHEABLE_PREFIXES):
                    additions.append((b"cache-control", b"no-store"))
                existing_names = {name.lower() for name, _ in headers}
                for name, value in additions:
                    if name not in existing_names:
                        headers.append((name, value))
            await send(message)

        await self.app(scope, receive, send_with_headers)
