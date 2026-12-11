import re
from pathlib import Path

import pytest

from app import jobs
from app.api import ui
from app.models import JobStatus
from tests.helpers import make_job

XSS = "<script>alert(1)</script>"


def done(app, text=XSS, filename="a.wav", words=True):
    job = make_job(app, filename=filename, word_timestamps=words)
    t = {
        "text": text, "language": "en", "model": "m", "duration": 3730.0, "no_speech": False,
        "segments": [{"id": 0, "start": 3725.5, "end": 3727.0, "text": text}],
        "words": [{"word": text, "start": 3725.5, "end": 3726.0}] if words else None,
    }  # fmt: skip
    with app.state.session_factory() as s:
        jobs.transition(s, job.id, JobStatus.QUEUED, JobStatus.PROCESSING)
        jobs.complete_job(s, job.id, t)
    return job


def test_home_page(client, settings):
    r = client.get("/")
    assert r.status_code == 200
    html = r.text
    assert f"{settings.max_upload_mb} MB" in html and f"{settings.max_duration_minutes} minutes" in html
    assert "MP3" in html and 'for="file"' in html and 'for="word_timestamps"' in html
    assert 'id="language"' not in html and "days" not in html and "24 hours" not in html
    csp = r.headers["content-security-policy"]
    assert "default-src 'self'" in csp and "unsafe-inline" not in csp
    assert r.headers["x-content-type-options"] == "nosniff"


@pytest.mark.parametrize("path", ["/", "/jobs/00000000-0000-4000-8000-000000000000"])
def test_no_inline_script_or_style(client, path):
    html = client.get(path).text
    assert not re.search(r"<script(?![^>]*\bsrc=)[^>]*>", html)  # every script has src
    assert "style=" not in html and not re.search(r"\son\w+=", html)


def test_static_assets_served(client):
    assert client.get("/static/app.css").status_code == 200
    for js in ("common", "upload", "job", "gone"):
        assert client.get(f"/static/{js}.js").status_code == 200


def test_client_js_never_parses_server_text_as_html():
    for f in (ui.WEB / "static").glob("*.js"):
        src = f.read_text(encoding="utf8")
        assert not re.search(r"innerHTML|outerHTML|insertAdjacentHTML|document\.write|eval\(", src), f


def test_queued_and_processing_pages(app, client):
    q = make_job(app, filename="meeting.mp3")
    html = client.get(f"/jobs/{q.id}").text
    assert "meeting.mp3" in html and "Queued" in html and 'data-status="queued"' in html
    assert 'aria-live="polite"' in html and "<progress" in html
    with app.state.session_factory() as s:
        jobs.transition(s, q.id, JobStatus.QUEUED, JobStatus.PROCESSING)
    html = client.get(f"/jobs/{q.id}").text
    assert "Processing" in html and 'data-status="processing"' in html


def test_completed_page_escapes_transcript_and_filename(app, client):
    job = done(app, filename=XSS + ".mp3")
    html = client.get(f"/jobs/{job.id}").text
    assert XSS not in html and "&lt;script&gt;alert(1)&lt;/script&gt;" in html
    assert "62:05" not in html and "1:02:05" in html  # H:MM:SS for > 1 hour
    for f in ("TXT", "JSON", "SRT", "VTT"):
        assert f">{f}</a>" in html
    assert "Full text" in html and "Copy text" in html and "Word timings" in html and 'data-t="3725.5–3726.0 s"' in html


def test_word_timings_only_when_requested(app, client):
    job = done(app, text="hello", words=False)
    html = client.get(f"/jobs/{job.id}").text
    assert "Word timings" not in html and "Off" in html


def test_failed_page_retry_button_rules(app, client, settings):
    from app import storage

    def failed(retryable, audio):
        job = make_job(app)
        with app.state.session_factory() as s:
            jobs.fail_job(
                s, job.id, JobStatus.QUEUED, code="PROVIDER_RATE_LIMITED",
                message="Busy <b>now</b>", retryable=retryable,
            )  # fmt: skip
            if audio:
                storage.upload_path(settings, "0" * 32)
                storage.upload_file(settings, job.id).write_bytes(b"x")
            else:
                jobs.get_job(s, job.id).audio_present = False
                s.commit()
        return client.get(f"/jobs/{job.id}").text

    html = failed(True, True)
    assert "Busy &lt;b&gt;now&lt;/b&gt;" in html and 'id="retry"' in html
    assert 'id="retry"' not in failed(False, True)
    assert 'id="retry"' not in failed(True, False)


def test_unknown_job_page(client):
    r = client.get("/jobs/00000000-0000-4000-8000-000000000000")
    assert r.status_code == 404 and "Job not found" in r.text and "gone.js" in r.text
    assert client.get("/jobs/not-a-uuid").status_code == 422


def test_ui_not_in_openapi(client):
    paths = client.get("/openapi.json").json()["paths"]
    assert "/" not in paths and not any(p.startswith("/jobs") for p in paths)


def test_templates_ship_in_package():
    assert Path(ui.WEB / "templates" / "job.html").exists()
