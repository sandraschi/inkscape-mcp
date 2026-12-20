"""Project depot REST endpoints (see project_store.py for the model).

Registered from depot_routes.register_depot_routes, so app.py needs no change.
``apply`` runs any MCP tool that takes ``input_path``/``output_path`` on the
project's current SVG and stores the output as the next revision.
"""

from __future__ import annotations

import logging
import uuid
from typing import Any

from fastapi import APIRouter
from fastapi import HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel

from . import project_store
from .depot_routes import CallTool
from .depot_routes import _tool_error
from .depot_routes import _tool_ok

logger = logging.getLogger("project_routes")

# One-click operations offered in the webapp. Each takes the whole document
# (select-all or no selection), so it works on any project without object ids.
QUICK_ACTIONS: list[dict[str, Any]] = [
    {"id": "object_to_path", "label": "Objects to paths", "group": "Paths",
     "description": "Convert every shape and text object to a path.",
     "tool": "inkscape_vector", "operation": "object_to_path", "params": {}},
    {"id": "union", "label": "Union all", "group": "Boolean",
     "description": "Merge every shape into one path.",
     "tool": "inkscape_vector", "operation": "apply_boolean",
     "params": {"operation_type": "union", "select_all": True}},
    {"id": "combine", "label": "Combine paths", "group": "Paths",
     "description": "Combine all paths into one compound path (no boolean).",
     "tool": "inkscape_vector", "operation": "path_combine", "params": {}},
    {"id": "break_apart", "label": "Break apart", "group": "Paths",
     "description": "Split compound paths into separate paths.",
     "tool": "inkscape_vector", "operation": "path_break_apart", "params": {}},
    {"id": "fit_canvas", "label": "Fit canvas to drawing", "group": "Document",
     "description": "Resize the page to the drawing's bounding box.",
     "tool": "inkscape_vector", "operation": "fit_canvas_to_drawing", "params": {}},
    {"id": "optimize", "label": "Remove unused defs", "group": "Cleanup",
     "description": "Vacuum gradients, filters and markers nothing uses.",
     "tool": "inkscape_vector", "operation": "optimize_svg", "params": {}},
    {"id": "scour", "label": "Plain SVG", "group": "Cleanup",
     "description": "Unlink clones, vacuum defs and drop Inkscape-only markup.",
     "tool": "inkscape_vector", "operation": "scour_svg", "params": {}},
]  # fmt: skip


class ProjectCreate(BaseModel):
    name: str
    description: str = ""
    tags: list[str] = []
    svg: str | None = None


class ProjectUpdate(BaseModel):
    name: str | None = None
    description: str | None = None
    tags: list[str] | None = None


class DuplicateIn(BaseModel):
    name: str | None = None


class ApplyIn(BaseModel):
    tool: str
    operation: str
    params: dict[str, Any] = {}
    label: str | None = None


class RevertIn(BaseModel):
    rev: int


def _require(project_id: str) -> dict[str, Any]:
    project = project_store.get_project(project_id)
    if project is None:
        raise HTTPException(status_code=404, detail="Project not found")
    return project


def register_project_routes(router: APIRouter, call_tool: CallTool) -> None:
    project_store.init_projects()

    @router.get("/depot/projects/quick-actions")
    async def quick_actions() -> list[dict[str, Any]]:
        return QUICK_ACTIONS

    @router.get("/depot/projects")
    async def list_projects() -> list[dict[str, Any]]:
        return project_store.list_projects()

    @router.post("/depot/projects")
    async def create_project(body: ProjectCreate) -> dict[str, Any]:
        try:
            return project_store.create_project(body.name, body.description, body.tags, body.svg)
        except ValueError as e:
            raise HTTPException(status_code=422, detail=str(e)) from e

    @router.get("/depot/projects/{project_id}")
    async def get_project(project_id: str) -> dict[str, Any]:
        return _require(project_id)

    @router.patch("/depot/projects/{project_id}")
    async def update_project(project_id: str, body: ProjectUpdate) -> dict[str, Any]:
        project = project_store.update_project(project_id, body.name, body.description, body.tags)
        if project is None:
            raise HTTPException(status_code=404, detail="Project not found")
        return project

    @router.delete("/depot/projects/{project_id}")
    async def delete_project(project_id: str) -> dict[str, bool]:
        try:
            ok = project_store.delete_project(project_id)
        except ValueError as e:
            raise HTTPException(status_code=403, detail=str(e)) from e
        if not ok:
            raise HTTPException(status_code=404, detail="Project not found")
        return {"success": True}

    @router.post("/depot/projects/{project_id}/duplicate")
    async def duplicate_project(project_id: str, body: DuplicateIn) -> dict[str, Any]:
        project = project_store.duplicate_project(project_id, body.name)
        if project is None:
            raise HTTPException(status_code=404, detail="Project not found")
        return project

    @router.get("/depot/projects/{project_id}/svg")
    async def get_svg(project_id: str, rev: int = 0, download: bool = False) -> FileResponse:
        project = _require(project_id)
        path = project_store.revision_path(project_id, rev or project["current_rev"])
        if not path.exists():
            raise HTTPException(status_code=404, detail="Revision not found")
        filename = f"{project['name']}-r{rev or project['current_rev']}.svg"
        return FileResponse(
            path,
            media_type="image/svg+xml",
            filename=filename if download else None,
            # Revisions never change once written, but "current" does.
            headers={"Cache-Control": "no-cache"},
        )

    @router.post("/depot/projects/{project_id}/apply")
    async def apply(project_id: str, body: ApplyIn) -> dict[str, Any]:
        project = _require(project_id)
        current = project_store.revision_path(project_id, project["current_rev"])
        pending = current.with_name(f"pending-{uuid.uuid4().hex}.svg")
        params = {
            **body.params,
            "operation": body.operation,
            "input_path": str(current),
            "output_path": str(pending),
        }
        result = await call_tool(body.tool, params)
        if not _tool_ok(result) or not pending.exists():
            pending.unlink(missing_ok=True)
            error = _tool_error(result) if not _tool_ok(result) else "tool wrote no output file"
            return {"success": False, "error": error, "project": project, "result": result}
        try:
            project_store.validate_svg(pending.read_text(encoding="utf-8", errors="replace"))
        except ValueError as e:
            pending.unlink(missing_ok=True)
            return {"success": False, "error": f"tool output is not SVG: {e}", "project": project}
        diff = project_store.document_diff(current, pending)
        updated = project_store.add_revision(
            project_id,
            pending,
            body.label or f"{body.tool}.{body.operation}",
            body.tool,
            body.operation,
            body.params,
        )
        return {
            "success": True,
            # Bytes differ after almost any Inkscape export; this is the honest signal.
            "changed": bool(diff["elements"] or diff["canvas"]),
            "diff": diff,
            "project": updated,
            "result": result,
        }

    @router.post("/depot/projects/{project_id}/revert")
    async def revert(project_id: str, body: RevertIn) -> dict[str, Any]:
        _require(project_id)
        try:
            return project_store.revert(project_id, body.rev)  # type: ignore[return-value]
        except ValueError as e:
            raise HTTPException(status_code=404, detail=str(e)) from e
