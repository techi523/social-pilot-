"""Thin Meta Marketing API client.

`get_ads_client()` returns a client ONLY when platform Meta credentials are
configured (META_APP_ID/META_APP_SECRET plus an authorized ads access token
via META_ADS_ACCESS_TOKEN). Otherwise it returns None and every advertising
endpoint degrades honestly: paid targeting is explained as unavailable and
organic publishing keeps working. Tests inject a fake client by
monkeypatching this function.
"""

from typing import Any

import httpx

from app.core.config import settings
from app.core.logging import get_logger

log = get_logger(__name__)

def _graph_base() -> str:
    """Graph API base URL using the configured version (default v23.0;
    override META_GRAPH_API_VERSION to pin another release)."""
    return f"https://graph.facebook.com/{settings.META_GRAPH_API_VERSION}"


class MetaAdsError(Exception):
    """Raised when the Meta Marketing API returns an error response."""


class MetaAdsClient:
    """Minimal official Marketing API surface used by this module.

    All calls go to graph.facebook.com with an authorized access token. The
    client relays Meta's own validation (objectives, special ad categories,
    location targeting limits) and never attempts to bypass policy.
    """

    provider_name = "meta-ads"

    def __init__(self, access_token: str, timeout: float = 20.0):
        self._token = access_token
        self._timeout = timeout

    @property
    def authorization_note(self) -> str:
        return "Meta Marketing API access is authorized for this organization."

    async def _call(self, method: str, path: str, payload: dict[str, Any] | None = None) -> dict[str, Any]:
        params: dict[str, Any] = {"access_token": self._token}
        data = None
        if payload is not None:
            # JSONB-ish values are sent as JSON strings, matching the Graph API.
            data = {
                k: (v if isinstance(v, (str, int, float)) else _json_dumps(v))
                for k, v in payload.items()
            }
        async with httpx.AsyncClient(timeout=self._timeout) as client:
            url = f"{_graph_base()}{path}"
            if method == "GET":
                resp = await client.get(url, params=params)
            elif method == "POST":
                resp = await client.post(url, params=params, data=data)
            else:  # DELETE
                resp = await client.delete(url, params=params)
        if resp.status_code >= 400:
            detail = resp.text[:400]
            raise MetaAdsError(f"Meta Marketing API error {resp.status_code}: {detail}")
        return resp.json()

    async def fetch_ad_accounts(self) -> list[dict[str, Any]]:
        data = await self._call("GET", "/me/adaccounts", None)
        return [
            {
                "external_account_id": acc.get("account_id") or (acc.get("id") or "").removeprefix("act_"),
                "name": acc.get("name") or "",
                "currency": acc.get("currency") or "USD",
                "status": "active" if acc.get("account_status") == 1 else "disabled",
            }
            for acc in data.get("data", [])
        ]

    async def create_campaign(self, account_external_id: str, payload: dict[str, Any]) -> dict[str, Any]:
        result = await self._call("POST", f"/act_{account_external_id}/campaigns", payload)
        return result

    async def create_adset(self, campaign_external_id: str, payload: dict[str, Any]) -> dict[str, Any]:
        return await self._call("POST", f"/{campaign_external_id}/adsets", payload)

    async def create_creative(self, adset_external_id: str, payload: dict[str, Any]) -> dict[str, Any]:
        return await self._call("POST", f"/{adset_external_id}/adcreatives", payload)

    async def update_campaign_status(self, external_campaign_id: str, status: str) -> None:
        # status: ACTIVE | PAUSED | DELETED (Meta's own lifecycle)
        await self._call("POST", f"/{external_campaign_id}", {"status": status})

    async def fetch_insights(self, external_campaign_id: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
        extra = dict(params or {})
        extra.setdefault("level", "campaign")
        return await self._call("GET", f"/{external_campaign_id}/insights", extra)


def _json_dumps(value: Any) -> str:
    import json

    return json.dumps(value, ensure_ascii=False)


def ads_configured() -> bool:
    """True when platform Meta app credentials + an ads token exist."""
    return bool(
        getattr(settings, "META_APP_ID", "")
        and getattr(settings, "META_APP_SECRET", "")
        and getattr(settings, "META_ADS_ACCESS_TOKEN", "")
    )


def unconfigured_reason() -> str:
    missing = []
    if not getattr(settings, "META_APP_ID", ""):
        missing.append("META_APP_ID")
    if not getattr(settings, "META_APP_SECRET", ""):
        missing.append("META_APP_SECRET")
    if not getattr(settings, "META_ADS_ACCESS_TOKEN", ""):
        missing.append("META_ADS_ACCESS_TOKEN (token from a user who authorized ads management)")
    return "Meta Ads is not configured: missing " + ", ".join(missing) + ". Organic publishing remains fully available."


def get_ads_client() -> MetaAdsClient | None:
    if not ads_configured():
        return None
    return MetaAdsClient(settings.META_ADS_ACCESS_TOKEN)
