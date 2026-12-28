from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles

from app.api import auth, complaints, pages

app = FastAPI(title="MERU Connect")

app.include_router(pages.router)
app.include_router(auth.router)
app.include_router(complaints.router)

app.mount("/static", StaticFiles(directory="app/static"), name="static")


@app.get("/health")
async def health():
    return {"status": "ok"}
