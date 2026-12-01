"""PyInstaller / MCPB entry point - dual transport.

Detects MCP_PORT env var (set by Tauri backend.rs) and switches to HTTP mode.
When no env vars are set, runs stdio mode (Claude Desktop / mcpb bundle).
"""

import os
import sys
from pathlib import Path

# Absolute, not CWD-relative: a bundle can be launched with any working
# directory (Claude Desktop's `uv run --directory ${PWD}` sets cwd to the
# bundle root, but nothing else here should have to assume that holds).

# Startup diagnostics (PR #7, krolco). Files live under the current user's own
# LOCALAPPDATA, never a path tied to one machine.
#   run_server_crash.log - always written when main() raises: under Claude
#                          Desktop this process's stderr is otherwise lost.
#   run_server_debug.log - per-start trace, opt-in: INKSCAPE_MCP_DEBUG_LOG=1.
_LOG_DIR = Path(os.environ.get("LOCALAPPDATA") or Path.home()) / "ai.fleet.inkscape-mcp"
_DBG = _LOG_DIR / "run_server_debug.log"
_CRASH = _LOG_DIR / "run_server_crash.log"
_DEBUG_LOG = os.environ.get("INKSCAPE_MCP_DEBUG_LOG", "").strip().lower() in ("1", "true", "yes")


def _log(path: Path, text: str) -> None:
    """Append to a diagnostics file. Logging must never break startup."""
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("a", encoding="utf-8") as f:
            f.write(text)
    except Exception:
        pass


def _debug(text: str) -> None:
    if _DEBUG_LOG:
        _log(_DBG, text)


_debug(
    f"\n=== run_server.py started PID={os.getpid()} at {__import__('datetime').datetime.now()} ===\n"
    f"  CWD: {Path.cwd()}\n"
    f"  MCP_PORT: {os.environ.get('MCP_PORT', '(unset)')}\n"
    f"  MCP_HOST: {os.environ.get('MCP_HOST', '(unset)')}\n"
    f"  INKSCAPE_TAURI: {os.environ.get('INKSCAPE_TAURI', '(unset)')}\n"
    f"  sys.argv: {sys.argv}\n"
)

sys.path.insert(0, str(Path(__file__).resolve().parent / "src"))

# Tell opentelemetry which context implementation to use before any import
# triggers it. Without this, PyInstaller's frozen environment cannot discover
# the contextvars context via entry points, causing StopIteration.
os.environ.setdefault("OTEL_PYTHON_CONTEXT", "contextvars_context")

# Eager-import stdlib C extensions that are lazy-imported by other modules
# and missed by PyInstaller's static analysis (plex-mcp postmortem).
# (E402: these imports must come after the sys.path and env setup above.)
import _datetime  # noqa: E402, F401
import _strptime  # noqa: E402, F401

import cachetools  # noqa: E402, F401

from inkscape_mcp.main import main  # noqa: E402

# Gated behind __name__ == "__main__" so mcpb/verify_pack.py's import-isolation
# check (runpy.run_path(..., run_name="__mcpb_verify__")) can load this module
# far enough to populate sys.modules["inkscape_mcp"] without actually starting
# the server - which would otherwise block forever on stdio's stdin read loop
# during what is supposed to be a fast, non-interactive packaging check.
if __name__ == "__main__":
    # Only the documented MCP_PORT switches to HTTP. The generic PORT variable is
    # set by many unrelated tools and used to push a plain stdio launch into HTTP
    # mode on a fixed port (PR #7).
    port = os.environ.get("MCP_PORT")
    if port:
        host = os.environ.get("MCP_HOST", "127.0.0.1")
        sys.argv = ["run_server.py", "--mode", "http", "--host", host, "--port", str(port)]

    _debug(f"  calling main() with sys.argv={sys.argv}\n")

    try:
        main()
    except BaseException as exc:
        # SystemExit(0) and Ctrl+C are normal ways out, not crashes.
        if not isinstance(exc, KeyboardInterrupt) and not (
            isinstance(exc, SystemExit) and exc.code in (0, None)
        ):
            import traceback

            _log(
                _CRASH,
                f"\n=== run_server.py PID={os.getpid()} at {__import__('datetime').datetime.now()} ===\n"
                f"  sys.argv: {sys.argv}\n"
                f"  main() RAISED {type(exc).__name__}: {exc}\n"
                f"{traceback.format_exc()}\n",
            )
        raise

    _debug("  main() returned\n")
