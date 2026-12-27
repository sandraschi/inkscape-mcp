#!/usr/bin/env python3
# ruff: noqa: S310  (urlopen is only used for loopback health/diagnostics URLs built from config)
"""CUA smoke test for NSIS-installed fleet apps (pywinauto-mcp canary).

CUA_SMOKE_VERSION = 28  (v28: a sidebar that cannot be scrolled fails the nav
walk) (v27: the app's own WebView windows do not count as
covering it) (v26: a first-run dialog is closed (config
`first_run_close`), and the nav walk fails when something covers every page;
only the sidebar's own column is scanned) (v25: a minimized window is restored before it is
measured; page names are compared without their icon) (v24: one run at a time uses the screen; the app stays on top, so
stray terminals cannot cover it; the app's own terminals fail the run) (v23: uninstall and log checks look at this
app, and fail when it stays registered) (v22: window lookup no longer waits for
hung programs) (v21: a missing window or unread bridge
fails its phase, with the reason) (v20: OCR reads greyscale) (v19: a page covered by another
window fails the nav walk) (v18: nav actuation is UIA Invoke ONLY - coordinate
clicking removed entirely after fleet evidence (2026-11-07) proved pixel
clicks on WebView2 links intermittently open link context menus instead of
navigating, while OCR-against-sidebar-text cannot tell a menu from a
navigation; label verification reads the main panel only; context menus fail
the round loudly; v17: scroll-into-view walk, guarded input, port/freshness
checks; v16: nav discovery retries; v15: cua-result.json; v14: discovered
nav, phase can fail)
If this file differs from templates/tauri-native/scripts/cua-smoke.py in
mcp-central-docs, copy the template over - version number will have changed.

Usage:
    python scripts/cua-smoke.py
    python scripts/cua-smoke.py --installer path/to/setup.exe
    python scripts/cua-smoke.py --config scripts/cua-nsis-config.json

Phases (implemented):
    1. Kill stale processes
    2. Silent install NSIS
    3. Launch app, wait for backend health
    4. Verify window (pywinauto)
    5. Screenshot evidence
    6. Feature-route smoke (health + data endpoint)
    7. Check diagnostics
    8. WebView bridge proof (OCR)
    9. Uninstall
    10. Report pass/fail

Phases (planned Phase 3): nav sidebar click-through, floating chat visibility.
"""

import argparse
import hashlib
import itertools
import json
import os
import subprocess
import sys
import time
import urllib.error
import urllib.request

# ── Config ────────────────────────────────────────────────────────────

DEFAULT_CONFIG_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "cua-nsis-config.json")


def load_config(path: str | None = None) -> dict:
    p = path or DEFAULT_CONFIG_PATH
    if not os.path.exists(p):
        print(f"  [cua] WARNING: config not found at {p}, using built-in defaults", flush=True)
        return {}
    with open(p) as f:
        cfg = json.load(f)

    # Expand env vars in string values
    def _expand(v):
        if isinstance(v, str):
            return os.path.expandvars(v)
        if isinstance(v, list):
            return [_expand(x) for x in v]
        return v

    return {k: _expand(v) for k, v in cfg.items()}


CUA_SMOKE_VERSION = 28  # bump when template changes; see docstring


def _check_version():
    """Warn if this file doesn't match the template version."""
    from pathlib import Path

    # If the template path exists, compare versions
    tpl = Path(os.getenv("MCP_CENTRAL_DOCS", "")) / "templates/tauri-native/scripts/cua-smoke.py"
    if tpl.exists():
        tpl_text = tpl.read_text(encoding="utf-8")
        import re

        m = re.search(r"CUA_SMOKE_VERSION\s*=\s*(\d+)", tpl_text)
        if m and int(m.group(1)) > CUA_SMOKE_VERSION:
            print(
                f"  [cua] WARNING: cua-smoke.py v{CUA_SMOKE_VERSION} is outdated "
                f"(template v{m.group(1)}). Copy template over.",
                flush=True,
            )


def cfg(key: str, default=""):
    return _CONFIG.get(key, default)


_CONFIG = load_config()

# ── Derived constants ─────────────────────────────────────────────────

BACKEND_PORT = int(cfg("backend_port", 10789))
BACKEND_URL = f"http://127.0.0.1:{BACKEND_PORT}"
PRODUCT_NAME = cfg("product_name", "Pywinauto MCP Operator")
HEALTH_PATH = cfg("health_path", "/api/v1/health")
DIAGNOSTICS_PATH = cfg("diagnostics_path", "/api/v1/diagnostics")
FEATURE_PATH = cfg("feature_smoke_path", "/api/v1/system/info")
REQUEST_LOG_PATH = cfg("request_log_path", "/api/v1/request-log")
WINDOW_TITLE_RE = cfg("window_title_re", "Pywinauto MCP")
BRIDGE_OK_TEXT = cfg("bridge_ok_text", "REST bridge reachable")
INSTALL_DIR = cfg("install_dir", "%LOCALAPPDATA%\\Pywinauto MCP Operator")
OPERATOR_EXE = cfg("operator_exe", "pywinauto-mcp-operator.exe")
PROCESS_NAMES = cfg("backend_process_names", ["pywinauto-mcp-operator", "pywinauto-mcp-backend"])
NSIS_GLOB = cfg("nsis_glob", "web_sota/src-tauri/target/release/bundle/nsis/Pywinauto MCP Operator_*_x64-setup.exe")
REGISTRY_FILTER = cfg("uninstall_registry_filter", "*Pywinauto*")
# 60s budget: a freshly-installed PyInstaller onefile backend exe triggers a
# fresh Windows Defender real-time scan on top of onefile self-extraction to
# %TEMP%\_MEI*, measured ~35-40s cold; the old 30s budget declared FATAL
# while the backend was still healthy (see TRAPS_AND_PITFALLS.md).
MAX_RETRY = 20
RETRY_DELAY = 3

_INSTALLED = False
_STARTED = time.time()


# ── Helpers (must be before CUA client) ────────────────────────────


def log(msg: str):
    print(f"  [cua] {msg}", flush=True)


def log_warn(msg: str):
    print(f"  [WARN] {msg}", flush=True)


# ── One run at a time ───────────────────────────────────────────────

_SCREEN_LOCK = None  # keeps the mutex handle; Windows frees the mutex when this process ends
_LOCK_NAME = "Local\\fleet-cua-smoke"
# Not in AppData: programs started by a packaged app get their own private copy of that.
_HOLDER_FILE = os.path.join(os.environ.get("PUBLIC", r"C:\Users\Public"), "fleet-cua-smoke-holder.txt")


def take_screen(wait_seconds: int):
    """Wait until no other smoke run uses the desktop, then keep it until this process ends.

    Two runs at once cover each other's app and both fail (2026-12-24: gazebo-mcp and
    comfyops-mcp each spoiled a mujoco-mcp run). A named mutex needs no cleanup: Windows
    releases it when its holder ends, also when it crashes or is killed."""
    import ctypes
    from ctypes import wintypes

    global _SCREEN_LOCK, _STARTED
    k = ctypes.WinDLL("kernel32", use_last_error=True)
    k.CreateMutexW.restype = wintypes.HANDLE
    k.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
    _SCREEN_LOCK = k.CreateMutexW(None, False, _LOCK_NAME)
    if not _SCREEN_LOCK:
        fatal(f"cannot open the screen lock (Windows error {ctypes.get_last_error()})")
    started = time.monotonic()
    next_note = 0.0
    while True:
        result = k.WaitForSingleObject(_SCREEN_LOCK, 1000)
        if result in (0, 0x80):  # free, or left by a run that died
            break
        if result != 0x102:
            fatal(f"waiting for the screen lock failed (Windows error {ctypes.get_last_error()})")
        waited = time.monotonic() - started
        if waited >= wait_seconds:
            log(f"SCREEN BUSY: {_screen_holder()} still uses the screen after {int(waited)} s.")
            log("Nothing was tested and no result was written. Run again later.")
            sys.exit(3)
        if waited >= next_note:
            log(f"Waiting for the screen: {_screen_holder()} is using it ({int(waited)} of {wait_seconds} s)")
            next_note = waited + 60
    _STARTED = time.time()  # the wait does not belong to this run
    try:
        with open(_HOLDER_FILE, "w", encoding="utf-8") as f:
            f.write(f"{PRODUCT_NAME} (process {os.getpid()}, since {time.strftime('%H:%M')})")
    except OSError as e:
        log(f"cannot note who holds the screen (the lock itself works): {e}")
    log("Screen lock taken")


def _screen_holder() -> str:
    try:
        with open(_HOLDER_FILE, encoding="utf-8") as f:
            return f.read().strip() or "another smoke test"
    except OSError:
        return "another smoke test"


# ── Other windows ───────────────────────────────────────────────────

_TERMINAL_CLASSES = ("CASCADIA_HOSTING_WINDOW_CLASS", "ConsoleWindowClass")


def _windows() -> list[dict]:
    """Visible top-level windows, front to back."""
    import ctypes
    from ctypes import wintypes

    u, dwm = ctypes.windll.user32, ctypes.windll.dwmapi
    found: list[dict] = []

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def visit(hwnd, _):
        h, cloaked = wintypes.HWND(hwnd), wintypes.DWORD()
        dwm.DwmGetWindowAttribute(h, 14, ctypes.byref(cloaked), 4)  # 14: on another desktop, or suspended
        if u.IsWindowVisible(h) and not u.IsIconic(h) and not cloaked.value:
            title, cls = ctypes.create_unicode_buffer(300), ctypes.create_unicode_buffer(256)
            r, pid = wintypes.RECT(), wintypes.DWORD()
            u.GetWindowTextW(h, title, 300)
            u.GetClassNameW(h, cls, 256)
            u.GetWindowRect(h, ctypes.byref(r))
            u.GetWindowThreadProcessId(h, ctypes.byref(pid))
            found.append(
                {
                    "handle": hwnd,
                    "title": title.value,
                    "class": cls.value,
                    "pid": pid.value,
                    "rect": (r.left, r.top, r.right, r.bottom),
                    "click_through": bool(u.GetWindowLongW(h, -20) & 0x20),  # overlays such as dictation bars
                }
            )
        return True

    u.EnumWindows(visit, 0)
    return found


def _processes() -> dict[int, tuple[int, str]]:
    """Every running process: id -> (parent id, program name)."""
    import ctypes
    from ctypes import wintypes

    class Entry(ctypes.Structure):
        _fields_ = [
            ("size", wintypes.DWORD),
            ("usage", wintypes.DWORD),
            ("pid", wintypes.DWORD),
            ("heap", ctypes.c_size_t),
            ("module", wintypes.DWORD),
            ("threads", wintypes.DWORD),
            ("parent", wintypes.DWORD),
            ("priority", wintypes.LONG),
            ("flags", wintypes.DWORD),
            ("exe", ctypes.c_wchar * 260),
        ]

    k = ctypes.windll.kernel32
    k.CreateToolhelp32Snapshot.restype = wintypes.HANDLE
    snap = wintypes.HANDLE(k.CreateToolhelp32Snapshot(2, 0))
    entry, out = Entry(), {}
    entry.size = ctypes.sizeof(Entry)
    more = k.Process32FirstW(snap, ctypes.byref(entry))
    while more:
        out[entry.pid] = (entry.parent, entry.exe)
        more = k.Process32NextW(snap, ctypes.byref(entry))
    k.CloseHandle(snap)
    return out


def _covered_by(handle: int) -> str:
    """Name the window that hides at least a tenth of the app; empty if the app can be seen.

    The limit lets a notification in the corner pass, but not a terminal or a prompt."""
    windows = _windows()
    app = next((w for w in windows if w["handle"] == handle), None)
    if app is None:
        return "nothing: the app's window is closed or minimized"
    left, top, right, bottom = app["rect"]
    area = max(1, (right - left) * (bottom - top))
    for w in windows[: windows.index(app)]:
        if w["pid"] == app["pid"] or w["click_through"]:
            continue
        x0, y0, x1, y1 = w["rect"]
        if max(0, min(right, x1) - max(left, x0)) * max(0, min(bottom, y1) - max(top, y0)) * 10 >= area:
            parent, exe = _processes().get(w["pid"], (0, "unknown program"))
            if parent == app["pid"] and exe.lower() == "msedgewebview2.exe":
                continue  # the app's own WebView: part of the app, and often not even visible
            return f"'{w['title'] or w['class']}' ({exe})"
    return ""


def _keep_on_top(handle: int):
    """Keep the app above normal windows. A terminal that opens still takes the focus, but
    can no longer hide the page."""
    import ctypes
    from ctypes import wintypes

    topmost, nosize_nomove_noactivate = wintypes.HWND(-1), 0x1 | 0x2 | 0x10
    ctypes.windll.user32.SetWindowPos(wintypes.HWND(handle), topmost, 0, 0, 0, 0, nosize_nomove_noactivate)


class _TerminalWatch:
    """Notes every terminal window that opens during the run, and which ones the app opened.

    Windows Terminal owns the window, so its process says nothing about who caused it. Its
    first title does: the path of the program inside. If the app started that very program
    at the same time, the terminal is the app's."""

    def __init__(self):
        self.app_pid = 0
        self.known: set[int] = set()
        self.opened: dict[int, tuple[float, set[str]]] = {}  # window -> first seen, its titles
        self.helpers: dict[int, tuple[float, str]] = {}  # process the app started -> first seen, name

    def start(self, app_pid: int):
        import threading

        self.app_pid = app_pid
        self.known = {w["handle"] for w in _windows() if w["class"] in _TERMINAL_CLASSES}
        threading.Thread(target=self._run, daemon=True).start()

    def _run(self):
        family = {self.app_pid}
        while True:
            now = time.monotonic()
            processes = _processes()
            while new := [p for p, (parent, _) in processes.items() if parent in family and p not in family]:
                family.update(new)
                self.helpers.update({p: (now, processes[p][1].lower()) for p in new})
            for w in _windows():
                if w["class"] in _TERMINAL_CLASSES and w["handle"] not in self.known:
                    self.opened.setdefault(w["handle"], (now, set()))[1].add(w["title"])
            time.sleep(0.2)

    def split(self) -> tuple[list[str], list[str]]:
        """Titles of the terminals the app opened, and of all others."""
        ours, others = [], []
        for seen, titles in list(self.opened.values()):
            programs = {os.path.basename(t).lower() for t in list(titles)}
            helper = any(exe in programs and abs(seen - at) <= 3 for at, exe in list(self.helpers.values()))
            (ours if helper else others).append(max(titles, key=len) or "untitled")
        return ours, others

    def check(self):
        ours, others = self.split()
        if others:
            log(f"{len(others)} terminals opened during the run, not traced to the app: {sorted(set(others))[:5]}")
        if ours:
            phase_fail(
                f"the app opened {len(ours)} terminal windows: {sorted(set(ours))[:5]}. "
                f"Start helper programs with CREATE_NO_WINDOW (BUG-127)"
            )
        if not others:
            log("No terminal opened during the run")


_TERMINALS = _TerminalWatch()


# ── Direct pywinauto (no pywinauto-mcp dependency) ─────────────────

try:
    import pywinauto
    import pywinauto.findwindows

    _HAS_PYWAUTO = True
except ImportError:
    _HAS_PYWAUTO = False


def cua_available() -> bool:
    return _HAS_PYWAUTO


def _tauri_windows(title_re: str) -> list[int]:
    """Handles of visible windows with that title, classic Qt apps excluded.

    Straight from Windows: pywinauto's find_elements asks every window on the desktop for
    its title and waits for the hung ones, 15 s per call with two hung apps open."""
    import ctypes
    import re
    from ctypes import wintypes

    u = ctypes.windll.user32
    found: list[int] = []

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def visit(hwnd, _):
        if u.IsWindowVisible(hwnd):
            title, cls = ctypes.create_unicode_buffer(512), ctypes.create_unicode_buffer(256)
            u.GetWindowTextW(hwnd, title, 512)
            u.GetClassNameW(hwnd, cls, 256)
            if re.match(title_re, title.value) and cls.value not in ("QMainWindow", "Ghost"):
                found.append(hwnd)
        return True

    u.EnumWindows(visit, 0)
    return found


def _get_window(handle: int):
    app = pywinauto.Application(backend="uia").connect(handle=handle)
    return app.window(handle=handle)


def cua_find_window(title_re: str = "", retry_seconds: int = 10) -> dict | None:
    """Find a window by title regex. Returns {handle, title, rect} or None.

    Retries for up to `retry_seconds` (1s poll) - the backend can report
    healthy before the WebView2 window has finished initializing and
    rendering, so a single immediate lookup right after the health check
    is a common false-negative source (window genuinely appears a couple
    seconds later).
    """
    import ctypes
    from ctypes import wintypes

    deadline = time.monotonic() + retry_seconds
    why = "no visible window has that title"
    while True:
        handles = _tauri_windows(title_re)
        if handles:
            u, r, title = ctypes.windll.user32, wintypes.RECT(), ctypes.create_unicode_buffer(512)
            if u.GetWindowRect(wintypes.HWND(handles[0]), ctypes.byref(r)):
                u.GetWindowTextW(wintypes.HWND(handles[0]), title, 512)
                return {
                    "handle": handles[0],
                    "title": title.value,
                    "rect": {"left": r.left, "top": r.top, "width": r.right - r.left, "height": r.bottom - r.top},
                }
            why = "the window closed while it was measured"
        if time.monotonic() >= deadline:
            log(f"no usable window for '{title_re}': {why}")
            return None
        time.sleep(1)


def cua_screenshot(window_handle: int = 0, output_path: str = "") -> str | None:
    """Take a screenshot. Returns path or None."""
    try:
        import pywinauto

        handles = _tauri_windows(WINDOW_TITLE_RE)
        if handles:
            app = pywinauto.Application(backend="uia").connect(handle=handles[0])
            win = app.window(handle=handles[0])
            capture = win.capture_as_image()
            capture.save(output_path)
            return output_path
    except Exception as e:
        log(f"screenshot failed: {type(e).__name__}: {e}")
        return None


def _show_automation_warning():
    """Warn user that automation is about to click around. Flashes a red HUD overlay."""
    print("\n  " + "!" * 60, flush=True)
    print("  !!! CUA AUTOMATION WARNING !!!", flush=True)
    print("  !!! The script will now take control of the mouse and keyboard.", flush=True)
    print("  !!! Please do not touch the mouse or keyboard until the test completes.", flush=True)
    print("  !!! This will take approximately 3 seconds per page.", flush=True)
    print("  " + "!" * 60 + "\n", flush=True)
    time.sleep(3)


def cua_ocr_text(window_handle: int = 0, image_path: str = "") -> str:
    """Run OCR on a window screenshot. Returns text."""
    try:
        import pytesseract

        pytesseract.pytesseract.tesseract_cmd = r"C:\Program Files\Tesseract-OCR\tesseract.exe"
        if image_path and os.path.exists(image_path):
            from PIL import Image

            # greyscale: Tesseract missed most of a dark page in colour (arxiv-mcp 0.7.1)
            return pytesseract.image_to_string(Image.open(image_path).convert("L"))
        if window_handle:
            from PIL import Image

            capture = cua_screenshot(window_handle, f"{image_path or 'capture'}.png")
            if capture and os.path.exists(capture):
                return pytesseract.image_to_string(Image.open(capture).convert("L"))
    except Exception:
        pass
    return ""


def cua_click(window_handle: int, x: int, y: int):
    """Click at (x,y) relative to window."""
    try:
        import pywinauto.mouse

        pywinauto.mouse.click(button="left", coords=(x, y))
    except Exception:
        pass


def _release_mouse(handle: int = 0):
    """Release all mouse buttons and dismiss any stray context menu - call after
    any clicking to prevent stuck input. UIA click_input() on some WebView2/Chromium
    elements fires through the accessibility Invoke pattern rather than a true
    synthetic click, which Chromium can map to a contextmenu event when no direct
    click handler is bound - Escape clears that before the next step.

    The Escape keystroke is GLOBAL (keybd_event), so it is only sent when the
    target window actually holds the foreground - otherwise it lands in whatever
    the user (or a notification toast) just activated. Observed 2026-11-07: stray
    Escape interrupted a chat compose while a toast held focus."""
    try:
        import ctypes

        MOUSEEVENTF_LEFTUP = 0x0004
        MOUSEEVENTF_RIGHTUP = 0x0010
        MOUSEEVENTF_MIDDLEUP = 0x0040
        for flag in (MOUSEEVENTF_LEFTUP, MOUSEEVENTF_RIGHTUP, MOUSEEVENTF_MIDDLEUP):
            ctypes.windll.user32.mouse_event(flag, 0, 0, 0, 0)
    except Exception:
        pass
    if handle and not _our_window_foreground(handle):
        log("Skipping Escape - target window does not hold foreground")
        return
    if not handle:
        return
    try:
        import ctypes

        VK_ESCAPE = 0x1B
        KEYEVENTF_KEYUP = 0x0002
        ctypes.windll.user32.keybd_event(VK_ESCAPE, 0, 0, 0)
        ctypes.windll.user32.keybd_event(VK_ESCAPE, 0, KEYEVENTF_KEYUP, 0)
    except Exception:
        pass


# ── Helpers ───────────────────────────────────────────────────────────


class PhaseFailed(Exception):
    """Non-fatal phase failure - script continues to uninstall."""


def fatal(msg: str):
    print(f"  [cua] FATAL: {msg}", flush=True)
    sys.exit(1)


def phase_fail(msg: str):
    print(f"  [cua] PHASE FAIL: {msg}", flush=True)
    raise PhaseFailed(msg)


# ── Phase 1: Kill stale ───────────────────────────────────────────────


def kill_stale():
    for name in PROCESS_NAMES:
        subprocess.run(["taskkill", "/F", "/IM", f"{name}.exe", "/T"], capture_output=True, timeout=10)
    time.sleep(1)
    log("Stale processes killed")
    _assert_backend_port_free()


def _assert_backend_port_free():
    """Fail LOUD if something still listens on the backend port after the kill.

    A squatter here (vite dev server, a previous install's backend that
    survived uninstall) makes every later phase lie: health checks pass
    against the WRONG backend and the nav walk verifies the wrong app.
    Observed 2026-11-07: a stale backend served the whole run while the fresh
    install sat behind it, and Phase 10 404'd on a missing endpoint.
    """
    import socket

    for _ in range(3):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            s.settimeout(1)
            if s.connect_ex(("127.0.0.1", BACKEND_PORT)) != 0:
                log(f"Backend port {BACKEND_PORT} is free")
                return
        for name in PROCESS_NAMES:
            subprocess.run(["taskkill", "/F", "/IM", f"{name}.exe", "/T"], capture_output=True, timeout=10)
        time.sleep(2)
    fatal(
        f"Port {BACKEND_PORT} still occupied after kill_stale - a squatter "
        f"(vite dev server? old backend?) would invalidate the whole run. "
        f"Free it (netstat -ano | findstr {BACKEND_PORT}) and re-run."
    )


# ── Phase 2: Install ──────────────────────────────────────────────────


def find_installer() -> str:
    import glob

    repo_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    pattern = os.path.join(repo_root, *NSIS_GLOB.replace("/", "\\").split("\\"))
    matches = sorted(glob.glob(pattern), key=os.path.getmtime, reverse=True)
    if matches:
        return matches[0]
    fatal("No NSIS installer found. Run 'just build-native' first.")


def silent_install(installer: str):
    log(f"Installing: {installer}")
    r = subprocess.run([installer, "/S"], capture_output=True, timeout=120)
    if r.returncode != 0:
        fatal(f"NSIS install exited with code {r.returncode}")
    global _INSTALLED
    _INSTALLED = True
    time.sleep(2)
    log("Install complete")


# ── Phase 3: Launch ──────────────────────────────────────────────────


def launch_app():
    exe = os.path.join(INSTALL_DIR, OPERATOR_EXE)
    if not os.path.exists(exe):
        fatal(f"Operator not found at {exe}")
    env = os.environ.copy()
    env_vars = cfg("env_vars", {})
    if isinstance(env_vars, dict):
        for k, v in env_vars.items():
            env[k] = str(v)
            log(f"  Set env {k}={v}")
    app = subprocess.Popen([exe], cwd=INSTALL_DIR, env=env)
    log(f"Launched {exe}")
    _TERMINALS.start(app.pid)
    for attempt in range(MAX_RETRY):
        try:
            resp = urllib.request.urlopen(f"{BACKEND_URL}{HEALTH_PATH}", timeout=5)
            if resp.status == 200:
                log(f"Backend healthy (attempt {attempt + 1})")
                _assert_backend_fresh()
                return
        except (urllib.error.URLError, urllib.error.HTTPError, OSError):
            pass
        time.sleep(RETRY_DELAY)
    fatal(f"Backend not reachable after {MAX_RETRY * RETRY_DELAY}s")


def _assert_backend_fresh():
    """Fail LOUD if the backend on BACKEND_PORT predates the request-log pattern.

    A stale backend (previous install that survived uninstall, dev server on
    the same port) answers health/status fine but 404s the receipt endpoint,
    turning Phase 10 into a misleading skip. The release gate needs proof, not
    a skip, so a stale backend is fatal here, not later.
    """
    try:
        req = urllib.request.Request(f"{BACKEND_URL}{REQUEST_LOG_PATH}")
        with urllib.request.urlopen(req, timeout=5) as resp:
            if resp.status == 200:
                log("Backend freshness OK (request-log answers - this is the current build)")
                return
    except urllib.error.HTTPError as e:
        if e.code == 404:
            fatal(
                f"Stale backend on port {BACKEND_PORT}: answers health but 404s "
                f"{REQUEST_LOG_PATH} - an old install survived uninstall (or a dev "
                f"server squats the port). Kill it and re-run; shipping against a "
                f"stale backend would invalidate the CUA evidence."
            )
    except Exception as e:
        fatal(f"Backend freshness probe failed: {e} (backend on {BACKEND_PORT} is not usable)")
    fatal(f"Backend freshness probe got unexpected response on {BACKEND_PORT}")


# ── Phase 4: Verify window ───────────────────────────────────────────


def _foreground_and_maximize(handle: int):
    """Bring the app window to front and maximize it. MUST be called before every
    screenshot-based check (not just the nav walk) - capture_as_image()/PrintWindow
    on an unfocused/occluded WebView2 window can silently return whatever window
    IS on top instead of the target, since Chromium's compositor surface doesn't
    always reflect through PrintWindow the way a plain native window does when not
    foregrounded. Confirmed on kicad-mcp 2026-09-22: an OCR check without this
    captured unrelated desktop content (a notes window) instead of the app."""
    try:
        import pywinauto

        app = pywinauto.Application(backend="uia").connect(handle=handle)
        w = app.window(handle=handle)
        w.set_focus()
        w.maximize()
        _keep_on_top(handle)
        time.sleep(1)
    except Exception:
        pass


def _our_window_foreground(handle: int) -> bool:
    """True if the target window currently owns the foreground.

    Notification toasts (Outlook et al.) steal focus mid-run; every synthetic
    click and every global keystroke MUST be gated on this, otherwise input
    lands in whatever app the user (or a toast) just activated."""
    try:
        import ctypes

        return ctypes.windll.user32.GetForegroundWindow() == handle
    except Exception:
        return False


def _ensure_uncovered(handle: int, tries: int = 3) -> bool:
    """Bring the target window back if another one covers it; True if it can be seen.

    Focus is not needed: pages are opened through UIA and the wheel goes to the window
    under the cursor. A terminal behind the app may hold the focus."""
    for _ in range(tries):
        if not _covered_by(handle):
            return True
        _foreground_and_maximize(handle)
        time.sleep(1)
    what = _covered_by(handle)
    if what:
        log(f"WARNING: the app is covered by {what} - skipping input this round")
    return not what


def _capture_visible(handle: int, path: str) -> bool:
    """Screenshot the window; False if another window covered it both times.

    A page nobody could see must not pass (kicad-mcp 0.3.1: a firewall prompt
    of another program covered four pages and the walk still said ok)."""
    for _ in range(2):
        _ensure_uncovered(handle)
        cua_screenshot(handle, path)
        if not _covered_by(handle):
            return True
    return False


def _wheel(handle: int, x: int, y: int, notches_down: int) -> bool:
    """Roll the mouse wheel over (x, y). Positive notches_down scrolls down."""
    if not _ensure_uncovered(handle):
        return False
    try:
        import ctypes

        u = ctypes.windll.user32
        u.SetCursorPos(int(x), int(y))
        time.sleep(0.15)
        WHEEL_DELTA = 120
        for _ in range(abs(int(notches_down))):
            direction = -WHEEL_DELTA if notches_down > 0 else WHEEL_DELTA
            u.mouse_event(0x0800, 0, 0, direction, 0)
            time.sleep(0.05)
    except Exception:
        return False
    return True


def _restore_if_minimized(handle: int) -> bool:
    """Windows reports a minimized window as its small title bar (237x39 at 150%)."""
    import ctypes

    u = ctypes.windll.user32
    if not handle or not u.IsIconic(handle):
        return False
    log_warn("The app's window was minimized: by someone at the screen, another program or the app. Restoring it")
    u.ShowWindow(handle, 9)  # SW_RESTORE
    time.sleep(1)
    return True


def verify_window():
    if not cua_available():
        log("CUA client unavailable -- window check skipped")
        return
    win = cua_find_window(WINDOW_TITLE_RE)
    if win and _restore_if_minimized(win.get("handle", 0)):
        win = cua_find_window(WINDOW_TITLE_RE)
    if win:
        r = win.get("rect", {}) or {}
        w = r.get("width", 0) or 0
        h = r.get("height", 0) or 0
        log(f"Window '{win.get('title', '?')}' found: {w}x{h}")
        if isinstance(w, int) and isinstance(h, int) and w > 0 and h > 0 and (w < 100 or h < 100):
            phase_fail(f"Window too small: {w}x{h}")
        _foreground_and_maximize(win.get("handle", 0))
        _close_first_run(win.get("handle", 0))
    else:
        phase_fail(f"Window matching '{WINDOW_TITLE_RE}' not found")


def _close_first_run(handle: int):
    """Press the button that closes the app's first-run dialog, when the config names it.

    A dialog that only a fresh PC shows covers every page: the walk then "verifies" twelve
    pages by reading the same dialog twelve times (windows-computer-use-mcp, 2026-12-27).
    """
    name = cfg("first_run_close")
    if not name:
        return
    import pywinauto

    def button():
        w = pywinauto.Application(backend="uia").connect(handle=handle).window(handle=handle)
        return next((b for b in w.descendants(control_type="Button") if (b.window_text() or "").strip() == name), None)

    for _ in range(10):
        found = button()
        if found:
            break
        time.sleep(2)
    else:
        log_warn(f"First-run button '{name}' not found (normal when the app has run on this PC before)")
        return
    found.invoke()
    time.sleep(2)
    if button():
        phase_fail(f"First-run dialog still open after pressing '{name}'")
    log(f"First-run dialog closed with '{name}'")


# ── Phase 5: Screenshot ──────────────────────────────────────────────


def take_screenshot(output_dir: str):
    os.makedirs(output_dir, exist_ok=True)
    win = cua_find_window(WINDOW_TITLE_RE, retry_seconds=2)
    if win:
        _foreground_and_maximize(win.get("handle", 0))
    path = os.path.join(output_dir, f"cua-smoke-{int(time.time())}.png")
    result = cua_screenshot(0, path)
    if result and os.path.exists(result):
        log(f"Screenshot saved: {result} ({os.path.getsize(result)} bytes)")
    else:
        log("Screenshot not available (CUA client needed)")


# ── Phase 6: Feature-route smoke ─────────────────────────────────────


def check_feature_route():
    try:
        resp = urllib.request.urlopen(f"{BACKEND_URL}{FEATURE_PATH}", timeout=5)
        body = json.loads(resp.read())
        log(f"Feature route {FEATURE_PATH}: HTTP {resp.status}")
        if resp.status == 200:
            log(f"  response keys: {list(body.keys())[:5]}")
    except Exception as e:
        log(f"Feature route check failed (non-fatal): {e}")


# ── Phase 7: Diagnostics ─────────────────────────────────────────────


def check_diagnostics():
    try:
        resp = urllib.request.urlopen(f"{BACKEND_URL}{DIAGNOSTICS_PATH}", timeout=5)
        data = json.loads(resp.read())
        if data.get("success"):
            d = data["data"]
            log(f"Backend: {d['backend'].get('status')} v{d['backend'].get('version')}")
            log(
                f"System: CPU {d['system'].get('cpu_percent')}% | "
                f"Mem {d['system'].get('memory_percent')}% | "
                f"Disk {d['system'].get('disk_percent')}%"
            )
            log(f"Tools: {d['tools'].get('total')} registered")
            log(f"CUA: Tesseract={d['cua_status']['tesseract_available']} Window={d['cua_status']['window_found']}")
            if d.get("errors", {}).get("count", 0) > 0:
                log(f"WARNING: {d['errors']['count']} errors logged")
        else:
            log(f"Diagnostics returned: {data}")
    except Exception as e:
        log(f"Diagnostics check failed (non-fatal): {e}")


# ── Phase 8: WebView bridge proof (OCR) ──────────────────────────────


def verify_webview_bridge(output_dir: str):
    if not cua_available():
        log("CUA client unavailable -- WebView bridge check skipped")
        return
    os.makedirs(output_dir, exist_ok=True)
    # Retry with delay: the frontend's OWN health poll (independent of the backend
    # being reachable, which was already confirmed in Phase 3) uses exponential
    # backoff (1s, 2s, 4s, 8s, 16s, 30s per the connection-health standard). If its
    # first attempt landed before the backend finished binding, a single-shot check
    # right after Phase 6/7 can catch it mid-backoff and false-fail a healthy app
    # (kicad-mcp, 2026-09-22: confirmed "System Online" appears fine given ~15-20s).
    text = ""
    for attempt in range(6):
        win = cua_find_window(WINDOW_TITLE_RE, retry_seconds=2)
        if win:
            _foreground_and_maximize(win.get("handle", 0))
        snap_path = os.path.join(output_dir, f"bridge-snap-{int(time.time())}.png")
        result = cua_screenshot(0, snap_path)
        text = cua_ocr_text(0, snap_path or "")
        if not text and result and os.path.exists(snap_path):
            text = cua_ocr_text(image_path=snap_path)
        if BRIDGE_OK_TEXT.lower() in text.lower() or "connected" in text.lower():
            log(f"WebView bridge OK (found '{BRIDGE_OK_TEXT}' in screenshot OCR, attempt {attempt + 1})")
            return
        if attempt < 5:
            time.sleep(5)
    if text:
        log(f"WebView OCR text: {text[:200]}")
        phase_fail(f"WebView bridge not OK - likely API_BASE/CSP/CORS (expected '{BRIDGE_OK_TEXT}')")
    else:
        phase_fail("WebView bridge not checked: no screenshot, or no text read from it")


# ── Phase 9: Nav click-through ──────────────────────────────────────


def _verify_page_ocr(text: str, label: str, expected: str) -> bool:
    """Check OCR text for page validity. Returns True if page seems OK."""
    text_lower = text.lower()
    # Bare "error"/"timeout"/"not found" are too broad: legitimate pages describe
    # error-handling behavior, show log entries with an ERROR level, have a
    # "Timeout (s)" settings field, or show a genuine "Service: Not found" status
    # for an optional integration that simply isn't running (found via
    # teleoperator-mcp's Inbox page false-positiving on "Warnings and errors are
    # surfaced" descriptive text, and browser-mcp's Settings page false-positiving
    # on "Vllm :8000 Not found" -- a correct, expected status, not an error).
    # Use specific failure phrases instead.
    fail_keywords = [
        "404",
        "page not found",
        "resource not found",
        "could not find",
        "internal server error",
        "bad gateway",
        "unexpected error",
        "an error occurred",
        "application error",
        "failed to load",
        "connection timed out",
        "request timed out",
    ]
    for kw in fail_keywords:
        if kw in text_lower:
            log(f"  Page '{label}': ERROR keyword '{kw}' found in OCR")
            return False
    if not text.strip():
        log(f"  Page '{label}': EMPTY OCR - page may be blank or not loading")
        return False
    if expected.lower() in text_lower:
        log(f"  Page '{label}': V OK (found '{expected}')")
        return True
    log(f"  Page '{label}': X expected '{expected}' not found in OCR - page may be wrong")
    return False


_NAV_STATE = {"pages": 0}  # pages visited by the last nav walk; feeds the backend-receipt phase


def _sidebar_links(w, column=None):
    """Sidebar links read from the live UI, top to bottom, as [(label, element)].

    The sidebar is the largest group of visible, labelled Hyperlinks sharing one x-extent,
    so in-page links elsewhere on the page are not mistaken for navigation. Pass that
    x-extent as `column` once it is known: when the sidebar scrolls away with the page, an
    in-page list of links can become the largest group.
    """
    columns = {}
    for el in w.descendants(control_type="Hyperlink"):
        try:
            label = (el.window_text() or "").strip()
            if not label or not el.is_visible():
                continue
            rect = el.rectangle()
        except Exception:  # element vanished mid-scan, next pass re-reads it
            continue
        columns.setdefault((rect.left, rect.right), []).append((rect.top, label, el))
    entries = columns.get(column, []) if column else max(columns.values(), key=len, default=[])
    seen, links = set(), []
    for _top, label, el in sorted(entries, key=lambda item: item[0]):
        if label not in seen:
            seen.add(label)
            links.append((label, el))
    return links


def _invoke(el) -> bool:
    """Navigate via the UIA Invoke control pattern. No mouse, no keyboard,
    no coordinates, no fallback to clicking.

    This is the ONLY actuation the nav walk uses, deliberately. Fleet evidence
    (virtualization-mcp, 2026-11-07, two full walks): pixel clicks on WebView2
    sidebar links - UIA click_input() AND synthetic left button presses -
    intermittently open the link context menu ("Open link in new window"...)
    instead of navigating, while OCR-against-sidebar-text cannot tell a menu
    from a navigation (the label is on screen either way) and digest-diff
    happily counts a menu popup as "visible effect". Every coordinate-based
    clicking path, no matter how guarded, can produce that false pass, so
    none of them exist anymore. An element without Invoke support returns
    False and the round fails loudly with its label attached.
    """
    try:
        el.invoke()
        return True
    except Exception:
        return False


def _sidebar_viewport(w):
    """Bounding box of the sidebar hyperlink column, or None."""
    try:
        cols = {}
        for el in w.descendants(control_type="Hyperlink"):
            try:
                if not (el.window_text() or "").strip() or not el.is_visible():
                    continue
                r = el.rectangle()
            except Exception:
                continue
            cols.setdefault((r.left, r.right), []).append(r.top)
        if not cols:
            return None
        (left, right), _tops = max(cols.items(), key=lambda kv: len(kv[1]))
        return (left, right)
    except Exception:
        return None


def _scroll_sidebar(w, handle: int, viewport, notches: int) -> bool:
    """Roll the wheel over the sidebar middle. Returns False when focus is lost."""
    if not viewport:
        return False
    left, right = viewport
    try:
        cur = cua_find_window(WINDOW_TITLE_RE, retry_seconds=2) or {}
        r = cur.get("rect", {}) or {}
        top, height = r.get("top", 0) or 0, r.get("height", 0) or 0
    except Exception:
        return False
    return _wheel(handle, (left + right) // 2, top + height // 2, notches)


def _scroll_into_view(w, handle: int, label: str, viewport, tries: int = 12):
    """Wheel the sidebar until `label` is visible. Returns the element or None.

    Below-fold entries report is_visible() False with stale off-window rects;
    clicking those coordinates hits black space or the taskbar (observed
    2026-11-07: 15-entry sidebar, only the top ~7 visible). Never click what
    is not on screen.
    """
    for _ in range(tries):
        try:
            for el in w.descendants(control_type="Hyperlink"):
                try:
                    if (el.window_text() or "").strip() != label or not el.is_visible():
                        continue
                    return el
                except Exception:
                    continue
        except Exception:
            pass
        if not _scroll_sidebar(w, handle, viewport, 3):
            return None
        time.sleep(0.4)
    return None


def _menu_text_present(text: str) -> bool:
    """True if OCR text contains WebView2 link-menu phrases.

    UIA Menu detection can miss owner-drawn/rendered menus; the OCR text does
    not lie. Either signal fails the round loudly instead of letting a menu
    masquerade as a successful navigation.
    """
    lowered = (text or "").lower()
    return "open link in new window" in lowered or ("save link as" in lowered and "copy link" in lowered)


def _plain_name(label: str) -> str:
    """The page name without a leading icon, which OCR cannot read."""
    start = next((i for i, c in enumerate(label) if c.isalnum()), 0)
    return label[start:].strip().lower()


def _ocr_main_panel_text(snap_path: str) -> str:
    """OCR the main content area only (right ~78% of the screenshot).

    Sidebar labels are visible on EVERY page, so checking the full-screenshot
    OCR for the page name can never fail - a context menu over the sidebar
    "verifies" just as well as the real page. Cropping the sidebar out makes
    the label check mean something again.
    """
    try:
        from PIL import Image

        with Image.open(snap_path) as img:
            w, h = img.size
            crop = img.crop((int(w * 0.22), 0, w, h))
            try:
                import pytesseract

                pytesseract.pytesseract.tesseract_cmd = r"C:\Program Files\Tesseract-OCR\tesseract.exe"
                return pytesseract.image_to_string(crop.convert("L"))
            except Exception:
                return ""
    except Exception:
        return ""


def _menu_open(w) -> bool:
    """True if a UIA context menu is currently showing in the target window."""
    try:
        for m in w.descendants(control_type="Menu"):
            try:
                if m.is_visible():
                    return True
            except Exception:
                continue
    except Exception:
        pass
    return False


def _pages_covered(snaps: list) -> bool:
    """True if the middle of the window never changes from page to page: something covers them all.

    Measured on six apps: real pages differ by 1 to 29 percent there, a few pairs of empty
    pages by 0; behind a dialog every pair differs by 0.
    """
    from PIL import Image, ImageChops

    middles = []
    for path in snaps:
        with Image.open(path) as im:
            w, h = im.size
            box = (int(w * 0.35), int(h * 0.3), int(w * 0.7), int(h * 0.8))
            middles.append(im.convert("L").crop(box).resize((160, 100)))
    if len(middles) < 3:
        return False
    for a, b in itertools.pairwise(middles):
        pixels = ImageChops.difference(a, b).tobytes()
        if sum(p > 40 for p in pixels) > len(pixels) * 0.005:
            return False
    return True


def _log_nav_changes(snap_dir: str, labels: list):
    """Say when pages were added or removed since the last run, then remember this run."""
    path = os.path.join(snap_dir, "nav-last.json")
    try:
        with open(path, encoding="utf-8") as f:
            before = json.load(f)
    except (OSError, ValueError):
        before = None
    if before is not None:
        added = [label for label in labels if label not in before]
        removed = [label for label in before if label not in labels]
        if added or removed:
            log(f"Sidebar changed since last run: added {added}, removed {removed}")
    with open(path, "w", encoding="utf-8") as f:
        json.dump(labels, f)


def nav_click_through(output_dir: str):
    """Walk every sidebar page the app actually offers; fail the phase on any problem.

    Pages are discovered from the live UI on each run, so adding or deleting a sidebar
    entry needs no config change (a configured list went stale silently, and a repo with
    no list walked a hardcoded four-page default). The phase FAILS when no sidebar is found,
    a page's screenshot is identical to the previous page's (navigation had no visible
    effect), or a page shows an error/empty OCR. Optional config `nav_must_include`
    (labels) guards against discovery regressions; legacy `nav_routes` is ignored.
    """
    if not cua_available():
        log("CUA client unavailable -- nav click-through skipped")
        return
    _release_mouse()
    _show_automation_warning()

    win = cua_find_window(WINDOW_TITLE_RE)
    if not win:
        phase_fail("No window found for nav click-through")
    handle = win.get("handle", 0)
    snap_dir = os.path.join(output_dir, "nav")
    os.makedirs(snap_dir, exist_ok=True)

    _foreground_and_maximize(handle)

    import pywinauto

    w = pywinauto.Application(backend="uia").connect(handle=handle).window(handle=handle)
    # Settle + retry: the scan runs right after maximize, and a WebView2 UIA
    # tree mid-re-layout reports every link invisible/unnamed (observed
    # 2026-11-01 on splatmaker-mcp: 0 links found, same binary passed twice
    # before and after - app renders fine, the scan was just early).
    labels: list = []
    for attempt in range(1, 4):
        time.sleep(5)
        labels = [label for label, _el in _sidebar_links(w)]
        if labels:
            if attempt > 1:
                log(f"Sidebar discovered on attempt {attempt} (UIA settle race, not an app bug)")
            break
        log(f"Sidebar scan attempt {attempt}: no links yet, waiting for the UIA tree to settle")
    if labels:
        # Scrolling discovery: below-fold entries are invisible to UIA, so walk
        # the sidebar top to bottom, merging every scan. Stops when two full
        # sweeps add nothing new. Without this, long sidebars silently skip
        # every page below the fold (observed 2026-11-07: 8 of 12 walked).
        viewport = _sidebar_viewport(w)
        _scroll_sidebar(w, handle, viewport, -30)
        time.sleep(0.6)
        seen = list(labels)
        stable_rounds = 0
        for _ in range(15):
            if not _scroll_sidebar(w, handle, viewport, 3):
                # comms-mcp 0.9.2: 5 of 15 pages were never opened and the run still passed
                phase_fail("the sidebar could not be scrolled, so pages below the visible part are unchecked")
            time.sleep(1.2)  # a slow PC reports the new positions late
            grown = False
            for label, _el in _sidebar_links(w, viewport):
                if label not in seen:
                    seen.append(label)
                    grown = True
            if grown:
                stable_rounds = 0
            else:
                stable_rounds += 1
                if stable_rounds >= 3:
                    break
        if len(seen) > len(labels):
            log(f"Scrolling discovery added {len(seen) - len(labels)} below-fold pages")
        else:
            _capture_visible(handle, os.path.join(snap_dir, "scrolled.png"))
            log("Scrolling the sidebar showed no further pages (picture: scrolled.png)")
        labels = seen
        _scroll_sidebar(w, handle, viewport, -30)
        time.sleep(0.6)
    if not labels:
        phase_fail("no sidebar links discovered (icon-only collapsed sidebar, or nav is not <a> links)")
    log(f"Discovered {len(labels)} sidebar pages: {', '.join(labels)}")
    if cfg("nav_routes"):
        log("config nav_routes is ignored: pages are discovered from the sidebar (you can remove it)")
    _log_nav_changes(snap_dir, labels)

    failures = [
        (label, "required by nav_must_include but not in sidebar")
        for label in cfg("nav_must_include", [])
        if label not in labels
    ]
    previous = None
    snaps: list = []
    for index, label in enumerate(labels, 1):
        try:
            _ensure_uncovered(handle)
            viewport = _sidebar_viewport(w)
            el = _scroll_into_view(w, handle, label, viewport)
            if el is None:
                failures.append((label, "never scrolled into view after 12 wheel rounds"))
                continue
            if not _invoke(el):
                failures.append((label, "UIA Invoke not supported - no click fallback by design"))
                continue
            time.sleep(3)

            slug = "".join(c if c.isalnum() else "-" for c in label.lower()).strip("-")
            snap_path = os.path.join(snap_dir, f"nav-{index:02d}-{slug}.png")

            menu_free = False
            for _attempt in (1, 2):
                visible = _capture_visible(handle, snap_path)
                text_full = cua_ocr_text(handle, snap_path)
                if _menu_open(w) or _menu_text_present(text_full):
                    log(f"Nav '{label}': context menu detected - dismissing and re-invoking once")
                    _foreground_and_maximize(handle)  # Escape needs the focus
                    _release_mouse(handle)
                    time.sleep(0.5)
                    if _invoke(el):
                        time.sleep(3)
                        continue
                    failures.append((label, "re-invoke refused after menu dismiss"))
                    break
                menu_free = True
                break
            if not menu_free:
                failures.append((label, "context menu persisted after dismiss + re-invoke"))
                continue

            if not visible:
                what = _covered_by(handle) or "a window that is gone again"
                failures.append((label, f"covered by {what}: page not verified, see the screenshot and rerun"))
                continue
            with open(snap_path, "rb") as f:
                digest = hashlib.md5(f.read(), usedforsecurity=False).hexdigest()
            if digest == previous:
                failures.append((label, "screenshot identical to the previous page: navigation had no visible effect"))
            previous = digest
            snaps.append(snap_path)

            text = text_full
            if not _verify_page_ocr(text, label, ""):
                failures.append((label, "error page or empty OCR"))
                continue
            # Label check reads the MAIN PANEL only: sidebar labels are visible
            # on every page, so a full-screenshot match cannot distinguish a
            # real navigation from a context menu sitting over the sidebar.
            main_text = _ocr_main_panel_text(snap_path)
            if _plain_name(label) not in main_text.lower():
                log_warn(f"Page '{label}': name not found in main-panel OCR (title may differ; check the screenshot)")
            log(f"Nav {index}/{len(labels)} '{label}': ok")
        except PhaseFailed:
            raise
        except Exception as e:
            failures.append((label, str(e)))
            log(f"Nav '{label}' failed: {e}")
            _release_mouse(handle)

    _release_mouse(handle)
    _NAV_STATE["pages"] = len(labels)
    if _pages_covered(snaps):
        failures.append(
            ("all pages", "the middle of the window never changes: a dialog covers them (set first_run_close)")
        )
    if failures:
        phase_fail(f"nav walk problems: {failures}")
    log(f"All {len(labels)} discovered pages navigated, each visibly different from the last")


# ── Phase 9b: Backend-receipt proof (bypasses webview entirely) ─────────


def verify_backend_received_requests(baseline_count: int):
    """Prove the webview's own fetches actually reached the backend.

    OCR-based nav verification can pass even when EVERY webview fetch is
    silently failing -- a page's title renders via client-side routing
    regardless of whether its data call succeeded, so a page showing its own
    name in OCR proves nothing about connectivity. This phase queries the
    backend's own request log directly (a plain HTTP GET, immune to whatever
    might be blocking the webview's fetches -- e.g. AppContainer loopback
    isolation when the installed app was launched from within a sandboxed
    parent process) and checks whether the nav-walk actually generated new
    backend traffic. Requires the target repo's backend to implement
    GET {request_log_path} returning {"count": int, "requests": [...]} --
    if it 404s, this repo hasn't adopted the pattern yet; skip, don't fail.
    See mcp-central-docs HANDOVER.md 2026-09-20 for the incident this
    phase exists to catch (browser-mcp: zero webview requests ever landed,
    across every page, for an entire CUA run -- OCR nav-walk still said
    'ALL PHASES PASSED').
    """
    try:
        req = urllib.request.Request(f"{BACKEND_URL}{REQUEST_LOG_PATH}")
        with urllib.request.urlopen(req, timeout=5) as resp:
            if resp.status == 404:
                log("Backend-receipt check skipped (repo has no request-log endpoint yet)")
                return
            data = json.loads(resp.read().decode())
    except urllib.error.HTTPError as e:
        if e.code == 404:
            log("Backend-receipt check skipped (repo has no request-log endpoint yet)")
            return
        raise
    except Exception as e:
        log(f"Backend-receipt check failed to query (non-fatal): {e}")
        return

    new_count = data.get("count", 0) - baseline_count
    nav_route_count = _NAV_STATE["pages"]
    if new_count <= 0:
        phase_fail(
            f"Backend received ZERO new requests during nav click-through "
            f"({nav_route_count} pages visited). The webview's fetches are not "
            f"reaching the backend at all -- every page's OCR pass is a false "
            f"positive proving only that titles render, not that data loads."
        )
    elif new_count < nav_route_count:
        log_warn(
            f"Backend received only {new_count} new requests for {nav_route_count} "
            f"pages visited -- some pages' fetches may not be landing."
        )
    else:
        log(f"Backend-receipt OK: {new_count} requests logged during nav click-through")


def _get_request_log_count() -> int:
    try:
        req = urllib.request.Request(f"{BACKEND_URL}{REQUEST_LOG_PATH}")
        with urllib.request.urlopen(req, timeout=5) as resp:
            return json.loads(resp.read().decode()).get("count", 0)
    except Exception:
        return 0


# ── Phase 10: Log analysis ────────────────────────────────────────────


def analyze_logs():
    """Read the Tauri app logs and report errors/warnings."""
    repo = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    log_paths = []
    for conf in ("native", "src-tauri"):
        try:
            with open(os.path.join(repo, conf, "tauri.conf.json"), encoding="utf-8") as f:
                logs = os.path.join(os.environ["LOCALAPPDATA"], json.load(f)["identifier"], "logs")
        except (OSError, ValueError, KeyError):
            continue
        # written since this run started: older logs belong to earlier builds
        log_paths += [
            os.path.join(logs, n)
            for n in (os.listdir(logs) if os.path.isdir(logs) else [])
            if n.endswith(".log") and os.path.getmtime(os.path.join(logs, n)) >= _STARTED
        ]
    if not log_paths:
        log_warn("no app log from this run found, nothing analyzed")
    errors = []
    warnings = []

    for path in log_paths:
        if not os.path.exists(path):
            continue
        log(f"Analyzing log: {path} ({os.path.getsize(path)} bytes)")
        try:
            with open(path, encoding="utf-8", errors="replace") as f:
                for line in f:
                    stripped = line.strip()
                    if not stripped:
                        continue
                    if "ERROR" in stripped or "CRITICAL" in stripped:
                        errors.append(stripped)
                    elif "WARNING" in stripped or "WARN" in stripped:
                        warnings.append(stripped)
        except Exception as e:
            log(f"Could not read {path}: {e}")

    if errors:
        log(f"ERRORS FOUND ({len(errors)}):")
        for err in errors[:10]:
            log(f"  ! {err[:200]}")
    else:
        log(f"No errors found in {len(log_paths)} log files")

    if warnings:
        log(f"Warnings: {len(warnings)}")
        for warn in warnings[:5]:
            log(f"  ? {warn[:200]}")

    if errors:
        phase_fail(f"{len(errors)} errors found in app logs")


# ── Phase 11: Uninstall ───────────────────────────────────────────────


def uninstall():
    uninstaller = os.path.join(INSTALL_DIR, "uninstall.exe")
    if not os.path.exists(uninstaller):
        if _INSTALLED:
            log(f"Uninstaller not found at {uninstaller}")
        return
    r = subprocess.run([uninstaller, "/S"], capture_output=True, timeout=60)
    log(f"Uninstaller exited with code {r.returncode}")
    # The NSIS uninstaller hands over to a copy of itself and returns at once: wait for the result.
    for _ in range(30):
        time.sleep(2)
        if not _registered_apps():
            log("Clean: app uninstalled")
            return
    phase_fail(f"still registered 60 s after uninstalling: {_registered_apps()}")


def _registered_apps() -> list[str]:
    """Uninstall entries that match, read directly (a PowerShell query timed out on a busy PC)."""
    import fnmatch
    import winreg

    found = []
    path = r"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall"
    for root in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
        with winreg.OpenKey(root, path) as key:
            for i in range(winreg.QueryInfoKey(key)[0]):
                try:
                    with winreg.OpenKey(key, winreg.EnumKey(key, i)) as entry:
                        name = str(winreg.QueryValueEx(entry, "DisplayName")[0])
                except OSError:
                    continue
                if fnmatch.fnmatch(name.lower(), REGISTRY_FILTER.lower()):
                    found.append(name)
    return found


# ── Main ──────────────────────────────────────────────────────────────


def _write_result(output_dir, installer, phase_results, passed, failed, fatal_failed):
    """Write cua-reports/cua-result.json: the machine-readable record the release gate checks.

    A gate must never trust "a report exists" (see CRITICAL PITFALLs above). It verifies
    installer_sha256 against the release asset it is about to ship, all_passed, pywinauto, and that the
    Backend-receipt proof phase ran and passed.
    """
    import datetime

    sha = size = None
    if installer and os.path.isfile(installer):
        h = hashlib.sha256()
        with open(installer, "rb") as fh:
            for chunk in iter(lambda: fh.read(1024 * 1024), b""):
                h.update(chunk)
        sha, size = h.hexdigest(), os.path.getsize(installer)
    proof = any(p["name"] == "Backend-receipt proof" and p["ok"] for p in phase_results)
    result = {
        "schema": 1,
        "smoke_version": CUA_SMOKE_VERSION,
        "product": PRODUCT_NAME,
        "installer": os.path.basename(installer) if installer else None,
        "installer_sha256": sha,
        "installer_size": size,
        "pywinauto": bool(_HAS_PYWAUTO),
        "backend_receipt_proof": proof,
        "phases": phase_results,
        "passed": passed,
        "failed": failed,
        "all_passed": bool(passed and not failed and not fatal_failed and _HAS_PYWAUTO and proof and sha),
        "finished_at": datetime.datetime.now(datetime.UTC).isoformat(),
    }
    os.makedirs(output_dir, exist_ok=True)
    with open(os.path.join(output_dir, "cua-result.json"), "w", encoding="utf-8") as fh:
        json.dump(result, fh, indent=2)
    print(f"  Wrote {os.path.join(output_dir, 'cua-result.json')} (all_passed={result['all_passed']})")


def main():
    # Self-check: warn if template version differs
    _check_version()

    parser = argparse.ArgumentParser(description="CUA-NSIS smoke test")
    parser.add_argument("--installer", help="Path to NSIS installer .exe")
    parser.add_argument("--config", help="Path to cua-nsis-config.json")
    parser.add_argument("--output-dir", default="cua-reports", help="Screenshot output directory")
    parser.add_argument("--screen-wait", type=int, default=2400, help="Seconds to wait for another run to end")
    args = parser.parse_args()

    if args.config:
        _CONFIG.update(load_config(args.config))

    _nav_baseline = {"count": 0}

    def _capture_nav_baseline():
        _nav_baseline["count"] = _get_request_log_count()

    def _run_nav_and_capture_baseline():
        _capture_nav_baseline()
        nav_click_through(args.output_dir)

    _installer = {"path": None}

    def _install_phase():
        _installer["path"] = args.installer or find_installer()
        silent_install(_installer["path"])

    phases = [
        (True, "Kill stale processes", lambda: kill_stale()),
        (True, "Install NSIS", _install_phase),
        (True, "Launch app", launch_app),
        (False, "Verify window", verify_window),
        (False, "Screenshot", lambda: take_screenshot(args.output_dir)),
        (False, "Feature route", check_feature_route),
        (False, "Check diagnostics", check_diagnostics),
        (False, "WebView bridge", lambda: verify_webview_bridge(args.output_dir)),
        (False, "Nav click-through", _run_nav_and_capture_baseline),
        (False, "Backend-receipt proof", lambda: verify_backend_received_requests(_nav_baseline["count"])),
        (False, "Analyze app logs", analyze_logs),
        (False, "No terminals opened by the app", _TERMINALS.check),
        (False, "Uninstall", uninstall),
    ]

    passed = failed = 0
    fatal_failed = False
    phase_results: list[dict] = []

    print(f"\n{'=' * 50}")
    print(f"  CUA Smoke Test - {PRODUCT_NAME}")
    print(f"{'=' * 50}\n")

    if not _HAS_PYWAUTO:
        print("  !!! WARNING: pywinauto is not importable in this venv. !!!")
        print("  !!! Every GUI-driven phase will be SILENTLY SKIPPED.   !!!")
        print("  !!! Run: uv add --dev pywinauto pillow pytesseract     !!!")
        print("  !!! This run cannot verify the UI actually works.\n")

    take_screen(args.screen_wait)
    try:
        for is_fatal, name, fn in phases:
            print(f"  Phase {phases.index((is_fatal, name, fn)) + 1}: {name}")
            try:
                fn()
                print(f"  V {name}\n")
                passed += 1
                phase_results.append({"name": name, "ok": True})
            except PhaseFailed:
                print(f"  X {name}\n")
                failed += 1
                phase_results.append({"name": name, "ok": False})
                if is_fatal:
                    fatal_failed = True
            except Exception as e:
                print(f"  X {name}: {e}\n")
                failed += 1
                phase_results.append({"name": name, "ok": False, "error": str(e)[:300]})
                if is_fatal:
                    fatal_failed = True
    finally:
        _release_mouse()
        _write_result(args.output_dir, _installer["path"], phase_results, passed, failed, fatal_failed)

    print(f"{'=' * 50}")
    print(f"  Result: {passed}/{passed + failed} phases passed")
    if not _HAS_PYWAUTO:
        print("  WARNING: pywinauto was NOT importable in this venv - every GUI-driven")
        print("  phase (window verify, screenshot, WebView OCR, nav click-through) was")
        print("  SILENTLY SKIPPED, not verified. This run does NOT prove the UI works.")
        print("  Fix: add pywinauto, pillow, pytesseract as dev dependencies and re-run.")
    if failed:
        print(f"  {failed} phase(s) FAILED")
    if fatal_failed:
        print("  FATAL phase failure - see above")
        sys.exit(1)
    if failed or not _HAS_PYWAUTO:
        print("  NOT ALL PHASES PASSED - do not report this run as a clean pass")
        print(f"{'=' * 50}\n")
        sys.exit(1)
    print("  ALL PHASES PASSED")
    print(f"{'=' * 50}\n")


if __name__ == "__main__":
    main()
