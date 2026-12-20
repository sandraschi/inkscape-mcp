"""Contract tests against a real Inkscape binary (audit 2026-12-12 sec 2).

Inkscape exits 0 when it skips an unknown action, so a wrong action name makes a
tool report success on an unchanged copy of its input. Mocked unit tests cannot
see that. These tests check every action name in ``src/`` against
``inkscape --action-list`` and run one boolean chain end to end.

Skipped when no Inkscape is installed. Point ``INKSCAPE_PATH`` at another build
(for example 1.5alpha) to get its compatibility answer from the same tests.
"""

from __future__ import annotations

import io
import re
import subprocess
import tokenize
from pathlib import Path
from types import SimpleNamespace

import pytest

from inkscape_mcp.cli_wrapper import InkscapeCliWrapper
from inkscape_mcp.cli_wrapper import InkscapeExecutionError
from inkscape_mcp.inkscape_detector import InkscapeDetector

SRC = Path(__file__).resolve().parents[2] / "src" / "inkscape_mcp"
EXAMPLES = Path(__file__).resolve().parents[2] / "examples"

# Action families this server sends. A token needs at least one "-suffix" to
# count, so plain words such as "path" or "export" in other strings are ignored.
_ACTION_TOKEN = re.compile(
    r"(?:select|selection|path|object|export|clone|page|fit-canvas|layer|"
    r"transform|edit|file|document)(?:-[a-z0-9]+)+"
)

# Not imported anywhere (audit 2026-12-12 sec 3); kept out until it is removed
# or wired up, because it still sends the non-existent "vacuum-defs" action.
_EXCLUDED = {"shell_wrapper.py"}

INKSCAPE = InkscapeDetector().detect_inkscape_installation()

pytestmark = [
    pytest.mark.inkscape,
    pytest.mark.skipif(INKSCAPE is None, reason="Inkscape not installed"),
]


@pytest.fixture(scope="module")
def action_names() -> set[str]:
    out = subprocess.run(
        [INKSCAPE, "--action-list"], capture_output=True, text=True, timeout=120, check=True
    ).stdout
    return {line.split(":", 1)[0].strip() for line in out.splitlines() if ":" in line}


def _string_literals(path: Path) -> list[tuple[int, str]]:
    """String-literal text in a file (f-string literal parts included, comments excluded)."""
    kinds = {tokenize.STRING, getattr(tokenize, "FSTRING_MIDDLE", tokenize.STRING)}
    source = path.read_text(encoding="utf-8")
    return [
        (tok.start[0], tok.string)
        for tok in tokenize.generate_tokens(io.StringIO(source).readline)
        if tok.type in kinds
    ]


def _used_actions() -> dict[str, list[str]]:
    """Map each action-like token found in src/ to where it is used."""
    used: dict[str, list[str]] = {}
    for py in sorted(SRC.rglob("*.py")):
        if py.name in _EXCLUDED:
            continue
        for lineno, text in _string_literals(py):
            for part in text.strip("\"'").split(";"):
                name = part.split(":", 1)[0].strip()
                if _ACTION_TOKEN.fullmatch(name):
                    used.setdefault(name, []).append(f"{py.relative_to(SRC)}:{lineno}")
    return used


def test_scan_finds_the_actions_it_must_check():
    """Guard the scanner itself: an empty scan would pass for the wrong reason."""
    used = _used_actions()
    for expected in ("select-all", "path-union", "path-combine", "export-do"):
        assert expected in used, f"scanner no longer sees {expected}"


def test_every_action_in_src_exists(action_names):
    missing = {name: where for name, where in _used_actions().items() if name not in action_names}
    assert not missing, f"actions not in `inkscape --action-list`: {missing}"


def _wrapper() -> InkscapeCliWrapper:
    return InkscapeCliWrapper(SimpleNamespace(inkscape_executable=INKSCAPE, process_timeout=120))


@pytest.mark.asyncio
async def test_unknown_action_raises(tmp_path):
    out = tmp_path / "out.svg"
    with pytest.raises(InkscapeExecutionError, match="could not find action"):
        await _wrapper()._execute_actions(
            str(EXAMPLES / "logo_badge.svg"), ["select-all", "selection-union"], str(out)
        )


@pytest.mark.asyncio
async def test_boolean_union_changes_the_drawing(tmp_path):
    """Two overlapping rects unioned must come out as one path."""
    src = tmp_path / "two_rects.svg"
    src.write_text(
        '<svg xmlns="http://www.w3.org/2000/svg" width="100" height="100">'
        '<rect id="a" x="10" y="10" width="40" height="40"/>'
        '<rect id="b" x="30" y="30" width="40" height="40"/></svg>',
        encoding="utf-8",
    )
    out = tmp_path / "union.svg"
    from inkscape_mcp.tools.vector_operations import _apply_boolean

    result = await _apply_boolean(
        "union",
        str(src),
        str(out),
        select_all=True,
        cli_wrapper=_wrapper(),
        config=SimpleNamespace(process_timeout=120),
    )
    assert result["success"], result
    svg = out.read_text(encoding="utf-8")
    assert svg.count("<rect") == 0 and svg.count("<path") == 1, svg
