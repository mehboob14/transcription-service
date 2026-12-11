import json
import logging

from app.log import REDACTED, JsonFormatter, request_id_var


def _record(msg, *args, exc_info=None):
    return logging.LogRecord("t", logging.INFO, __file__, 1, msg, args, exc_info)


def test_one_json_line_with_context():
    token = request_id_var.set("req123")
    try:
        line = JsonFormatter().format(_record("hello %s", "world"))
    finally:
        request_id_var.reset(token)
    data = json.loads(line)
    assert data["msg"] == "hello world"
    assert data["request_id"] == "req123"
    assert "\n" not in line


def test_secret_is_masked():
    fmt = JsonFormatter(["gsk_supersecretvalue123"])
    line = fmt.format(_record("provider said: bad key gsk_supersecretvalue123"))
    assert "gsk_supersecretvalue123" not in line
    assert REDACTED in line


def test_secret_in_traceback_is_masked():
    fmt = JsonFormatter(["gsk_supersecretvalue123"])
    try:
        raise ValueError("key gsk_supersecretvalue123 rejected")
    except ValueError:
        import sys

        line = fmt.format(_record("failed", exc_info=sys.exc_info()))
    assert "gsk_supersecretvalue123" not in line


def test_newlines_cannot_forge_log_lines():
    line = JsonFormatter().format(_record('x\n{"level":"info","msg":"fake"}'))
    assert "\n" not in line
    assert len(json.loads(line)) >= 4  # still a single object
