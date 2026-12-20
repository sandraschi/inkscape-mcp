"""Project depot: store + REST routes, with a temp depot dir and a fake tool runner."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
from fastapi import APIRouter
from fastapi import FastAPI
from fastapi.testclient import TestClient

from inkscape_mcp.services import depot_store
from inkscape_mcp.services import project_routes
from inkscape_mcp.services import project_store
from inkscape_mcp.services.depot_routes import register_depot_routes

SVG = '<svg xmlns="http://www.w3.org/2000/svg" width="10" height="10"><rect id="r"/></svg>'


@pytest.fixture
def depot(tmp_path, monkeypatch):
    monkeypatch.setattr(depot_store, "DEPOT_DIR", tmp_path)
    monkeypatch.setattr(depot_store, "ASSETS_DIR", tmp_path / "assets")
    monkeypatch.setattr(depot_store, "DB_PATH", tmp_path / "depot.db")
    return tmp_path


@pytest.fixture
def calls() -> list[tuple[str, dict[str, Any]]]:
    return []


@pytest.fixture
def client(depot, calls):  # noqa: ARG001 - fixture sets the depot paths
    async def fake_call_tool(tool: str, params: dict[str, Any]) -> dict[str, Any]:
        calls.append((tool, params))
        op = params["operation"]
        if op == "fail":
            return {"success": True, "data": {"success": False, "message": "boom"}}
        if op == "no_output":
            return {"success": True, "data": {"success": True}}
        src = Path(params["input_path"]).read_text(encoding="utf-8")
        out = src if op == "noop" else src.replace("<rect", '<circle r="1"/><rect')
        if op == "not_svg":
            out = "hello"
        Path(params["output_path"]).write_text(out, encoding="utf-8")
        return {"success": True, "data": {"success": True}}

    app = FastAPI()
    router = APIRouter(prefix="/api")
    register_depot_routes(router, fake_call_tool)
    app.include_router(router)
    return TestClient(app)


def _create(client, svg: str | None = SVG, name: str = "Mine") -> dict[str, Any]:
    r = client.post("/api/depot/projects", json={"name": name, "svg": svg, "tags": ["t"]})
    assert r.status_code == 200, r.text
    return r.json()


def test_demo_projects_are_seeded_once(client, depot):  # noqa: ARG001
    demos = [p for p in client.get("/api/depot/projects").json() if p["is_builtin"]]
    manifest = json.loads((project_store.SEED_DIR / "manifest.json").read_text())["projects"]
    assert {p["seed_slug"] for p in demos} == {d["slug"] for d in manifest}
    assert project_store.init_projects() == 0  # second init adds nothing
    for p in demos:
        assert project_store.revision_path(p["id"], 1).exists()


def test_new_demo_slug_reaches_existing_db(client, depot, tmp_path):  # noqa: ARG001
    seeds = tmp_path / "seeds"
    seeds.mkdir()
    (seeds / "x.svg").write_text(SVG, encoding="utf-8")
    (seeds / "manifest.json").write_text(
        json.dumps({"projects": [{"slug": "new-demo", "file": "x.svg", "name": "New"}]})
    )
    assert project_store.init_projects(seeds) == 1
    assert any(p["seed_slug"] == "new-demo" for p in project_store.list_projects())


def test_create_blank_and_import(client):
    blank = client.post("/api/depot/projects", json={"name": "Blank"}).json()
    assert blank["revisions"][0]["label"] == "Created (blank)"
    imported = _create(client)
    assert imported["revisions"][0]["label"] == "Imported"
    svg = client.get(f"/api/depot/projects/{imported['id']}/svg")
    assert svg.headers["content-type"].startswith("image/svg+xml")
    assert "<rect" in svg.text


@pytest.mark.parametrize(
    "bad",
    [
        "not xml",
        "<html/>",
        '<!DOCTYPE s [<!ENTITY x "y">]><svg xmlns="http://www.w3.org/2000/svg"/>',
    ],
)
def test_create_rejects_non_svg(client, bad):
    r = client.post("/api/depot/projects", json={"name": "x", "svg": bad})
    assert r.status_code == 422


def test_apply_adds_revision_and_keeps_history(client, calls):
    p = _create(client)
    r = client.post(
        f"/api/depot/projects/{p['id']}/apply",
        json={"tool": "inkscape_vector", "operation": "grow", "params": {"select_all": True}},
    ).json()
    assert r["success"] and r["changed"]
    assert r["diff"] == {"elements": {"circle": 1}, "canvas": {}}
    assert r["project"]["current_rev"] == 2
    tool, params = calls[-1]
    assert tool == "inkscape_vector" and params["select_all"] is True
    assert params["input_path"].endswith("r1.svg")
    assert "<circle" in client.get(f"/api/depot/projects/{p['id']}/svg").text
    assert "<circle" not in client.get(f"/api/depot/projects/{p['id']}/svg?rev=1").text


def test_apply_reports_unchanged_output(client):
    p = _create(client)
    r = client.post(
        f"/api/depot/projects/{p['id']}/apply", json={"tool": "t", "operation": "noop"}
    ).json()
    assert r["success"] and r["changed"] is False


@pytest.mark.parametrize("op", ["fail", "no_output", "not_svg"])
def test_failed_apply_adds_no_revision(client, depot, op):
    p = _create(client)
    r = client.post(f"/api/depot/projects/{p['id']}/apply", json={"tool": "t", "operation": op})
    assert r.json()["success"] is False
    assert client.get(f"/api/depot/projects/{p['id']}").json()["current_rev"] == 1
    assert not list((depot / "projects" / p["id"]).glob("pending-*"))


def test_revert_is_a_new_revision(client):
    p = _create(client)
    client.post(f"/api/depot/projects/{p['id']}/apply", json={"tool": "t", "operation": "grow"})
    r = client.post(f"/api/depot/projects/{p['id']}/revert", json={"rev": 1}).json()
    assert r["current_rev"] == 3
    assert [x["rev"] for x in r["revisions"]] == [3, 2, 1]
    assert "<circle" not in client.get(f"/api/depot/projects/{p['id']}/svg").text
    bad = client.post(f"/api/depot/projects/{p['id']}/revert", json={"rev": 99})
    assert bad.status_code == 404


def test_demo_cannot_be_deleted_but_can_be_duplicated(client):
    demo = next(p for p in client.get("/api/depot/projects").json() if p["is_builtin"])
    assert client.delete(f"/api/depot/projects/{demo['id']}").status_code == 403
    copy = client.post(f"/api/depot/projects/{demo['id']}/duplicate", json={}).json()
    assert copy["name"] == f"{demo['name']} (copy)" and not copy["is_builtin"]
    assert client.delete(f"/api/depot/projects/{copy['id']}").json() == {"success": True}
    assert client.get(f"/api/depot/projects/{copy['id']}").status_code == 404


def test_update_and_download(client):
    p = _create(client)
    u = client.patch(f"/api/depot/projects/{p['id']}", json={"name": "Renamed", "tags": ["a", "b"]})
    assert u.json()["name"] == "Renamed" and u.json()["tags"] == ["a", "b"]
    d = client.get(f"/api/depot/projects/{p['id']}/svg?download=true")
    assert "attachment" in d.headers["content-disposition"]


def test_quick_actions_are_whole_document_operations(client):
    actions = client.get("/api/depot/projects/quick-actions").json()
    assert actions and all(a["tool"] and a["operation"] for a in actions)
    assert not any("object_id" in a["params"] for a in actions)


def test_diff_ignores_inkscape_export_noise(tmp_path):
    """Inkscape adds sodipodi:namedview and an empty <defs> on every export."""
    before = tmp_path / "a.svg"
    after = tmp_path / "b.svg"
    before.write_text(SVG, encoding="utf-8")
    after.write_text(
        '<svg xmlns="http://www.w3.org/2000/svg" '
        'xmlns:sodipodi="http://sodipodi.sourceforge.net/DTD/sodipodi-0.dtd" '
        'width="10" height="10"><defs/><sodipodi:namedview id="nv"/><rect id="r"/></svg>',
        encoding="utf-8",
    )
    assert project_store.document_diff(before, after) == {"elements": {}, "canvas": {}}


# --- Open in Inkscape --------------------------------------------------------


@pytest.fixture
def launched(monkeypatch, tmp_path) -> list[tuple[str, Path]]:
    """Fake Inkscape: records launches instead of opening a window."""
    exe = tmp_path / "inkscape.exe"
    exe.write_text("", encoding="utf-8")
    seen: list[tuple[str, Path]] = []
    monkeypatch.setattr(project_routes, "_inkscape_executable", lambda: str(exe))
    monkeypatch.setattr(project_routes, "_launch_inkscape", lambda e, p: seen.append((e, p)))
    return seen


def _local(client) -> TestClient:
    return TestClient(client.app, client=("127.0.0.1", 50000))


def test_open_refuses_remote_callers(client, launched):
    p = _create(client)
    r = client.post(f"/api/depot/projects/{p['id']}/open")  # TestClient host is "testclient"
    assert r.status_code == 403
    assert not launched and project_store.edit_status(p["id"]) is None


@pytest.mark.parametrize(
    ("origin", "allowed"),
    [
        (None, True),
        ("http://127.0.0.1:11029", True),
        ("http://localhost:11029", True),
        ("http://tauri.localhost", True),
        ("http://goliath:11029", False),  # LAN / Tailscale device via the vite proxy
        ("https://evil.example", False),  # another website posting to localhost
    ],
)
def test_open_checks_the_browser_origin(client, launched, origin, allowed):
    p = _create(client)
    headers = {"Origin": origin} if origin else {}
    r = _local(client).post(f"/api/depot/projects/{p['id']}/open", headers=headers)
    assert (r.status_code == 200) is allowed, r.text
    assert bool(launched) is allowed


def test_open_reports_missing_inkscape(client, monkeypatch):
    monkeypatch.setattr(project_routes, "_inkscape_executable", lambda: None)
    p = _create(client)
    r = _local(client).post(f"/api/depot/projects/{p['id']}/open")
    assert r.status_code == 503 and "INKSCAPE_PATH" in r.json()["detail"]


def test_open_launches_on_a_working_copy_not_the_revision(client, launched):
    local = _local(client)
    p = _create(client)
    r = local.post(f"/api/depot/projects/{p['id']}/open").json()
    edit = Path(r["edit"]["path"])
    assert launched == [(launched[0][0], edit)]
    assert edit.name == "edit.svg" and edit != project_store.revision_path(p["id"], 1)
    assert r["edit"]["base_rev"] == 1 and r["edit"]["reused"] is False
    status = client.get(f"/api/depot/projects/{p['id']}").json()["edit"]
    assert status["modified"] is False

    # Reopening keeps the user's in-progress copy instead of overwriting it.
    edit.write_text(SVG.replace("<rect", '<circle r="2"/><rect'), encoding="utf-8")
    again = local.post(f"/api/depot/projects/{p['id']}/open").json()["edit"]
    assert again["reused"] is True and "circle" in edit.read_text(encoding="utf-8")
    assert client.get(f"/api/depot/projects/{p['id']}").json()["edit"]["modified"] is True


def test_commit_edit_adds_a_revision_and_closes_the_copy(client, launched):  # noqa: ARG001
    p = _create(client)
    edit = Path(_local(client).post(f"/api/depot/projects/{p['id']}/open").json()["edit"]["path"])
    edit.write_text(SVG.replace("<rect", '<circle r="2"/><rect'), encoding="utf-8")
    r = client.post(f"/api/depot/projects/{p['id']}/edit/commit").json()
    assert r["success"] and r["changed"] and r["diff"]["elements"] == {"circle": 1}
    project = r["project"]
    assert project["current_rev"] == 2
    labels = {r["rev"]: r["label"] for r in project["revisions"]}
    assert labels[2] == "Edited in Inkscape (from r1)"
    assert "circle" in project_store.revision_path(p["id"], 2).read_text(encoding="utf-8")
    assert "circle" not in project_store.revision_path(p["id"], 1).read_text(encoding="utf-8")
    assert not edit.exists() and project_store.edit_status(p["id"]) is None
    assert client.post(f"/api/depot/projects/{p['id']}/edit/commit").status_code == 404


def test_commit_edit_rejects_invalid_svg_and_keeps_the_copy(client, launched):  # noqa: ARG001
    p = _create(client)
    edit = Path(_local(client).post(f"/api/depot/projects/{p['id']}/open").json()["edit"]["path"])
    edit.write_text("<svg", encoding="utf-8")
    r = client.post(f"/api/depot/projects/{p['id']}/edit/commit")
    assert r.status_code == 422
    assert edit.exists() and client.get(f"/api/depot/projects/{p['id']}").json()["current_rev"] == 1


def test_discard_edit(client, launched):  # noqa: ARG001
    p = _create(client)
    _local(client).post(f"/api/depot/projects/{p['id']}/open")
    r = client.delete(f"/api/depot/projects/{p['id']}/edit").json()
    assert r == {"success": True, "discarded": True}
    assert project_store.edit_status(p["id"]) is None
    assert client.get(f"/api/depot/projects/{p['id']}").json()["current_rev"] == 1
