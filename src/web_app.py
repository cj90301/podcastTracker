from __future__ import annotations

import sys
from pathlib import Path

import uvicorn
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import HTMLResponse, PlainTextResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_DB_PATH = ROOT / "data" / "podcast_tracker.db"
TEMPLATES_DIR = Path(__file__).resolve().parent / "templates"
STATIC_DIR = Path(__file__).resolve().parent / "static"
SRC_DIR = Path(__file__).resolve().parent
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

import web_queries
from analysis_store import EpisodeAnalysisStore
from database_backend import DatabaseConfigurationError, DatabaseConnectionError
from web_rendering import format_datetime, markdown_to_html


def create_app(
    db_path: Path | None = None,
    *,
    store: EpisodeAnalysisStore | None = None,
) -> FastAPI:
    selected_store = store or (
        EpisodeAnalysisStore(db_path)
        if db_path is not None
        else EpisodeAnalysisStore.from_environment(DEFAULT_DB_PATH)
    )
    if selected_store.backend == "sqlite":
        selected_store.initialize()
    database_label = str(selected_store.path) if selected_store.backend == "sqlite" else "Turso"

    app = FastAPI(title="Podcast Tracker Local Viewer")
    templates = Jinja2Templates(directory=str(TEMPLATES_DIR))
    templates.env.filters["markdown"] = markdown_to_html
    templates.env.filters["datetime"] = format_datetime
    app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")

    @app.exception_handler(DatabaseConnectionError)
    @app.exception_handler(DatabaseConfigurationError)
    async def database_error_handler(_request: Request, _exc: Exception):
        return PlainTextResponse("Analysis database is temporarily unavailable.", status_code=503)

    def render(request: Request, template: str, context: dict) -> HTMLResponse:
        return templates.TemplateResponse(
            request,
            template,
            {
                "db_path": database_label,
                **context,
            },
        )

    @app.get("/", response_class=HTMLResponse)
    def home(request: Request):
        latest = web_queries.latest_report(selected_store)
        mentions = (
            web_queries.report_mentions(selected_store, latest["id"])
            if latest
            else {"topics": [], "companies": []}
        )
        return render(
            request,
            "home.html",
            {
                "latest": latest,
                "topics": mentions["topics"][:5],
                "companies": mentions["companies"][:10],
                "sources": web_queries.list_sources(selected_store)[:10],
            },
        )

    @app.get("/reports", response_class=HTMLResponse)
    def reports(request: Request):
        return render(request, "reports.html", {"reports": web_queries.list_reports(selected_store)})

    @app.get("/daily-digests", response_class=HTMLResponse)
    def daily_digests(request: Request):
        return render(
            request,
            "daily_digests.html",
            {"digests": web_queries.list_daily_digests(selected_store)},
        )

    @app.get("/daily-digests/{digest_id}", response_class=HTMLResponse)
    def daily_digest_detail(request: Request, digest_id: int):
        digest = web_queries.get_daily_digest(selected_store, digest_id)
        if not digest:
            raise HTTPException(status_code=404, detail="Daily digest not found")
        return render(request, "daily_digest_detail.html", {"digest": digest})

    @app.get("/reports/{report_id}", response_class=HTMLResponse)
    def report_detail(request: Request, report_id: int):
        report = web_queries.get_report(selected_store, report_id)
        if not report:
            raise HTTPException(status_code=404, detail="Report not found")
        mentions = web_queries.report_mentions(selected_store, report_id)
        references = web_queries.mention_rows(selected_store, report_id=report_id)
        return render(
            request,
            "report_detail.html",
            {"report": report, "mentions": mentions, "references": references},
        )

    @app.get("/analyses", response_class=HTMLResponse)
    def analyses(request: Request):
        return render(
            request,
            "analyses.html",
            {"analyses": web_queries.list_episode_analyses(selected_store)},
        )

    @app.get("/transcription-history", response_class=HTMLResponse)
    def transcription_history(request: Request):
        return render(
            request,
            "transcription_history.html",
            {"analyses": web_queries.list_transcription_history(selected_store)},
        )

    @app.get("/episodes/{analysis_id}", response_class=HTMLResponse)
    def episode_detail(request: Request, analysis_id: int):
        analysis = web_queries.get_episode_analysis(selected_store, analysis_id)
        if not analysis:
            raise HTTPException(status_code=404, detail="Episode analysis not found")
        return render(request, "episode_detail.html", {"analysis": analysis})

    @app.get("/companies", response_class=HTMLResponse)
    def companies(request: Request):
        return render(
            request,
            "companies.html",
            {"companies": web_queries.list_companies(selected_store)},
        )

    @app.get("/companies/{name}", response_class=HTMLResponse)
    def company_detail(request: Request, name: str):
        company = web_queries.get_company(selected_store, name)
        if not company:
            raise HTTPException(status_code=404, detail="Company not found")
        return render(request, "company_detail.html", {"company": company})

    @app.get("/topics", response_class=HTMLResponse)
    def topics(request: Request):
        return render(request, "topics.html", {"topics": web_queries.list_topics(selected_store)})

    @app.get("/topics/{name}", response_class=HTMLResponse)
    def topic_detail(request: Request, name: str):
        topic = web_queries.get_topic(selected_store, name)
        if not topic:
            raise HTTPException(status_code=404, detail="Topic not found")
        return render(request, "topic_detail.html", {"topic": topic})

    @app.get("/sources", response_class=HTMLResponse)
    def sources(request: Request):
        return render(
            request,
            "sources.html",
            {"sources": web_queries.list_sources(selected_store)},
        )

    @app.get("/sources/{name}", response_class=HTMLResponse)
    def source_detail(request: Request, name: str):
        source = web_queries.get_source(selected_store, name)
        if not source:
            raise HTTPException(status_code=404, detail="Podcast source not found")
        return render(request, "source_detail.html", {"source": source})

    return app


app = create_app()


def main() -> None:
    uvicorn.run("src.web_app:app", host="127.0.0.1", port=8000, reload=False)


if __name__ == "__main__":
    main()
