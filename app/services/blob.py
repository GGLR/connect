import os

import httpx

from app.core.config import settings


async def upload_to_blob(file_content: bytes, filename: str, content_type: str) -> str:
    if not settings.VERCEL_BLOB_READ_WRITE_TOKEN:
        raise RuntimeError("VERCEL_BLOB_READ_WRITE_TOKEN not configured")
    headers = {
        "Authorization": f"Bearer {settings.VERCEL_BLOB_READ_WRITE_TOKEN}",
        "Content-Type": content_type,
        "x-add-random-suffix": "true",
    }
    async with httpx.AsyncClient() as client:
        resp = await client.put(
            "https://blob.vercel-storage.com",
            content=file_content,
            headers=headers,
        )
        resp.raise_for_status()
        data = resp.json()
        return data.get("url", "")
