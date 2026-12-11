import fakeredis
import pytest

from app.api import health


@pytest.fixture
def fake_redis(monkeypatch):
    server = fakeredis.FakeServer()
    monkeypatch.setattr(
        health.redis.Redis,
        "from_url",
        classmethod(lambda cls, *a, **k: fakeredis.FakeRedis(server=server)),
    )


def test_health_ok(client, fake_redis):
    r = client.get("/health")
    assert r.status_code == 200 and r.json() == {"status": "ok"}


def test_health_queue_down(client, monkeypatch):
    class Down:
        def ping(self):
            raise ConnectionError("refused")

    monkeypatch.setattr(health.redis.Redis, "from_url", classmethod(lambda cls, *a, **k: Down()))
    r = client.get("/health")
    assert r.status_code == 503
    assert r.json()["failing"] == ["queue"]
