import json

from app.config import Settings
from app.main import create_app

KEY = "gsk_SECRETSECRETSECRET123456"


def test_openapi_documents_every_operation(client):
    doc = client.get("/openapi.json").json()
    assert doc["paths"]
    for path, ops in doc["paths"].items():
        for method, op in ops.items():
            where = f"{method.upper()} {path}"
            assert op.get("summary"), where
            codes = set(op["responses"])
            assert codes & {"200", "202"}, where
            if path.startswith("/api/v1/transcriptions"):
                assert "429" in codes, where
                if "{job_id}" in path:
                    assert {"404", "422"} <= codes or "404" in codes, where
    upload = doc["paths"]["/api/v1/transcriptions"]["post"]["responses"]
    assert {"413", "415", "422", "429", "503"} <= set(upload)
    assert {"409"} <= set(doc["paths"]["/api/v1/transcriptions/{job_id}/result"]["get"]["responses"])
    assert "409" in doc["paths"]["/api/v1/transcriptions/{job_id}/retry"]["post"]["responses"]


def test_retention_and_errors_are_disclosed(client):
    description = client.get("/openapi.json").json()["info"]["description"]
    assert "7 days" in description and "24 hours" in description
    assert "405" in description and "RATE_LIMITED" in description and "QUEUE_FULL" in description


def test_examples_present(client):
    schemas = client.get("/openapi.json").json()["components"]["schemas"]
    assert "example" in schemas["JobOut"] and "example" in schemas["TranscriptOut"]


def test_openapi_and_docs_contain_no_secrets(tmp_path):
    from fastapi.testclient import TestClient

    app = create_app(Settings(_env_file=None, data_dir=tmp_path / "d", groq_api_key=KEY))
    c = TestClient(app)
    assert KEY not in json.dumps(c.get("/openapi.json").json())
    assert KEY not in c.get("/docs").text
