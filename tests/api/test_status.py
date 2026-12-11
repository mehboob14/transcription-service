import uuid

from tests.helpers import make_job


def test_status_of_new_job(app, client):
    job = make_job(app, word_timestamps=True, language="en")
    r = client.get(f"/api/v1/transcriptions/{job.id}")
    assert r.status_code == 200
    body = r.json()
    assert body["id"] == job.id and body["status"] == "queued"
    assert body["options"] == {"word_timestamps": True, "language": "en"}
    assert body["metadata"]["duration_seconds"] == 12.5
    assert body["metadata"]["bit_rate"] is None
    assert body["attempt"] == 1 and body["error"] is None
    assert "transcript" not in body


def test_unknown_job_404(client):
    r = client.get(f"/api/v1/transcriptions/{uuid.uuid4()}")
    assert r.status_code == 404
    assert r.json()["error"]["code"] == "JOB_NOT_FOUND"


def test_malformed_id_422_and_no_file_access(client):
    for bad in ["not-a-uuid", "..%2F..%2Fetc%2Fpasswd", "1", "%00"]:
        r = client.get(f"/api/v1/transcriptions/{bad}")
        assert r.status_code in (404, 422)
        if r.status_code == 422:
            assert r.json()["error"]["code"] == "VALIDATION_ERROR"


def test_random_ids_give_identical_404s(client):
    bodies = {
        client.get(f"/api/v1/transcriptions/{uuid.uuid4()}").text for _ in range(25)
    }
    assert len(bodies) == 1


def test_listing_and_delete_not_allowed(app, client):
    job = make_job(app)
    r = client.delete(f"/api/v1/transcriptions/{job.id}")
    assert r.status_code == 405
    assert client.get(f"/api/v1/transcriptions/{job.id}").status_code == 200


def test_failed_job_shows_error(app, client):
    from app import jobs
    from app.models import JobStatus

    job = make_job(app)
    with app.state.session_factory() as s:
        jobs.fail_job(
            s, job.id, JobStatus.QUEUED, code="PROVIDER_UNAVAILABLE", message="Try later.",
            retryable=True,
        )
    body = client.get(f"/api/v1/transcriptions/{job.id}").json()
    assert body["status"] == "failed"
    assert body["error"] == {
        "code": "PROVIDER_UNAVAILABLE", "message": "Try later.", "retryable": True
    }
