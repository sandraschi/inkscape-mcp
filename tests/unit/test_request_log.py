"""GET /api/v1/request-log: the installer smoke test relies on count rising per request."""

from fastapi import FastAPI
from fastapi.testclient import TestClient

from inkscape_mcp.services.request_log import LOG_PATH
from inkscape_mcp.services.request_log import RequestLog
from inkscape_mcp.services.request_log import RequestLogMiddleware


def test_counts_requests_but_not_its_own_reads():
    log = RequestLog()
    app = FastAPI()
    app.add_middleware(RequestLogMiddleware, log=log)
    app.add_api_route(LOG_PATH, log.snapshot, methods=["GET"])
    client = TestClient(app)

    assert client.get(LOG_PATH).json() == {"count": 0, "requests": []}
    client.get("/missing", headers={"Origin": "http://tauri.localhost"})
    data = client.get(LOG_PATH).json()

    assert data["count"] == 1
    entry = data["requests"][0]
    assert (entry["method"], entry["path"], entry["status"]) == ("GET", "/missing", 404)
    assert entry["origin"] == "http://tauri.localhost"


def test_count_keeps_rising_after_the_buffer_wraps():
    log = RequestLog()
    for i in range(250):
        log.add({"n": i})
    assert log.count == 250
    assert len(log.entries) == 200
