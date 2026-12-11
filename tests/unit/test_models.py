from sqlalchemy import inspect

from app.models import Job


def test_table_created(app):
    assert "jobs" in inspect(app.state.engine).get_table_names()


def test_no_client_identifying_columns():
    cols = {c.name for c in Job.__table__.columns}
    forbidden = {"ip", "ip_address", "client_ip", "user_agent", "headers", "tags", "stored_path"}
    assert not cols & forbidden
    assert not any("ip" == c.split("_")[0] for c in cols)


def test_wal_mode(app):
    with app.state.engine.connect() as conn:
        assert conn.exec_driver_sql("PRAGMA journal_mode").scalar() == "wal"
