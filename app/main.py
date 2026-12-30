import re
import secrets
from pathlib import Path

from fastapi import FastAPI
from fastapi.exceptions import RequestValidationError
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy.exc import SQLAlchemyError

from app.api import accounts, activities, admin, complaints, jkp, pages
from app.core.config import settings
from app.services.intake import BROWSER_COOKIE, browser_cookie

app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None, title="MERU Connect")

app.include_router(pages.router)
app.include_router(admin.router)
app.include_router(accounts.router)
app.include_router(activities.router)
app.include_router(jkp.router)
app.include_router(complaints.router)

_static_dir = Path(__file__).resolve().parent / "static"
app.mount("/static", StaticFiles(directory=str(_static_dir)), name="static")


@app.get("/health")
async def health():
    return {"status": "ok"}


@app.exception_handler(SQLAlchemyError)
async def storage_error(request, exc):
    return HTMLResponse(
        "Sambungan pangkalan data terganggu. Sila cuba lagi kemudian.", status_code=503
    )


@app.exception_handler(RequestValidationError)
async def invalid(request, exc):
    return JSONResponse({"detail": "Semak maklumat yang dimasukkan."}, 422)


@app.middleware("http")
async def private_pages(request, call_next):
    nonce = request.state.nonce = secrets.token_urlsafe(24)
    request.state.sitekey = settings.TURNSTILE_SITE_KEY
    cookie = request.cookies.get("__Host-csrf", "")
    request.state.csrf = (
        cookie if re.fullmatch(r"[a-zA-Z0-9_-]{43}", cookie) else secrets.token_urlsafe(32)
    )
    length = request.headers.get("content-length", "0")
    if not re.fullmatch("[0-9]{1,10}", length) or int(length) > 4300000:
        response = JSONResponse({"detail": "Fail terlalu besar."}, 413)
    else:
        intake = request.url.path in {"/aduan/baru", "/api/complaints/", "/sukarelawan/permohonan"}
        if intake:
            request.state.intake_cookie = browser_cookie(request)
        response = await call_next(request)
        if intake:
            response.set_cookie(
                BROWSER_COOKIE,
                request.state.intake_cookie,
                max_age=7200,
                secure=True,
                httponly=True,
                samesite="lax",
                path="/",
            )
    if (
        request.url.path.startswith("/admin")
        and cookie != request.state.csrf
        and request.method == "GET"
    ):
        response.set_cookie(
            "__Host-csrf", request.state.csrf, secure=True, httponly=True, samesite="strict"
        )
    cf = " https://challenges.cloudflare.com" if settings.TURNSTILE_SITE_KEY else ""
    frames = cf.strip() or "'none'"
    if request.url.path == "/jkp-42b":
        frames = "https://www.facebook.com"
    response.headers["Content-Security-Policy"] = (
        f"default-src 'self'; script-src 'self' 'nonce-{nonce}'{cf}; frame-src {frames}; frame-ancestors 'none'; style-src 'self' 'unsafe-inline'; img-src 'self' blob: data:; object-src 'none'; base-uri 'none'; form-action 'self'"
    )
    response.headers["Strict-Transport-Security"] = "max-age=31536000"
    response.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
    response.headers["Cache-Control"] = "private, no-store"
    # no-referrer also suppresses Origin on browser form POSTs.
    # Admin forms require an exact HTTPS origin, with no path or query disclosure.
    response.headers["Referrer-Policy"] = (
        "strict-origin" if request.url.path.startswith("/admin") else "no-referrer"
    )
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    return response
