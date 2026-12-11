import logging

from fastapi import HTTPException

from app.errors import AppError, ErrorCode


def _add_routes(app):
    @app.get("/api/v1/boom")
    def boom():
        raise RuntimeError("secret internal detail /srv/app/db.py")

    @app.get("/api/v1/app-error")
    def app_error():
        raise AppError(ErrorCode.JOB_NOT_FOUND, 404, "Job not found.", {"x": 1})

    @app.get("/api/v1/items/{n}")
    def items(n: int):
        return {"n": n}

    @app.get("/api/v1/forbidden")
    def forbidden():
        raise HTTPException(status_code=418)

    @app.get("/")
    def home():
        return {"ok": True}


def test_app_error_uses_envelope(app, client):
    _add_routes(app)
    r = client.get("/api/v1/app-error")
    assert r.status_code == 404
    assert r.json() == {
        "error": {"code": "JOB_NOT_FOUND", "message": "Job not found.", "details": {"x": 1}}
    }


def test_validation_error_envelope_names_fields_not_values(app, client):
    _add_routes(app)
    r = client.get("/api/v1/items/not-a-number")
    assert r.status_code == 422
    err = r.json()["error"]
    assert err["code"] == "VALIDATION_ERROR"
    assert err["details"]["fields"][0]["field"] == "path.n"
    assert "not-a-number" not in r.text


def test_unknown_route_and_method_use_envelope(app, client):
    _add_routes(app)
    r = client.get("/nope")
    assert r.status_code == 404 and r.json()["error"]["code"] == "NOT_FOUND"
    r = client.post("/api/v1/items/1")
    assert r.status_code == 405 and r.json()["error"]["code"] == "METHOD_NOT_ALLOWED"


def test_unexpected_exception_is_safe_500(app, client, caplog):
    _add_routes(app)
    with caplog.at_level(logging.ERROR):
        r = client.get("/api/v1/boom")
    assert r.status_code == 500
    assert r.json()["error"]["code"] == "INTERNAL_ERROR"
    assert "secret internal detail" not in r.text
    assert "Traceback" not in r.text and "db.py" not in r.text
    assert r.headers["x-content-type-options"] == "nosniff"  # headers also on 500s
    assert "secret internal detail" in caplog.text  # trace stays in the server log


def test_unhandled_http_status_is_generic(app, client):
    _add_routes(app)
    r = client.get("/api/v1/forbidden")
    assert r.status_code == 418
    assert r.json()["error"]["code"] == "INTERNAL_ERROR"


def test_request_id_echoed_when_valid(app, client):
    _add_routes(app)
    r = client.get("/", headers={"X-Request-ID": "abc123"})
    assert r.headers["x-request-id"] == "abc123"


def test_unsafe_request_id_replaced(app, client):
    _add_routes(app)
    for bad in ["has space", 'q"uote', "a" * 65, "semi;colon"]:
        r = client.get("/", headers={"X-Request-ID": bad})
        rid = r.headers["x-request-id"]
        assert rid != bad
        assert len(rid) == 32


def test_request_id_generated_when_absent(app, client):
    _add_routes(app)
    assert len(client.get("/").headers["x-request-id"]) == 32


def test_security_headers_and_no_cors(app, client):
    _add_routes(app)
    for path, csp_part in [
        ("/", "default-src 'self'"),
        ("/api/v1/items/1", "default-src 'none'"),
    ]:
        r = client.get(path, headers={"Origin": "https://evil.example"})
        assert r.headers["x-content-type-options"] == "nosniff"
        assert r.headers["referrer-policy"] == "no-referrer"
        assert csp_part in r.headers["content-security-policy"]
        assert "frame-ancestors 'none'" in r.headers["content-security-policy"]
        assert "access-control-allow-origin" not in r.headers
        assert "strict-transport-security" not in r.headers


def test_docs_page_has_relaxed_csp_only_for_docs(client):
    r = client.get("/docs")
    assert r.status_code == 200
    assert "cdn.jsdelivr.net" in r.headers["content-security-policy"]
    assert client.get("/openapi.json").headers["content-security-policy"].startswith(
        "default-src 'none'"
    )


def test_hsts_when_enabled(settings):
    from fastapi.testclient import TestClient

    from app.main import create_app

    app = create_app(settings.model_copy(update={"enable_hsts": True}))
    r = TestClient(app).get("/openapi.json")
    assert "max-age=" in r.headers["strict-transport-security"]
