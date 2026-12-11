"""Server-rendered pages (Jinja2 autoescape on; no inline scripts or styles)."""

from pathlib import Path
from uuid import UUID

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse
from fastapi.templating import Jinja2Templates

from app import jobs
from app.audio import SUPPORTED
from app.models import JobStatus

WEB = Path(__file__).resolve().parent.parent / "web"
templates = Jinja2Templates(directory=WEB / "templates")
router = APIRouter(include_in_schema=False)

STATUS_LABELS = {
    "queued": "Queued - waiting for a worker",
    "processing": "Processing",
    "completed": "Completed",
    "failed": "Failed",
}


def hms(seconds) -> str:
    total = int(seconds)
    h, rem = divmod(total, 3600)
    m, s = divmod(rem, 60)
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m:02d}:{s:02d}"


def filesize(n) -> str:
    return f"{n / 1048576:.1f} MB" if n >= 1048576 else f"{max(1, round(n / 1024))} KB"


templates.env.filters["hms"] = hms
templates.env.filters["filesize"] = filesize


def _context(request: Request, **extra) -> dict:
    s = request.app.state.settings
    return {
        "max_upload_mb": s.max_upload_mb,
        "max_duration_minutes": s.max_duration_minutes,
        **extra,
    }


@router.get("/", response_class=HTMLResponse)
def home(request: Request):
    return templates.TemplateResponse(
        request, "index.html", _context(request, formats=SUPPORTED)
    )


@router.get("/jobs/{job_id}", response_class=HTMLResponse)
def job_page(request: Request, job_id: UUID):
    with request.app.state.session_factory() as session:
        job = jobs.get_job(session, str(job_id))
        if job is None:
            ctx = _context(request, job=None, job_id=str(job_id))
            return templates.TemplateResponse(request, "job.html", ctx, status_code=404)
        status = JobStatus(job.status).value
        can_retry = bool(
            status == "failed" and (job.error or {}).get("retryable") and job.audio_present
        )
        return templates.TemplateResponse(
            request,
            "job.html",
            _context(request, job=job, status_label=STATUS_LABELS[status], can_retry=can_retry),
        )
