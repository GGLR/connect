import httpx

from app.core.config import settings


async def verify_turnstile(token: str, remoteip: str | None = None) -> bool:
    if not settings.TURNSTILE_SECRET_KEY:
        return True
    data = {"secret": settings.TURNSTILE_SECRET_KEY, "response": token}
    if remoteip:
        data["remoteip"] = remoteip
    async with httpx.AsyncClient(timeout=6) as client:
        resp = await client.post(
            "https://challenges.cloudflare.com/turnstile/v0/siteverify",
            data=data,
        )
        resp.raise_for_status()
        result = resp.json()
        return (
            result.get("success") is True
            and result.get("hostname") == "connect-flame-zeta.vercel.app"
        )
