"""Project depot: named SVG documents with a non-destructive revision history.

A project is one SVG plus every earlier state of it. Applying a tool or
reverting never overwrites a file: it adds the next revision. Files live in
``<DEPOT_DIR>/projects/<project_id>/r<rev>.svg``; rows share ``depot.db`` with
the workflow depot (see depot_store.py).

Demo projects ship in ``inkscape_mcp/demo_projects`` (manifest.json + SVGs)
and are seeded by slug, so a demo added in a later release also reaches an
existing database.
"""

from __future__ import annotations

import json
import logging
import shutil
import time
import uuid
import xml.etree.ElementTree as ET
from collections import Counter
from pathlib import Path
from typing import Any

from . import depot_store

logger = logging.getLogger("project_store")

SEED_DIR = Path(__file__).resolve().parent.parent / "demo_projects"
MAX_SVG_BYTES = 10 * 1024 * 1024

_SCHEMA = """
CREATE TABLE IF NOT EXISTS projects (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    description TEXT DEFAULT '',
    tags TEXT DEFAULT '',
    seed_slug TEXT UNIQUE,
    current_rev INTEGER NOT NULL DEFAULT 1,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS project_revisions (
    project_id TEXT NOT NULL,
    rev INTEGER NOT NULL,
    label TEXT NOT NULL,
    tool TEXT DEFAULT '',
    operation TEXT DEFAULT '',
    params TEXT DEFAULT '{}',
    size_bytes INTEGER DEFAULT 0,
    created_at TEXT NOT NULL,
    PRIMARY KEY (project_id, rev)
);
"""


def _now() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def projects_dir() -> Path:
    return depot_store.DEPOT_DIR / "projects"


def revision_path(project_id: str, rev: int) -> Path:
    return projects_dir() / project_id / f"r{rev}.svg"


def validate_svg(svg_text: str) -> None:
    """Raise ValueError unless the text is a well-formed SVG document."""
    if len(svg_text.encode("utf-8")) > MAX_SVG_BYTES:
        raise ValueError(f"SVG larger than {MAX_SVG_BYTES // (1024 * 1024)} MB")
    if "<!ENTITY" in svg_text:
        raise ValueError("SVG with entity declarations is not accepted")
    try:
        root = ET.fromstring(svg_text)
    except ET.ParseError as e:
        raise ValueError(f"Not well-formed XML: {e}") from e
    if root.tag.rsplit("}", 1)[-1] != "svg":
        raise ValueError(f"Root element is <{root.tag}>, expected <svg>")


_CANVAS_ATTRS = ("width", "height", "viewBox")
_SVG_NS = "{http://www.w3.org/2000/svg}"
_CONTAINERS = {"svg", "defs", "metadata", "title", "desc"}


def document_diff(before: Path, after: Path) -> dict[str, Any]:
    """What an operation changed: element counts per type, and canvas size.

    Inkscape rewrites the whole file on every export, so a byte comparison says
    "changed" even when nothing happened. Element counts and canvas geometry
    show what did. Style or path-data edits that keep counts and canvas the
    same are not detected here.
    """

    def load(path: Path) -> ET.Element:
        return ET.fromstring(path.read_text(encoding="utf-8", errors="replace"))

    def drawing_elements(root: ET.Element) -> Counter[str]:
        # Only SVG-namespace drawing elements: Inkscape adds a sodipodi:namedview
        # and an empty <defs> on every export, which is not a change to the art.
        return Counter(
            el.tag[len(_SVG_NS) :]
            for el in root.iter()
            if el.tag.startswith(_SVG_NS) and el.tag[len(_SVG_NS) :] not in _CONTAINERS
        )

    a_root, b_root = load(before), load(after)
    a, b = drawing_elements(a_root), drawing_elements(b_root)
    elements = {t: b[t] - a[t] for t in sorted(a.keys() | b.keys()) if b[t] != a[t]}
    canvas = {
        k: [a_root.get(k), b_root.get(k)] for k in _CANVAS_ATTRS if a_root.get(k) != b_root.get(k)
    }
    return {"elements": elements, "canvas": canvas}


def blank_svg(width: int = 800, height: int = 600) -> str:
    return (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        f'<svg xmlns="http://www.w3.org/2000/svg" '
        f'xmlns:inkscape="http://www.inkscape.org/namespaces/inkscape" '
        f'width="{width}" height="{height}" viewBox="0 0 {width} {height}">\n'
        '  <g inkscape:groupmode="layer" id="layer1" inkscape:label="Layer 1"/>\n'
        "</svg>\n"
    )


def _row(row: Any, revisions: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    out = {
        "id": row["id"],
        "name": row["name"],
        "description": row["description"],
        "tags": [t for t in (row["tags"] or "").split(",") if t],
        "is_builtin": row["seed_slug"] is not None,
        "seed_slug": row["seed_slug"],
        "current_rev": row["current_rev"],
        "created_at": row["created_at"],
        "updated_at": row["updated_at"],
    }
    if revisions is not None:
        out["revisions"] = revisions
    return out


def _insert(
    conn: Any,
    name: str,
    description: str,
    tags: list[str],
    svg: Path | str,
    seed_slug: str | None = None,
    label: str = "Created",
) -> str:
    project_id = str(uuid.uuid4())
    dest = revision_path(project_id, 1)
    dest.parent.mkdir(parents=True, exist_ok=True)
    if isinstance(svg, Path):
        shutil.copyfile(svg, dest)
    else:
        dest.write_text(svg, encoding="utf-8")
    now = _now()
    conn.execute(
        "INSERT INTO projects (id, name, description, tags, seed_slug, current_rev, "
        "created_at, updated_at) VALUES (?, ?, ?, ?, ?, 1, ?, ?)",
        (project_id, name, description, ",".join(tags), seed_slug, now, now),
    )
    conn.execute(
        "INSERT INTO project_revisions (project_id, rev, label, size_bytes, created_at) "
        "VALUES (?, 1, ?, ?, ?)",
        (project_id, label, dest.stat().st_size, now),
    )
    return project_id


def init_projects(seed_dir: Path | None = None) -> int:
    """Create tables and seed every demo whose slug is not in the DB yet."""
    seed_dir = seed_dir or SEED_DIR
    seeded = 0
    with depot_store._connect() as conn:
        conn.executescript(_SCHEMA)
        manifest = seed_dir / "manifest.json"
        if not manifest.exists():
            logger.warning("No demo project manifest at %s", manifest)
            return 0
        known = {r[0] for r in conn.execute("SELECT seed_slug FROM projects")}
        for demo in json.loads(manifest.read_text(encoding="utf-8"))["projects"]:
            src = seed_dir / demo["file"]
            if demo["slug"] in known or not src.exists():
                continue
            _insert(
                conn,
                demo["name"],
                demo.get("description", ""),
                demo.get("tags", []),
                src,
                seed_slug=demo["slug"],
                label="Demo",
            )
            seeded += 1
        conn.commit()
    if seeded:
        logger.info("Seeded %d demo projects", seeded)
    return seeded


def list_projects() -> list[dict[str, Any]]:
    with depot_store._connect() as conn:
        rows = conn.execute(
            "SELECT * FROM projects ORDER BY seed_slug IS NOT NULL, updated_at DESC"
        ).fetchall()
    return [_row(r) for r in rows]


def get_project(project_id: str) -> dict[str, Any] | None:
    with depot_store._connect() as conn:
        row = conn.execute("SELECT * FROM projects WHERE id = ?", (project_id,)).fetchone()
        if row is None:
            return None
        revs = conn.execute(
            "SELECT rev, label, tool, operation, params, size_bytes, created_at "
            "FROM project_revisions WHERE project_id = ? ORDER BY rev DESC",
            (project_id,),
        ).fetchall()
    revisions = [{**dict(r), "params": json.loads(r["params"] or "{}")} for r in revs]
    return _row(row, revisions)


def create_project(
    name: str, description: str = "", tags: list[str] | None = None, svg_text: str | None = None
) -> dict[str, Any]:
    label = "Created (blank)" if svg_text is None else "Imported"
    svg_text = blank_svg() if svg_text is None else svg_text
    validate_svg(svg_text)
    with depot_store._connect() as conn:
        project_id = _insert(conn, name, description, tags or [], svg_text, label=label)
        conn.commit()
    return get_project(project_id)  # type: ignore[return-value]


def update_project(
    project_id: str,
    name: str | None = None,
    description: str | None = None,
    tags: list[str] | None = None,
) -> dict[str, Any] | None:
    with depot_store._connect() as conn:
        row = conn.execute("SELECT * FROM projects WHERE id = ?", (project_id,)).fetchone()
        if row is None:
            return None
        conn.execute(
            "UPDATE projects SET name = ?, description = ?, tags = ?, updated_at = ? WHERE id = ?",
            (
                row["name"] if name is None else name,
                row["description"] if description is None else description,
                row["tags"] if tags is None else ",".join(tags),
                _now(),
                project_id,
            ),
        )
        conn.commit()
    return get_project(project_id)


def delete_project(project_id: str) -> bool:
    """Delete a user project and its files. Demo projects are refused."""
    with depot_store._connect() as conn:
        row = conn.execute("SELECT * FROM projects WHERE id = ?", (project_id,)).fetchone()
        if row is None:
            return False
        if row["seed_slug"] is not None:
            raise ValueError("Demo projects cannot be deleted; duplicate one to get your own copy")
        conn.execute("DELETE FROM project_revisions WHERE project_id = ?", (project_id,))
        conn.execute("DELETE FROM projects WHERE id = ?", (project_id,))
        conn.commit()
    shutil.rmtree(projects_dir() / project_id, ignore_errors=True)
    return True


def duplicate_project(project_id: str, name: str | None = None) -> dict[str, Any] | None:
    src = get_project(project_id)
    if src is None:
        return None
    with depot_store._connect() as conn:
        new_id = _insert(
            conn,
            name or f"{src['name']} (copy)",
            src["description"],
            src["tags"],
            revision_path(project_id, src["current_rev"]),
            label=f"Copied from {src['name']} r{src['current_rev']}",
        )
        conn.commit()
    return get_project(new_id)


def add_revision(
    project_id: str,
    svg_file: Path,
    label: str,
    tool: str = "",
    operation: str = "",
    params: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Move ``svg_file`` in as the next revision and make it current."""
    with depot_store._connect() as conn:
        row = conn.execute(
            "SELECT MAX(rev) AS rev FROM project_revisions WHERE project_id = ?", (project_id,)
        ).fetchone()
        if row["rev"] is None:
            raise KeyError(project_id)
        rev = row["rev"] + 1
        dest = revision_path(project_id, rev)
        shutil.move(str(svg_file), dest)
        now = _now()
        conn.execute(
            "INSERT INTO project_revisions (project_id, rev, label, tool, operation, params, "
            "size_bytes, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (
                project_id,
                rev,
                label,
                tool,
                operation,
                json.dumps(params or {}),
                dest.stat().st_size,
                now,
            ),
        )
        conn.execute(
            "UPDATE projects SET current_rev = ?, updated_at = ? WHERE id = ?",
            (rev, now, project_id),
        )
        conn.commit()
    return get_project(project_id)  # type: ignore[return-value]


def revert(project_id: str, rev: int) -> dict[str, Any] | None:
    """Make an earlier revision current again, as a new revision (history is kept)."""
    if get_project(project_id) is None:
        return None
    src = revision_path(project_id, rev)
    if not src.exists():
        raise ValueError(f"Revision {rev} does not exist")
    tmp = src.with_name(f"revert-{uuid.uuid4().hex}.svg")
    shutil.copyfile(src, tmp)
    return add_revision(project_id, tmp, f"Reverted to r{rev}")


# --- Editing in the Inkscape GUI -------------------------------------------
# Revision files never change, so the GUI edits a working copy (edit.svg).
# edit.json records the revision it came from and its mtime at that moment;
# "Save Inkscape edits" turns the copy into the next revision.


def edit_path(project_id: str) -> Path:
    return projects_dir() / project_id / "edit.svg"


def _edit_meta_path(project_id: str) -> Path:
    return projects_dir() / project_id / "edit.json"


def edit_status(project_id: str) -> dict[str, Any] | None:
    """The open working copy, or None. ``modified`` = saved since it was opened."""
    path, meta_path = edit_path(project_id), _edit_meta_path(project_id)
    if not path.exists() or not meta_path.exists():
        return None
    meta = json.loads(meta_path.read_text(encoding="utf-8"))
    return {
        "path": str(path),
        "base_rev": meta["base_rev"],
        "opened_at": meta["opened_at"],
        "modified": path.stat().st_mtime_ns != meta["mtime_ns"],
    }


def start_edit(project_id: str) -> dict[str, Any] | None:
    """Create the working copy from the current revision, or reuse an open one.

    An existing copy is never overwritten: it may hold unsaved-to-depot work.
    """
    project = get_project(project_id)
    if project is None:
        return None
    status = edit_status(project_id)
    if status is not None:
        return {**status, "reused": True}
    path = edit_path(project_id)
    shutil.copyfile(revision_path(project_id, project["current_rev"]), path)
    meta = {
        "base_rev": project["current_rev"],
        "opened_at": _now(),
        "mtime_ns": path.stat().st_mtime_ns,
    }
    _edit_meta_path(project_id).write_text(json.dumps(meta), encoding="utf-8")
    return {**edit_status(project_id), "reused": False}  # type: ignore[dict-item]


def discard_edit(project_id: str) -> bool:
    existed = edit_path(project_id).exists()
    edit_path(project_id).unlink(missing_ok=True)
    _edit_meta_path(project_id).unlink(missing_ok=True)
    return existed


def commit_edit(project_id: str) -> dict[str, Any]:
    """Store the working copy as the next revision and close it.

    Raises LookupError when no copy is open, ValueError when it is not valid SVG.
    """
    status = edit_status(project_id)
    if status is None:
        raise LookupError("No Inkscape working copy is open for this project")
    path = edit_path(project_id)
    validate_svg(path.read_text(encoding="utf-8", errors="replace"))
    project = get_project(project_id)
    assert project is not None
    diff = document_diff(revision_path(project_id, project["current_rev"]), path)
    tmp = path.with_name(f"edit-{uuid.uuid4().hex}.svg")
    shutil.copyfile(path, tmp)
    updated = add_revision(
        project_id,
        tmp,
        f"Edited in Inkscape (from r{status['base_rev']})",
        "inkscape",
        "gui_edit",
    )
    discard_edit(project_id)
    return {"project": updated, "diff": diff, "changed": bool(diff["elements"] or diff["canvas"])}
