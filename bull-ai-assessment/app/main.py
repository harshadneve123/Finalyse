"""FastAPI application entry point."""
import logging
from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from app.config import settings
from app.routers.report import router as report_router

logging.basicConfig(level=logging.INFO, format="%(asctime)s | %(levelname)s | %(name)s | %(message)s")
app = FastAPI(title=settings.APP_NAME, version=settings.APP_VERSION, description="AI-powered financial research report generator")
app.mount("/static", StaticFiles(directory=settings.STATIC_DIR), name="static")
templates = Jinja2Templates(directory=settings.TEMPLATE_DIR)
app.include_router(report_router)


@app.get("/", response_class=HTMLResponse, tags=["Home"])
async def home(request: Request):
    return templates.TemplateResponse(request, "index.html")


@app.get("/health", tags=["Health"])
async def health():
    return {"status": "healthy", "application": settings.APP_NAME}
