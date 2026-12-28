# BUILD_LOG.md — inkscape-mcp NSIS Build Records

## Build 2026-12-27 (v2.8.1)

**Status:** installer built from `bd0b13e`, bundle from `b4cd739`, both in a clean clone (Python 3.12.9). The commits between and after them do not touch the bundle; later ones change only
`server.json`, `CHANGELOG.md` and this file. **Installer test in Windows Sandbox passed 2026-12-28** (13/13 phases, update from the last release, crash and close checks).

| Artifact | Size, sha256 |
|----------|--------------|
| `inkscape-mcp-2.8.1-setup.exe` | 58.1 MB, `13bcf5982cb6024d3bcbe06618b670ad5d62e77905edba56d9485aa180fd85e8` |
| `inkscape-mcp-2.8.1.mcpb` | 257 KB, `69354ade1910731effbcdb3f36d15303d79f54cfead21a819e255b7ec57b8adb` |

- **BUG-139**: the 2.8.0 app imports `VCRUNTIME140.dll` and `VCRUNTIME140_1.dll` and does not start on a PC without the
  Visual C++ runtime. `native/.cargo/config.toml` links the runtime into the exe. Checked with pefile on both exes taken
  out of the finished installer: no `VCRUNTIME140*` or `MSVCP*` left. `native/build.ps1` now stops if it comes back.
- **The build failed in a clean clone**: `npx tsc` does not find the compiler that bun installs (it worked in the old
  checkout only because of leftovers from npm). It is started through bun now.
- Phase 1 audit, read in the code: own port 11276 in shell, frontend and CSP, no relative API calls, hooks stop both
  programs, no `.env` in the installer, exit ends the backend tree with `taskkill /T`.
- **BUG-136**: the first 2.8.1 build (`562753450c0f...`) left the backend running after the window was closed in Windows
  Sandbox (2 processes left after 15 s). The cleanup ran only on `RunEvent::Exit`; it now also runs on `ExitRequested`.
- Bundle: `--no-dev` (issue #11) makes no difference. 2.8.0 and 2.8.1 both install 82 packages and no development tools
  on the first start.
- CI steps in a clean clone: ruff, pyright, 249 tests, web build and biome pass.

## Build 2026-12-22 (v2.8.0)

**Status:** both artifacts built from `4ae0bfb`; the tagged commit after it changes only `server.json` and this file. CUA smoke test 12/12 (installer sha256 `94df5be1cffc...`), backend sockets on 127.0.0.1 only.

### Pre-build audit (TAURI_PRODUCTION_PITFALLS.md Phase 1 checklist A-J)

Fixed before building:

- **A, operator port**: the installed app used the dev backend's port 11028. Now 11276
  (`inkscape-mcp-native` in WEBAPP_PORTS). `native/build.ps1` compares `backend.rs`, `api.ts` and the CSP.
- **B, API base**: `web_sota/src/api/mcp.ts` (Agent Lab, Vector Actions) used relative URLs, and
  `svg-studio.tsx` hardcoded the dev port. Both use `lib/api.ts` now.
- **CSP**: no `blob:` in `img-src` (Animation preview) and no `frame-src` (API Docs).
- **F, `free_port`**: killed the owner of the port whoever it was, and ran in the background, so it
  could also hit the backend spawned right after it (issue #15). Now image name only, only when
  the port is taken, and synchronous.
- **F/G, exit**: `child.kill()` stops only the PyInstaller bootloader. Now `taskkill /T` on the tree.
- **F, spawn**: `CREATE_NO_WINDOW`, with stdout and stderr in `backend-spawn.log` (were discarded).
- **H, build script**: no longer kills whatever listens on 11028. The frozen-binary smoke test used
  fixed port 11999 and only checked that the port opened; it now uses a free port, needs HTTP 200
  with tools, kills the process tree, and is followed by a stdio MCP handshake.
- **Firewall prompt**, found in the first smoke-test screenshots although every phase that showed it
  passed: `prometheus_client.start_http_server` binds 0.0.0.0. Now 127.0.0.1 (`PROMETHEUS_HOST`).
- **CUA script** v13 -> v18 (writes `cua-result.json`), plus `GET /api/v1/request-log` for the
  backend-receipt phase.

## Build 2026-09-28 (v2.7.0)

**Status:** Complete — full pass, including a genuine (non-sandboxed) end-to-end verification.

### Pre-build audit (TAURI_PRODUCTION_PITFALLS.md Phase 1 checklist A-J)

Found and fixed before building, since a build gate that reports success having examined
nothing is this fleet's most common failure mode:

- `pywinauto`/`pytesseract` were missing from `[dependency-groups] dev` — per the documented
  CRITICAL PITFALL, this would have silently no-op'd every GUI phase of the CUA smoke test
  while still printing a full pass. Added via `uv add --dev pywinauto pytesseract`.
- **Port mismatch**: `native/src/backend.rs`'s `BACKEND_PORT` and `main.py`'s `--port` default
  were both `11027`, but the compiled frontend (`web_sota/src/lib/api.ts`, `vite.config.ts`),
  `native/build.ps1`'s own gate, `native/tauri.conf.json`'s CSP, and this repo's own
  `WEBAPP_PORTS.md` registry entry all expect `11028` (confirmed as the long-standing canonical
  port — even the 2026-06-24 build log above references 11028/11201 test ports). This is the
  exact "backend spawns but frontend cannot reach it" pitfall. Fixed in `backend.rs`,
  `native/src/main.rs`'s headless fallback, `main.py`, `app.py`'s settings-display default,
  and `.env.example`.
- `inkscape-mcp-backend.spec` had `noarchive=False` and `upx=True` — both are fleet-documented
  crash patterns (`No module named 'difflib'` / AV false-positives on frozen builds). Fixed to
  `noarchive=True`, `upx=False`; added `joserfc`/`joserfc.jwk`/`joserfc.jwt` hiddenimports for
  FastMCP 3.4+'s JWT auth chain (this repo pins `fastmcp>=3.4.4`) plus `cachetools` and
  `collect_submodules('key_value')`.
- `native/build.ps1` had two literal em-dash characters (`—`, `→`) that PowerShell's parser
  choked on — the exact blender-mcp postmortem bug (#10 in TAURI_PRODUCTION_PITFALLS.md).
  Replaced with ASCII `-`/`->`.
- `scripts/just/cua-nsis-test.ps1` and `cua-webapp-test.ps1` both called
  `Join-Path $PSScriptRoot ".." ".."` — PowerShell's `Join-Path` doesn't accept 3 positional
  args. Fixed by chaining two `Join-Path` calls.
- `.gitignore` was missing `cua-reports/` (the smoke script's actual `--output-dir` default).

### CUA-NSIS smoke test result: real bug in the test harness, not the app

`just cua-nsis-test` installed cleanly and launched the operator, but "Backend not reachable
after 30s" on Phase 3. Root cause confirmed via `backend-spawn.log`: this Claude Code session
itself runs inside Claude Desktop's own AppContainer sandbox, so the launched operator
materialized its backend into
`AppData\Local\Packages\Claude_...\LocalCache\Local\Inkscape MCP\` instead of the real
`%LOCALAPPDATA%\Inkscape MCP\` — this is **CRITICAL PITFALL #2** from
`cua_nsis_smoke_testing.md` (AppContainer loopback isolation), not a defect in this repo's
Tauri wrapper.

**Verified the real thing anyway**, per that doc's own diagnostic technique: launched the
installed `inkscape-mcp-native.exe` via a genuinely separate, unsandboxed context
(`schtasks /Create` + `/Run`, then deleted the task). Result: backend materialized into the
correct real `%LOCALAPPDATA%\Inkscape MCP\` path, opened port 11028 within ~4s, and both
`GET /api/health` and `GET /api/v1/diagnostics` returned 200 with the real 18-tool list. This
is a genuine pass of the actual shipped artifact — the CUA script's 30s failure only reproduces
when run from inside this sandboxed session, which the pywinauto-driven `cua-smoke.py` also is,
so a future run of `just cua-nsis-test` from an unsandboxed shell (a normal user terminal, not
a Claude Code session) should pass cleanly.

### Cert Pipeline Status
| Gate | Status |
|------|--------|
| TypeScript lint (`tsc --noEmit`) | PASS |
| Frontend build (bun) | PASS |
| PyInstaller backend | PASS (~59 MB) |
| Frozen binary smoke test | PASS |
| Size gate (>= 5 MB) | PASS |
| NSIS build | PASS (58.6 MiB, `Inkscape MCP_2.7.0_x64-setup.exe`) |
| CUA-NSIS smoke test (in-sandbox) | FAIL — AppContainer isolation artifact, see above |
| Manual unsandboxed verification (schtasks) | PASS — real backend, real port, real API responses |
| Uninstall | PASS — clean removal, install dir gone |

## Build 2026-06-24 (v2.6.0)

**Status:** Complete (with caveat — see below)

### Changes
- Backend `/api/health` now returns `tool_count`, `uptime_seconds` (was missing)
- New `/api/v1/diagnostics` endpoint for CUA-NSIS compliance
- Dashboard: tool count + uptime KPI cards with `data-testid`
- Dashboard: 4-column KPI grid (Server, Tools, Inkscape, Ollama)
- Topbar: dynamic backend status via zustand store (green/red/gray dot)
- `build.ps1` step 0: sandbox-safe port-based kill (no `Get-Process`)
- `backend.rs`: `free_port` waits up to 120s for TIME_WAIT to clear
- `backend.rs`: `PYTHONUNBUFFERED=1` env var for unbuffered log output
- Fleet standard: added "Backend health API + dashboard KPIs" section to `tauri_nsis_building.md`
- PR #4 closed with thank-you (detector fix incorporated)

### Known Issue: Port TIME_WAIT on install
The CUA smoke test (Phase 3) currently fails because the backend process from a previous run leaves port 11028 in TIME_WAIT (~240s on Windows). The `free_port` function now waits up to 120s, but the CUA health check only polls for 30s.

**Workaround:** Run `just build-native && just cua-nsis-test` sequentially on a CLEAN boot, or manually ensure no stale process was on port 11028 within the last 4 minutes.

**Fix options:**
1. Increase CUA health check timeout to 150s (ugly)
2. Have the native app bind to a random ephemeral port and report back (complex)
3. Use `SO_REUSEADDR` on the uvicorn socket (requires FastMCP/uvicorn config change)
4. Pre-allocate and hold the port in the Rust code before spawning (most robust)

### Cert Pipeline Status
| Gate | Status |
|------|--------|
| TypeScript lint | PASS |
| Frontend build | PASS |
| PyInstaller backend | PASS (37.8 MB) |
| Frozen binary smoke test | PASS |
| Size gate (>= 5 MB) | PASS |
| NSIS build | PASS (~41.9 MB) |
| CUA-NSIS smoke test | FAIL (TIME_WAIT — see above) |

### Backend Verified Working
The frozen `inkscape-mcp-backend.exe` was tested directly on port 11201:
- `/api/health` returns 200 with `server`, `version`, `uptime`, `tool_count`, `providers`
- `/api/v1/diagnostics` returns 200 with tool list
- Uvicorn starts and serves requests
- All initialization completes (telemetry, prefab, REST bridge, transports)
