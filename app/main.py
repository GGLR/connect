from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from app.api import auth, complaints

app = FastAPI(title="MERU Connect")

app.include_router(auth.router)
app.include_router(complaints.router)

app.mount("/static", StaticFiles(directory="app/static"), name="static")
templates = Jinja2Templates(directory="app/templates")


@app.get("/")
async def root():
    return {"app": "MERU Connect", "status": "running", "health": "/health"}


@app.get("/health")
async def health():
    return {"status": "ok"}
