from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy.exc import SQLAlchemyError

from app.api import activities, admin, complaints, pages

app = FastAPI(title="MERU Connect")

app.include_router(pages.router)
app.include_router(admin.router)
app.include_router(activities.router)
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


@app.middleware("http")
async def private_pages(request, call_next):
    response = await call_next(request)
    response.headers["Cache-Control"] = "private, no-store"
    # no-referrer also suppresses Origin on browser form POSTs.
    # Admin forms require an exact HTTPS origin, with no path or query disclosure.
    response.headers["Referrer-Policy"] = (
        "strict-origin" if request.url.path.startswith("/admin") else "no-referrer"
    )
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    return response
