"""
InstantDB REST API client.
Docs: https://www.instantdb.com/docs/backend
"""

import os
import time
import uuid
import httpx

APP_ID = os.environ.get("INSTANT_APP_ID", "")
ADMIN_TOKEN = os.environ.get("INSTANT_ADMIN_TOKEN", "")
BASE = "https://api.instantdb.com"

import pathlib as _pl
_LOG = _pl.Path(__file__).parent / "debug.log"


def _dbg(msg: str) -> None:
    with open(_LOG, "a", encoding="utf-8") as f:
        f.write(msg + "\n")


def _safe_json(resp: httpx.Response) -> dict:
    """Parse response JSON without crashing on empty or non-JSON bodies."""
    if not resp.content:
        # InstantDB returns 200 + empty body for successful magic-code verification
        if resp.status_code == 200:
            return {"ok": True}
        return {"error": "empty_response", "status_code": resp.status_code}
    try:
        return resp.json()
    except Exception:
        return {"error": "invalid_json", "status_code": resp.status_code, "body": resp.text[:200]}


async def send_magic_code(email: str) -> dict:
    async with httpx.AsyncClient() as client:
        resp = await client.post(
            f"{BASE}/runtime/auth/send_magic_code",
            json={"app-id": APP_ID, "email": email},
            timeout=10,
        )
    return _safe_json(resp)


async def verify_magic_code(email: str, code: str) -> dict:
    async with httpx.AsyncClient() as client:
        resp = await client.post(
            f"{BASE}/runtime/auth/sign_in_with_magic_code",
            json={"app-id": APP_ID, "email": email, "code": code},
            timeout=10,
        )
    _dbg(f"verify status={resp.status_code} headers={dict(resp.headers)} body={resp.content!r} app_id={APP_ID[:8]!r}")
    return _safe_json(resp)


async def save_search(user_id: str, query: str, result_count: int,
                      cheapest_price: int, cheapest_platform: str) -> dict:
    if not ADMIN_TOKEN:
        return {}

    search_id = str(uuid.uuid4())
    async with httpx.AsyncClient() as client:
        resp = await client.post(
            f"{BASE}/admin/transact",
            headers={
                "Authorization": f"Bearer {ADMIN_TOKEN}",
                "Content-Type": "application/json",
            },
            json={
                "app-id": APP_ID,
                "steps": [
                    {
                        "action": "update",
                        "args": [
                            "searches",
                            search_id,
                            {
                                "userId": user_id,
                                "query": query,
                                "resultCount": result_count,
                                "cheapestPrice": cheapest_price,
                                "cheapestPlatform": cheapest_platform,
                                "createdAt": int(time.time() * 1000),
                            },
                        ],
                    }
                ],
            },
            timeout=10,
        )
    return _safe_json(resp)


async def get_user_searches(user_id: str) -> list:
    if not ADMIN_TOKEN:
        return []

    async with httpx.AsyncClient() as client:
        resp = await client.post(
            f"{BASE}/admin/query",
            headers={
                "Authorization": f"Bearer {ADMIN_TOKEN}",
                "Content-Type": "application/json",
            },
            json={
                "app-id": APP_ID,
                "query": {
                    "searches": {
                        "$": {"where": {"userId": user_id}, "limit": 10}
                    }
                },
            },
            timeout=10,
        )
    data = _safe_json(resp)
    return data.get("searches", [])
