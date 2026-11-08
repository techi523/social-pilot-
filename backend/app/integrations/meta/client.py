"""Meta Graph API client.

- Correct base URL + versioning.
- appsecret_proof on every call (required when appsecret enforcement is on).
- Typed error handling that distinguishes auth/permission failures from
  transient failures (retryable) and hard failures.
- NO token values are ever returned in logs or exceptions.
"""

import hashlib
import hmac
import logging
from typing import Any

import httpx

from app.core.config import settings

log = logging.getLogger("socialpilot.meta")

GRAPH_BASE_URL = "https://graph.facebook.com"


class MetaError(Exception):
    """Base error carrying Meta's error_code if provided."""

    def __init__(self, message: str, code: int | None = None, subcode: int | None = None, retryable: bool = False):
        super().__init__(message)
        self.message = message
        self.code = code
        self.subcode = subcode
        self.retryable = retryable


class MetaAuthError(MetaError):
    """Authorization/token problems - require reconnection; never blindly retry."""


class MetaPermissionError(MetaAuthError):
    """The token lacks a required permission (code 190 subcode, or 283/200)."""


class MetaRateLimitError(MetaError):
    pass


def appsecret_proof(access_token: str) -> str:
    secret = settings.META_APP_SECRET.encode()

    return hmac.new(secret, access_token.encode(), hashlib.sha256).hexdigest()


class GraphClient:
    """Thin httpx wrapper for graph.facebook.com."""

    def __init__(self, access_token: str, version: str | None = None, timeout: float = 20.0):
        self._token = access_token
        self.version = (version or settings.META_GRAPH_API_VERSION).lstrip("v")
        self.client = httpx.AsyncClient(
            base_url=GRAPH_BASE_URL,
            timeout=timeout,
            headers={"Authorization": f"Bearer {self._token}"},
        )

    async def __aenter__(self) -> "GraphClient":
        return self

    async def __aexit__(self, *exc) -> None:
        await self.client.aclose()

    async def close(self) -> None:
        await self.client.aclose()

    def _proof(self) -> dict[str, str]:
        return {"appsecret_proof": appsecret_proof(self._token)}

    def url(self, path: str) -> str:
        path = path.lstrip("/")
        return f"/{self.version}/{path}"

    async def request(
        self,
        method: str,
        path: str,
        *,
        params: dict[str, Any] | None = None,
        data: dict[str, Any] | None = None,
        files: list | None = None,
    ) -> Any:
        """Make a Graph API call and raise typed errors on failure."""
        merged_params = dict(params or {})
        merged_params |= self._proof()
        try:
            res = await self.client.request(
                method,
                self.url(path),
                params=merged_params,
                data=data or None,
                files=files or None,
            )
        except (httpx.TimeoutException, httpx.TransportError) as exc:
            raise MetaError(f"network error: {exc.__class__.__name__}", retryable=True)

        try:
            body = res.json()
        except ValueError:
            raise MetaError("invalid JSON from Graph API", code=res.status_code, retryable=False)

        if res.status_code >= 400 or (isinstance(body, dict) and "error" in body):
            err = body.get("error", {}) if isinstance(body, dict) else {}
            code = err.get("code")
            subcode = err.get("error_subcode")
            msg = err.get("message") or res.text[:300]
            err_type = (err.get("type") or "").lower()

            if code in (102, 190) or "auth" in err_type:
                raise MetaAuthError(msg, code=code, subcode=subcode)
            if code in (283, 200):
                raise MetaPermissionError(msg, code=code, subcode=subcode)
            if code in (4, 17, 32, 613):
                raise MetaRateLimitError(msg, code=code, retryable=True)

            raise MetaError(msg, code=code, subcode=subcode, retryable=res.status_code >= 500)

        return body

    async def get(self, path: str, **kwargs) -> Any:
        return await self.request("GET", path, **kwargs)

    async def post(self, path: str, **kwargs) -> Any:
        return await self.request("POST", path, **kwargs)

    async def delete(self, path: str, **kwargs) -> Any:
        return await self.request("DELETE", path, **kwargs)

    async def get_all(self, path: str, *, params: dict | None = None, limit: int = 200, page_cap: int = 25) -> list[dict]:
        """Paginate a graph list edge into a single collection."""
        out: list[dict] = []
        params = dict(params or {"limit": limit})
        for _ in range(page_cap):
            body = await self.get(path, params=params)
            data = body.get("data", []) if isinstance(body, dict) else []
            out.extend(data)
            nxt = (body.get("paging") or {}).get("cursors", {}).get("after")
            if not nxt:
                break
            params = {**params, "after": nxt}
        return out

    # Common meta helpers (documented endpoints only) --------------------

    async def me(self) -> dict:
        return await self.get("me", params={"fields": "id,name,first_name,last_name,picture{url}"})

    async def accounts(self) -> list[dict]:
        """Pages the user can perform tasks on (GET /me/accounts)."""
        return await self.get_all("me/accounts", params={
            "fields": "id,name,category,username,tasks,access_token,location,instagram_business_account",
            "limit": 100,
        })

    async def debug_token(self, input_token: str) -> dict:
        """Debug a token with the APP access token (server-to-server)."""
        app_token = settings.META_APP_ID + "|" + settings.META_APP_SECRET
        params = {
            "input_token": input_token,
            "access_token": app_token,
            "appsecret_proof": appsecret_proof(input_token),
        }
        body = await self.get("debug_token", params=params)
        return body.get("data", {})

    async def exchange_long_lived_user_token(self, short_lived_token: str) -> dict:
        # This must be called WITHOUT the app's Authorization header
        client = httpx.AsyncClient(base_url=GRAPH_BASE_URL, timeout=20)
        try:
            res = await client.get(
                f"/{self.version}/oauth/access_token",
                params={
                    "grant_type": "fb_exchange_token",
                    "client_id": settings.META_APP_ID,
                    "client_secret": settings.META_APP_SECRET,
                    "fb_exchange_token": short_lived_token,
                },
            )
            body = res.json()
            if "error" in body:
                raise MetaAuthError(body["error"].get("message", "exchange failed"), code=body["error"].get("code"))
            return body
        finally:
            await client.aclose()

    async def page_insights(self, page_id: str, metrics: list[str], since: str, until: str, period: str = "day") -> list[dict]:
        return await self.get(
            f"{page_id}/insights",
            params={"metric": ",".join(metrics), "since": since, "until": until, "period": period},
        )
