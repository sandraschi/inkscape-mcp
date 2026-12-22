"""The metrics server must not listen on the network unless asked to (Windows Firewall prompt)."""

import prometheus_client
import pytest

from inkscape_mcp.utils import telemetry


@pytest.mark.parametrize(("env", "addr"), [(None, "127.0.0.1"), ("0.0.0.0", "0.0.0.0")])
def test_metrics_server_bind_address(monkeypatch, env, addr):
    calls = []
    monkeypatch.setattr(
        prometheus_client, "start_http_server", lambda *a, **k: calls.append((a, k))
    )
    monkeypatch.setattr(telemetry, "_metrics_initialized", True)
    monkeypatch.delenv("PROMETHEUS_HOST", raising=False)
    if env:
        monkeypatch.setenv("PROMETHEUS_HOST", env)

    telemetry.start_metrics_server(19074)

    assert calls == [((19074,), {"addr": addr})]
