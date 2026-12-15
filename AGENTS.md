# inkscape-mcp — Agent Guide

## Overview
MCP server for Inkscape-backed SVG and vector operations (FastMCP 3.2.0+)

## Entry Points
- `uv run inkscape-mcp` → `inkscape_mcp.main:main`

## Standalone Desktop Installer Required
Inkscape MUST be installed via the **classic desktop installer** from https://inkscape.org/release/
The Microsoft Store version is **sandboxed** and its `inkscape.exe` cannot run CLI commands — the server will fail with "Access Denied" when calling `inkscape --version` or any batch operation.

Verify: `& "C:\Program Files\Inkscape\bin\inkscape.exe" --version`
Custom path: set `INKSCAPE_PATH` env var

## Standards
- FastMCP 3.2+ portmanteau tool pattern — tools use `operation` enum param
- Responses: structured dicts with `success`, `message`, domain-specific fields
- Dual transport: stdio (Claude Desktop) + HTTP (`MCP_TRANSPORT=http`)
- See [mcp-central-docs](https://github.com/sandraschi/mcp-central-docs) for fleet-wide coding standards

## Key Files
- `README.md` — full documentation
- `pyproject.toml` — build config and entry points
- `CLAUDE.md` — Claude Code context (if present)

Install docs: follow mcp-central-docs/standards/AGENT_INSTALL_REFERENCE.md


## Fleet rules: line endings and branches

- Line endings are LF only (UTF-8, no BOM); only `.bat` and `.cmd` keep CRLF. The repo's
  `.gitattributes` (`* text=auto eol=lf`) and `.editorconfig` enforce this; do not remove or
  loosen them. If a tool wrote CRLF, convert your own files back to LF before committing, and
  never commit a whole-file line-ending diff.
- One trunk: work on the default branch. Do not leave `agent/*`, feature or WIP branches behind.
  If a risky change needs isolation, use a short-lived branch or worktree, rebase it onto the
  trunk, merge it and delete it before you finish.
- Before pushing, `git fetch` and rebase onto the remote trunk. Never force-push the trunk.
- Full rules: `mcp-central-docs/templates/agent_kit/AGENTS.md` and
  `mcp-central-docs/standards/GIT_AND_GITHUB.md`.
