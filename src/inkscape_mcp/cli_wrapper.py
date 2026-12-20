"""
Minimal Inkscape CLI Wrapper for essential vector graphics operations.

This module provides core Inkscape command-line functionality for MCP operations.
"""

import asyncio
import itertools
import logging
import os
from pathlib import Path

_app_id_tag_counter = itertools.count()

# stderr lines that mean the requested work did not happen, although Inkscape
# still exits 0 (verified on 1.4.4).
_FATAL_STDERR_MARKERS = (
    "could not find action for",  # InkscapeApplication::parse_actions
    "InkFileExportCmd::do_export:",  # unknown/missing export type, export refused
)

logger = logging.getLogger(__name__)


class InkscapeCliError(Exception):
    """Base exception for Inkscape CLI operations."""

    pass


class InkscapeTimeoutError(InkscapeCliError):
    """Exception for Inkscape operation timeouts."""

    pass


class InkscapeExecutionError(InkscapeCliError):
    """Exception for Inkscape execution failures."""

    pass


class InkscapeCliWrapper:
    """
    Minimal Inkscape CLI wrapper for essential vector graphics operations.
    """

    def __init__(self, config):
        """
        Initialize wrapper with config.
        """
        self.config = config
        self.logger = logging.getLogger(__name__)

        # Basic validation
        if not hasattr(config, "inkscape_executable") or not config.inkscape_executable:
            raise InkscapeCliError("Inkscape executable not configured")

        if not Path(config.inkscape_executable).exists():
            raise InkscapeCliError(f"Inkscape executable not found: {config.inkscape_executable}")

        # --app-id-tag (used in _execute_command) was added in Inkscape 1.1;
        # None until the first command tells us whether it's accepted.
        self._app_id_tag_supported: bool | None = None

    async def export_file(
        self,
        input_path: str,
        output_path: str,
        export_type: str = "png",
        dpi: int = 300,
        export_area: str = "drawing",
        timeout: int | None = None,
    ) -> str:
        """
        Export SVG file to raster or vector format using Inkscape CLI.

        Args:
            input_path: Input SVG file path
            output_path: Output file path
            export_type: Export format (png, pdf, eps, svg)
            dpi: Resolution for raster exports (ignored for vector formats)
            export_area: Export area (drawing, page, or custom coordinates)
            timeout: Operation timeout in seconds

        Returns:
            str: Inkscape output

        Raises:
            InkscapeExecutionError: If execution fails
            InkscapeTimeoutError: If operation times out
        """
        timeout = timeout or self.config.process_timeout

        # Build command arguments
        cmd_args = [
            self.config.inkscape_executable,
            "--export-type",
            export_type,
            "--export-filename",
            output_path,
        ]

        # Add DPI for raster formats
        if export_type.lower() in ["png", "jpg", "jpeg", "tiff", "bmp"]:
            cmd_args.extend(["--export-dpi", str(dpi)])

        # Add export area
        if export_area == "drawing":
            cmd_args.append("--export-area-drawing")
        elif export_area == "page":
            cmd_args.append("--export-area-page")
        elif export_area.startswith("custom:"):
            # Custom coordinates: "custom:x0:y0:x1:y1"
            coords = export_area.split(":", 1)[1]
            cmd_args.extend(["--export-area", coords])

        # Add input file
        cmd_args.append(input_path)

        return await self._execute_command(cmd_args, timeout)

    async def query_object(
        self,
        input_path: str,
        object_id: str,
        query_type: str = "bbox",
        timeout: int | None = None,
    ) -> str:
        """
        Query object properties from SVG file using Inkscape CLI.

        Args:
            input_path: Input SVG file path
            object_id: ID of object to query
            query_type: Type of query (bbox, x, y, width, height, all)
            timeout: Operation timeout in seconds

        Returns:
            str: Query result output

        Raises:
            InkscapeExecutionError: If execution fails
            InkscapeTimeoutError: If operation times out
        """
        timeout = timeout or self.config.process_timeout

        # Build command arguments
        cmd_args = [self.config.inkscape_executable, "--query-id", object_id]

        # Add specific query type
        if query_type == "bbox":
            # Inkscape has no --query-bbox; a bbox is x, y, width, height.
            cmd_args.extend(["--query-x", "--query-y", "--query-width", "--query-height"])
        elif query_type == "x":
            cmd_args.append("--query-x")
        elif query_type == "y":
            cmd_args.append("--query-y")
        elif query_type == "width":
            cmd_args.append("--query-width")
        elif query_type == "height":
            cmd_args.append("--query-height")
        elif query_type == "all":
            # Query all properties
            pass

        # Add input file
        cmd_args.append(input_path)

        return await self._execute_command(cmd_args, timeout)

    async def _execute_actions(
        self,
        input_path: str,
        actions: list[str] | str,
        output_path: str | None = None,
        timeout: int | None = None,
        extra_args: list[str] | None = None,
    ) -> str:
        """
        Execute Inkscape actions using the --actions flag.

        Args:
            input_path: Input SVG file path
            actions: Inkscape action IDs, as a list or an already ";"-joined string
            output_path: Optional output path
            timeout: Operation timeout in seconds
            extra_args: CLI options with no action equivalent (e.g. --vacuum-defs)

        Returns:
            str: Inkscape output

        Raises:
            InkscapeExecutionError: If execution fails
            InkscapeTimeoutError: If operation times out
        """
        timeout = timeout or self.config.process_timeout

        cmd_args = [self.config.inkscape_executable]

        # Use --batch-process for headless operation (prevents GUI flashes)
        cmd_args.append("--batch-process")
        cmd_args.extend(extra_args or [])

        # A plain string is an already-joined chain. Joining it again would
        # put ";" between every character.
        actions_str = actions if isinstance(actions, str) else ";".join(actions)

        # Add input file
        cmd_args.append(str(Path(input_path).resolve()))

        if output_path:
            # Actions run before the --export-filename option is applied, so the
            # chain itself must set the filename ahead of export-do, or Inkscape
            # refuses with "InkFileExportCmd::do_export: No export type specified".
            resolved_out = str(Path(output_path).resolve())
            if "export-filename:" not in actions_str:
                actions_str += f";export-filename:{resolved_out}"
            if "export-do" not in actions_str:
                actions_str += ";export-do"

        # No --export-filename CLI option on top: with an export already in the
        # chain it triggers a second end-of-run export that fails with
        # "do_export: No export type specified" (verified on 1.4.4).
        cmd_args.append(f"--actions={actions_str}")

        return await self._execute_command(cmd_args, timeout)

    async def execute_actions(
        self,
        input_path: str,
        actions: list[str],
        output_path: str | None = None,
        timeout: int | None = None,
    ) -> str:
        """
        Execute a sequence of Inkscape actions using --batch-process.

        Args:
            input_path: Input file path
            actions: List of action IDs to execute
            output_path: Optional output path
            timeout: Operation timeout in seconds

        Returns:
            str: Inkscape output

        Raises:
            InkscapeExecutionError: If execution fails
            InkscapeTimeoutError: If operation times out
        """
        return await self._execute_actions(input_path, actions, output_path, timeout)

    async def get_document_info(self, input_path: str, timeout: int | None = None) -> str:
        """
        Get document information and metadata from SVG file.

        Args:
            input_path: Input SVG file path
            timeout: Operation timeout in seconds

        Returns:
            str: Document information output

        Raises:
            InkscapeExecutionError: If execution fails
            InkscapeTimeoutError: If operation times out
        """
        timeout = timeout or self.config.process_timeout

        # Build command arguments for document info
        cmd_args = [
            self.config.inkscape_executable,
            "--query-all",  # Get all object information
            input_path,
        ]

        return await self._execute_command(cmd_args, timeout)

    async def _execute_command(self, cmd_args: list[str], timeout: int) -> str:
        """
        Execute command with proper error handling and logging.
        """
        try:
            # GTK apps (incl. the snap-packaged Inkscape that's the default
            # on Ubuntu) activate a single running instance over D-Bus instead
            # of starting a new process when one is already open - e.g. the
            # user has Inkscape's GUI open. The CLI invocation then just
            # raises/forwards to that window: exit code 0, no output, and the
            # requested batch-process/export silently never happens.
            # --app-id-tag (Inkscape 1.1+) forces each invocation to be its
            # own instance. Older Inkscape rejects the unknown flag, so this
            # is dropped after a first failed attempt on such installs.
            use_app_id_tag = self._app_id_tag_supported is not False
            full_cmd_args = (
                [
                    *cmd_args[:1],
                    f"--app-id-tag=mcp{next(_app_id_tag_counter)}",
                    *cmd_args[1:],
                ]
                if use_app_id_tag
                else cmd_args
            )

            output, err_text, returncode = await self._run_subprocess(full_cmd_args, timeout)

            if (
                use_app_id_tag
                and self._app_id_tag_supported is None
                and returncode != 0
                and "app-id-tag" in err_text
            ):
                # Unsupported on this (older) Inkscape build - retry once
                # without it and remember not to use it again.
                self._app_id_tag_supported = False
                output, err_text, returncode = await self._run_subprocess(cmd_args, timeout)
            elif self._app_id_tag_supported is None:
                self._app_id_tag_supported = True

            if returncode != 0:
                error_msg = f"Inkscape command failed with return code {returncode}: {output}"
                if err_text.strip():
                    error_msg += f"\nstderr: {err_text}"
                raise InkscapeExecutionError(error_msg)

            # Inkscape exits 0 when it skips an unknown action or refuses an
            # export, so the exit code alone reports success for a no-op run
            # (audit 2026-12-12 sec 2). These stderr markers are hard failures.
            fatal = [
                line.strip()
                for line in err_text.splitlines()
                if any(marker in line for marker in _FATAL_STDERR_MARKERS)
            ]
            if fatal:
                raise InkscapeExecutionError(
                    "Inkscape reported an error despite exit code 0: " + "; ".join(fatal)
                )

            if err_text.strip():
                # Benign diagnostics on success: visible in logs, kept out
                # of the parsed query result.
                logger.debug("Inkscape stderr (ignored): %s", err_text.strip())

            return output

        except FileNotFoundError:
            raise InkscapeExecutionError(
                f"Inkscape executable not found: {self.config.inkscape_executable}"
            ) from None
        except InkscapeCliError:
            # Already a well-formed InkscapeTimeoutError/InkscapeExecutionError raised above -
            # let it propagate as-is instead of re-wrapping it into InkscapeExecutionError.
            raise
        except Exception as e:
            raise InkscapeExecutionError(f"Command execution failed: {e}") from e

    async def _run_subprocess(self, cmd_args: list[str], timeout: int) -> tuple[str, str, int]:
        """Run one subprocess and return (stdout, stderr, returncode)."""
        process = await asyncio.create_subprocess_exec(
            *cmd_args,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
            env=self._get_environment(),
        )

        try:
            stdout, stderr = await asyncio.wait_for(process.communicate(), timeout=timeout)
        except TimeoutError as te:
            process.kill()
            await process.wait()
            raise InkscapeTimeoutError(f"Command timed out after {timeout} seconds") from te

        # Decode the streams separately. Inkscape diagnostics (fontconfig/GTK
        # warnings, etc.) go to stderr and must NEVER be concatenated onto
        # stdout: --query-* output is parsed downstream and any leaked
        # diagnostic corrupts it (issue #8: non-ASCII install paths +
        # fontconfig error).
        return (
            stdout.decode("utf-8", errors="replace"),
            stderr.decode("utf-8", errors="replace"),
            # communicate() has returned, so returncode is set; -1 only guards the type.
            process.returncode if process.returncode is not None else -1,
        )

    def _get_environment(self) -> dict[str, str]:
        """
        Get environment variables for subprocess execution.

        ``C.UTF-8`` is only forced on POSIX, where it is meaningful. On
        Windows it makes fontconfig resolve its config path as UTF-8, which
        breaks non-ASCII install paths (e.g. ``E:\\功能性\\Inkscape``):
        the conversion drops those bytes and every Inkscape invocation
        prints ``Fontconfig error: Cannot load default config file`` on
        stderr (issue #8). Unsetting LANG/LC_ALL on Windows leaves stderr
        empty in all tested configurations.
        """
        env = os.environ.copy()

        if os.name == "nt":
            # Windows: never force a POSIX locale; drop inherited values so
            # fontconfig falls back to native path handling.
            env.pop("LANG", None)
            env.pop("LC_ALL", None)
            return env

        # POSIX: ensure UTF-8 output parsing.
        env["LANG"] = "C.UTF-8"
        env["LC_ALL"] = "C.UTF-8"

        return env


# Backward compatibility alias for legacy code
GimpCliWrapper = InkscapeCliWrapper
