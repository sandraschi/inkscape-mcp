"""The app id of the "open app" route must not lead out of the repos folder."""

from pathlib import Path

import pytest

from inkscape_mcp.services import apps_routes

BAD_IDS = [
    "../evil",
    "..",
    "..-mcp",
    "a/../../evil",
    "a/-mcp.-mcp.-mcp/evil-mcp",
    "C:/evil",
    "C:evil",
    r"\\host\share",
    "/evil",
    "",
]


@pytest.fixture(autouse=True)
def every_file_exists(monkeypatch):
    monkeypatch.setattr(Path, "exists", lambda _path: True)
    monkeypatch.setattr(Path, "is_file", lambda _path: True)


@pytest.mark.parametrize("app_id", BAD_IDS)
def test_id_that_leaves_the_repos_folder_finds_nothing(app_id):
    assert apps_routes._find_starts_for_id(app_id) == []


@pytest.mark.parametrize("app_id", ["qcad-mcp", "myai/calibre_plus", "a.b"])
def test_registry_ids_still_find_their_start_script(app_id):
    assert any(app_id in Path(c).as_posix() for c in apps_routes._find_starts_for_id(app_id))
