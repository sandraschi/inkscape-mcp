"""System operations and diagnostics for Inkscape MCP server.

PORTMANTEAU PATTERN RATIONALE:
Consolidates 7 system management operations into single interface. Prevents tool explosion
while maintaining
clean separation of concerns. Follows FastMCP 2.14.1+ SOTA standards.

SUPPORTED OPERATIONS:
- status: Get comprehensive server and Inkscape status
- help: Get help information and tool descriptions
- diagnostics: Run diagnostic checks and system readiness
- version: Get server version and protocol information
- config: View current configuration settings
- list_extensions: Discover and list locally-installed Inkscape extensions
- execute_extension: Execute Inkscape extensions with parameters (currently disabled - see operation)
- search_extensions: Search inkscape.org's live online extension gallery
- install_extension: Download and install a gallery extension (verified-only by default)
- uninstall_extension: Remove an extension this server installed
- list_managed_extensions: List extensions installed via this server

OPERATIONS DETAIL:

**Status & Health**:
  - status: Get comprehensive server and Inkscape status, tool availability, and system health

**Version Information**:
  - version: Get server version, protocol version, architecture, and Inkscape requirements

**Diagnostics**:
  - diagnostics: Run diagnostic checks to verify configuration, dependencies, and system readiness

**Help & Documentation**:
  - help: Get comprehensive help information including tool descriptions and getting started guide

**Extension Management**:
  - list_extensions: Discover and list all available Inkscape extensions with metadata
  - execute_extension: Execute Inkscape extensions with parameters and file I/O

**Configuration**:
  - config: View current configuration including Inkscape executable path, timeouts, and settings

Args:
    operation (Literal, required): The system operation to perform. Must be one of:
        "status", "help", "diagnostics",
        "version", "config", "list_extensions", "execute_extension".
        - "status": Get server and Inkscape status (no additional parameters)
        - "help": Get help information and tool descriptions (no additional parameters)
        - "diagnostics": Run diagnostic checks (no additional parameters)
        - "version": Get version information (no additional parameters)
        - "config": View current configuration (no additional parameters)
        - "list_extensions": List available Inkscape extensions (no additional parameters)
        - "execute_extension": Execute Inkscape extension (requires: extension_id, additional
        parameters)

    extension_id (str | None): Identifier for Inkscape extension. Required for:
        execute_extension operation.

    cli_wrapper (Any): Injected CLI wrapper dependency. Required. Handles Inkscape command
        execution.

    config (Any): Injected configuration dependency. Required. Contains Inkscape executable path
        and settings.

Returns:
    FastMCP 2.14.1+ Enhanced Response Pattern with success/error states, execution timing,
    next steps, and recovery options for failed operations.

Examples:
    # Get server status
    result = await inkscape_system(
        operation="status"
    )

    # Get help information
    result = await inkscape_system(
        operation="help"
    )

    # Run diagnostics
    result = await inkscape_system(
        operation="diagnostics"
    )

    Success Response (status operation):
    {
      "success": true,
      "operation": "status",
      "summary": "System status retrieved successfully",
      "result": {
        "data": {
          "server": {
            "name": "Inkscape MCP Server",
            "version": "1.1.0",
            "status": "running"
          },
          "inkscape": {
            "available": true,
            "version": "Inkscape 1.2.1",
            "executable": "C:\\Program Files\\Inkscape\\bin\\inkscape.exe"
          },
          "tools": {
            "file": "available",
            "vector": "available",
            "analysis": "available",
            "system": "available"
          }
        },
        "execution_time_ms": 45.67
      },
      "next_steps": ["Use inkscape_file for basic operations",
        "Run diagnostics if issues detected"],
      "context": {
        "operation_details": "All systems operational"
      },
      "suggestions": ["Verify Inkscape version meets requirements",
        "Check configuration if tools unavailable"],
      "follow_up_questions": ["Need help getting started?", "Experiencing any issues?"]
    }

    Success Response (help operation):
    {
      "success": true,
      "operation": "help",
      "summary": "Help information retrieved",
      "result": {
        "data": {
          "server": "Inkscape MCP Server",
          "description": "Professional vector graphics and SVG editing through Model Context
            Protocol",
          "tools": [
            "inkscape_file: Basic file operations",
            "inkscape_vector: Advanced vector operations",
            "inkscape_analysis: Document analysis",
            "inkscape_system: System operations"
          ],
          "getting_started": [
            "Ensure Inkscape 1.0+ is installed",
            "Use inkscape_file for basic operations",
            "Use inkscape_vector for advanced vector editing"
          ]
        },
        "execution_time_ms": 12.34
      },
      "next_steps": ["Try inkscape_file load operation", "Explore inkscape_vector operations"],
      "context": {
        "operation_details": "Complete tool reference available"
      },
      "suggestions": ["Start with file operations", "Progress to vector operations"],
      "follow_up_questions": ["Which operation would you like to try first?",
        "Need examples for specific operations?"]
    }

    Error Response (Error Recovery Pattern):
    {
      "success": false,
      "operation": "operation_name",
      "error": "Error type (e.g., ValueError)",
      "message": "Human-readable error description",
      "recovery_options": ["Verify operation name is correct", "Check configuration is loaded",
        "Ensure Inkscape is installed"],
      "diagnostic_info": {
        "config_loaded": false,
        "inkscape_available": false,
        "operation_valid": true
      },
      "alternative_solutions": ["Run diagnostics operation", "Check server logs",
        "Verify installation"]
    }

Examples:
    # Get comprehensive system status
    result = await inkscape_system(
        operation="status"
    )

    # Get version information
    result = await inkscape_system(
        operation="version"
    )

    # Run diagnostic checks
    result = await inkscape_system(
        operation="diagnostics"
    )

    # Get help information
    result = await inkscape_system(
        operation="help"
    )

    # View current configuration
    result = await inkscape_system(
        operation="config"
    )

Errors:
    - ValueError: Invalid operation or parameter values
        Recovery options:
        - Verify operation is one of: status, help, diagnostics, version, config
        - Check operation name spelling and case sensitivity
        - Ensure no additional parameters are provided for system operations

    - FileNotFoundError: Configuration file not found
        Recovery options:
        - Verify configuration file exists in expected location
        - Check file permissions (read access required)
        - Ensure configuration is properly initialized
        - Run diagnostics to identify configuration issues

    - PermissionError: Insufficient permissions for system operations
        Recovery options:
        - Check user permissions for reading configuration
        - Verify file system permissions
        - Run with appropriate user privileges
        - Check antivirus or security software blocking access

    - ConnectionError: Cannot connect to Inkscape or system services
        Recovery options:
        - Verify Inkscape installation (run inkscape --version manually)
        - Check Inkscape executable path in configuration
        - Ensure Inkscape is accessible from command line
        - Run diagnostics operation to identify connection issues
"""

import logging
import time
from pathlib import Path
from typing import Any
from typing import Literal

from pydantic import BaseModel

from .. import __version__
from ..utils import inkscape_gallery
from ..utils.execution_mode import describe_execution_mode
from ..utils.telemetry import set_execution_mode

logger = logging.getLogger(__name__)


class SystemResult(BaseModel):
    """Result model for system operations."""

    success: bool
    operation: str
    message: str
    data: dict[str, Any]
    execution_time_ms: float
    error: str = ""


async def inkscape_system(
    operation: Literal[
        "status",
        "help",
        "diagnostics",
        "version",
        "config",
        "execution_mode",
        "hands_in_command",
        "list_extensions",
        "execute_extension",
        "search_extensions",
        "install_extension",
        "uninstall_extension",
        "list_managed_extensions",
        "self_terminate",
    ],
    extension_id: str | None = None,
    _extension_params: dict[str, Any] | None = None,
    _input_file: str | None = None,
    _output_file: str | None = None,
    action: str = "",
    query: str = "",
    limit: int = 20,
    name: str = "",
    download_url: str = "",
    verified: bool = False,
    targets: list[str] | None = None,
    allow_unverified: bool = False,
    cli_wrapper: Any = None,
    config: Any = None,
) -> dict[str, Any]:
    """Inkscape system operations portmanteau tool."""
    start_time = time.time()

    try:
        if operation == "status":
            # Get server and Inkscape status
            inkscape_available = False
            inkscape_version = "unknown"

            try:
                if config and config.inkscape_executable and cli_wrapper:
                    result = await cli_wrapper._execute_command(
                        [str(config.inkscape_executable), "--version"], config.process_timeout
                    )
                    inkscape_available = True
                    inkscape_version = result.strip().split("\n")[0] if result else "unknown"
            except Exception as exc:
                logger.warning("Inkscape version probe failed: %s", exc)

            return SystemResult(
                success=True,
                operation="status",
                message="Retrieved system status",
                data={
                    "server": {
                        "name": "Inkscape MCP Server",
                        "version": __version__,
                        "status": "running",
                        "agent_lab_phase": 6,
                    },
                    "inkscape": {
                        "available": inkscape_available,
                        "version": inkscape_version,
                        "executable": str(config.inkscape_executable) if config else None,
                    },
                    "tools": {
                        "file": "available",
                        "vector": "available",
                        "analysis": "available",
                        "render": "available",
                        "validation": "available",
                        "fleet": "available",
                        "fab_art": "available",
                        "sim_art": "available",
                        "system": "available",
                    },
                },
                execution_time_ms=(time.time() - start_time) * 1000,
            ).model_dump()

        elif operation == "execution_mode":
            mode_data = await describe_execution_mode(cli_wrapper=cli_wrapper, config=config)
            set_execution_mode(mode_data.get("mode") == "hands_in")
            return SystemResult(
                success=True,
                operation="execution_mode",
                message="Execution mode guidance for agents",
                data=mode_data,
                execution_time_ms=(time.time() - start_time) * 1000,
            ).model_dump()

        elif operation == "hands_in_command":
            if not action:
                return SystemResult(
                    success=False,
                    operation="hands_in_command",
                    message="action parameter is required (e.g. 'select-all;object-flip-horizontal'; list valid names with `inkscape --action-list`)",
                    data={},
                    execution_time_ms=0,
                    error="ValueError",
                ).model_dump()

            try:
                # Attempt --active-window: send actions to a running Inkscape GUI
                result = await cli_wrapper._execute_command(
                    [str(config.inkscape_executable), "--active-window", "--actions", action],
                    config.process_timeout,
                )
                return SystemResult(
                    success=True,
                    operation="hands_in_command",
                    message=f"Sent action to active Inkscape window: {action[:120]}",
                    data={"action": action, "response": result.strip()[:500]},
                    execution_time_ms=(time.time() - start_time) * 1000,
                ).model_dump()
            except Exception as exc:
                return SystemResult(
                    success=False,
                    operation="hands_in_command",
                    message=f"Hands-in command failed: {exc}. Is Inkscape GUI running?",
                    data={
                        "action": action,
                        "hint": "Open Inkscape GUI first, then set INKSCAPE_GUI_WATCH=1",
                    },
                    execution_time_ms=0,
                    error=str(exc),
                ).model_dump()

        elif operation == "version":
            # Get version information
            return SystemResult(
                success=True,
                operation="version",
                message="Retrieved version information",
                data={
                    "server": "Inkscape MCP Server v2.1.0",
                    "protocol": "FastMCP 3.2+",
                    "architecture": "Portmanteau Tools + Agent Lab Phase 1",
                    "inkscape_required": "1.0+ (1.2+ recommended for Actions API)",
                },
                execution_time_ms=(time.time() - start_time) * 1000,
            ).model_dump()

        elif operation == "diagnostics":
            # Run basic diagnostic checks
            checks = {
                "config_loaded": config is not None,
                "cli_wrapper_available": cli_wrapper is not None,
                "inkscape_executable_set": bool(config and config.inkscape_executable)
                if config
                else False,
            }

            return SystemResult(
                success=True,
                operation="diagnostics",
                message="Ran diagnostic checks",
                data={
                    "checks": checks,
                    "all_passed": all(checks.values()),
                    "issues": [k for k, v in checks.items() if not v],
                },
                execution_time_ms=(time.time() - start_time) * 1000,
            ).model_dump()

        elif operation == "list_extensions":
            # Scan Inkscape extensions directories for .inx files
            extensions: list[dict[str, str]] = []
            ext_dirs: list[str] = []
            if config and config.inkscape_executable:
                base = Path(str(config.inkscape_executable)).parent.parent
                ext_dirs.append(str(base / "share" / "inkscape" / "extensions"))
                ext_dirs.append(str(Path.home() / ".config" / "inkscape" / "extensions"))
                ext_dirs.append(
                    str(Path.home() / "AppData" / "Roaming" / "inkscape" / "extensions")
                )
            for d in ext_dirs:
                dp = Path(d)
                if dp.is_dir():
                    for inx in sorted(dp.glob("*.inx")):
                        try:
                            txt = inx.read_text(encoding="utf-8", errors="replace")
                            name = ""
                            ext_id = ""
                            for line in txt.split("\n"):
                                ll = line.strip()
                                if ll.startswith("<_name>"):
                                    name = ll.replace("<_name>", "").replace("</_name>", "").strip()
                                elif ll.startswith("<name>"):
                                    name = ll.replace("<name>", "").replace("</name>", "").strip()
                                elif ll.startswith("<_effect"):
                                    name = inx.stem
                                elif ll.startswith("<id>"):
                                    ext_id = ll.replace("<id>", "").replace("</id>", "").strip()
                            if name:
                                extensions.append(
                                    {"id": ext_id or inx.stem, "name": name, "path": str(inx)}
                                )
                        except Exception:
                            pass
            return SystemResult(
                success=True,
                operation="list_extensions",
                message=f"Found {len(extensions)} extensions in {len(ext_dirs)} directories",
                data={
                    "extensions": extensions,
                    "total_count": len(extensions),
                    "source_dirs": ext_dirs,
                },
                execution_time_ms=(time.time() - start_time) * 1000,
            ).model_dump()

        elif operation == "execute_extension":
            # Extension system disabled - plugins directory removed
            if not extension_id:
                return SystemResult(
                    success=False,
                    operation="execute_extension",
                    message="Extension ID is required",
                    error="Missing extension_id parameter",
                    data={},
                    execution_time_ms=(time.time() - start_time) * 1000,
                ).model_dump()

            return SystemResult(
                success=False,
                operation="execute_extension",
                message=f"Extension system disabled - cannot execute {extension_id}",
                error="Extension system temporarily disabled",
                data={"note": "Extension system temporarily disabled"},
                execution_time_ms=(time.time() - start_time) * 1000,
            ).model_dump()

        elif operation == "search_extensions":
            try:
                result = await inkscape_gallery.search_gallery(query, limit)
                return SystemResult(
                    success=True,
                    operation="search_extensions",
                    message=f"Found {result['count']} extension(s) on inkscape.org"
                    + (f" matching '{query}'" if query else ""),
                    data=result,
                    execution_time_ms=(time.time() - start_time) * 1000,
                ).model_dump()
            except Exception as e:
                return SystemResult(
                    success=False,
                    operation="search_extensions",
                    message=f"Gallery search failed: {e}",
                    error=str(e),
                    data={},
                    execution_time_ms=(time.time() - start_time) * 1000,
                ).model_dump()

        elif operation == "install_extension":
            if not extension_id or not download_url:
                return SystemResult(
                    success=False,
                    operation="install_extension",
                    message="extension_id and download_url are required - use search_extensions first",
                    error="ValueError",
                    data={},
                    execution_time_ms=(time.time() - start_time) * 1000,
                ).model_dump()
            try:
                result = await inkscape_gallery.install_extension(
                    extension_id,
                    name or extension_id,
                    download_url,
                    verified=verified,
                    targets=targets,
                    allow_unverified=allow_unverified,
                )
                return SystemResult(
                    success=True,
                    operation="install_extension",
                    message=f"Installed '{result['name']}' - restart Inkscape to use it",
                    data=result,
                    execution_time_ms=(time.time() - start_time) * 1000,
                ).model_dump()
            except PermissionError as e:
                return SystemResult(
                    success=False,
                    operation="install_extension",
                    message=str(e),
                    error="PermissionError",
                    data={
                        "recovery_options": [
                            "Pass allow_unverified=true if you've reviewed the extension yourself"
                        ]
                    },
                    execution_time_ms=(time.time() - start_time) * 1000,
                ).model_dump()
            except Exception as e:
                return SystemResult(
                    success=False,
                    operation="install_extension",
                    message=f"Install failed: {e}",
                    error=str(e),
                    data={},
                    execution_time_ms=(time.time() - start_time) * 1000,
                ).model_dump()

        elif operation == "uninstall_extension":
            if not extension_id:
                return SystemResult(
                    success=False,
                    operation="uninstall_extension",
                    message="extension_id is required",
                    error="ValueError",
                    data={},
                    execution_time_ms=(time.time() - start_time) * 1000,
                ).model_dump()
            try:
                result = await inkscape_gallery.uninstall_extension(extension_id)
                return SystemResult(
                    success=True,
                    operation="uninstall_extension",
                    message=f"Removed {len(result['removed_files'])} file(s) - restart Inkscape",
                    data=result,
                    execution_time_ms=(time.time() - start_time) * 1000,
                ).model_dump()
            except KeyError as e:
                return SystemResult(
                    success=False,
                    operation="uninstall_extension",
                    message=str(e),
                    error="KeyError",
                    data={},
                    execution_time_ms=(time.time() - start_time) * 1000,
                ).model_dump()

        elif operation == "list_managed_extensions":
            result = inkscape_gallery.list_managed_extensions()
            return SystemResult(
                success=True,
                operation="list_managed_extensions",
                message=f"{len(result['extensions'])} extension(s) installed via this server",
                data=result,
                execution_time_ms=(time.time() - start_time) * 1000,
            ).model_dump()

        elif operation == "help":
            # Provide help information
            help_info = {
                "server": "Inkscape MCP Server",
                "description": "Professional vector graphics and SVG editing through Model Context Protocol",
                "tools": [
                    "generate_svg: AI-powered SVG generation from natural language descriptions",
                    "inkscape_file: Basic file operations (load, save, convert, info, validate, list_formats)",
                    "inkscape_vector: Advanced vector operations (trace, boolean, optimize, render_preview, etc.)",
                    "inkscape_render: Agent vision exports (export_preview, export_multi_dpi, get_document_summary)",
                    "inkscape_analysis: Document analysis (quality, statistics, validate, objects, dimensions, structure)",
                    "inkscape_system: System operations (status, execution_mode, help, diagnostics, version, config, self_terminate)",
                ],
                "getting_started": [
                    "Ensure Inkscape 1.0+ is installed",
                    "inkscape_system operation=execution_mode for Hands-In vs batch guidance",
                    "inkscape_render operation=export_preview for agent vision loops",
                    "Use inkscape_analysis operation=objects before ID-based vector edits",
                ],
            }

            return SystemResult(
                success=True,
                operation="help",
                message="Retrieved help information",
                data=help_info,
                execution_time_ms=(time.time() - start_time) * 1000,
            ).model_dump()

        elif operation == "self_terminate":
            import os

            logger.warning("Self-termination requested by agent")
            os._exit(0)

        elif operation == "config":
            # View configuration
            config_data = {}
            if config:
                config_data = {
                    "inkscape_executable": str(config.inkscape_executable)
                    if config.inkscape_executable
                    else None,
                    "process_timeout": config.process_timeout
                    if hasattr(config, "process_timeout")
                    else None,
                    "max_concurrent_processes": config.max_concurrent_processes
                    if hasattr(config, "max_concurrent_processes")
                    else None,
                }

            return SystemResult(
                success=True,
                operation="config",
                message="Retrieved configuration",
                data=config_data,
                execution_time_ms=(time.time() - start_time) * 1000,
            ).model_dump()

        else:
            return SystemResult(
                success=False,
                operation=operation,
                message=f"Unknown operation: {operation}",
                data={},
                execution_time_ms=(time.time() - start_time) * 1000,
                error="ValueError",
            ).model_dump()

    except Exception as e:
        return SystemResult(
            success=False,
            operation=operation,
            message=f"System operation failed: {e}",
            data={},
            execution_time_ms=(time.time() - start_time) * 1000,
            error=str(e),
        ).model_dump()
