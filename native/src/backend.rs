use std::fs::{self, OpenOptions};
use std::io::{BufRead, BufReader, Write};
use std::net::{SocketAddr, TcpStream};
use std::path::PathBuf;
use std::process::{Child, Command, Stdio};
use std::str::FromStr;
use std::sync::Mutex;
use std::thread;
use std::time::Duration;

use tauri::path::BaseDirectory;
use tauri::{AppHandle, Emitter, Manager};

pub struct BackendProcess(pub Mutex<Option<Child>>);

const BACKEND_NAME: &str = "inkscape-mcp-backend.exe";
const BACKEND_PORT: u16 = 11028;

fn dev_backend_path() -> Option<PathBuf> {
    if !cfg!(debug_assertions) {
        return None;
    }
    let path = PathBuf::from(env!("CARGO_MANIFEST_DIR"))
        .join("binaries")
        .join("inkscape-mcp-backend-x86_64-pc-windows-msvc.exe");
    path.exists().then_some(path)
}

fn log_line(app: &AppHandle, message: &str) {
    eprintln!("[backend] {message}");
    if let Ok(dir) = app.path().app_log_dir() {
        let _ = fs::create_dir_all(&dir);
        let log_path = dir.join("backend-spawn.log");
        if let Ok(mut file) = OpenOptions::new().create(true).append(true).open(log_path) {
            let _ = writeln!(file, "{message}");
        }
    }
}

fn resolve_bundled_backend(app: &AppHandle) -> Result<PathBuf, String> {
    let mut tried = Vec::new();

    if let Ok(path) = app.path().resolve(BACKEND_NAME, BaseDirectory::Resource) {
        tried.push(path.display().to_string());
        if path.exists() {
            return Ok(path);
        }
    }

    if let Ok(path) = app
        .path()
        .resolve("resources/inkscape-mcp-backend.exe", BaseDirectory::Resource)
    {
        tried.push(path.display().to_string());
        if path.exists() {
            return Ok(path);
        }
    }

    if let Ok(dir) = app.path().executable_dir() {
        let path = dir.join("resources").join(BACKEND_NAME);
        tried.push(path.display().to_string());
        if path.exists() {
            return Ok(path);
        }
    }

    Err(format!(
        "bundled backend missing from resources (tried: {})",
        tried.join("; ")
    ))
}

fn install_dir_from_backend(path: &PathBuf) -> PathBuf {
    if let Some(parent) = path.parent() {
        if parent
            .file_name()
            .is_some_and(|name| name.eq_ignore_ascii_case("resources"))
        {
            if let Some(install_dir) = parent.parent() {
                return install_dir.to_path_buf();
            }
        }
        return parent.to_path_buf();
    }
    PathBuf::from(".")
}

pub fn materialize_backend(app: &AppHandle) -> Result<PathBuf, String> {
    if let Some(dev_path) = dev_backend_path() {
        log_line(app, &format!("using dev backend: {}", dev_path.display()));
        return Ok(dev_path);
    }

    let bundled = resolve_bundled_backend(app)?;
    log_line(
        app,
        &format!("using bundled backend: {}", bundled.display()),
    );
    // Strip Windows extended-length prefix
    let s = bundled.to_string_lossy().to_string();
    let clean = s.strip_prefix("\\\\?\\").map(PathBuf::from).unwrap_or(bundled.clone());
    Ok(clean)
}

fn free_port(port: u16) -> bool {
    #[cfg(windows)]
    {
        // LOCAL PATCH (issue #14 follow-up): the upstream version launched a
        // detached PowerShell (`Start-Process powershell ...`) that killed every
        // inkscape-mcp-backend.exe BY NAME. Because the launcher returned
        // immediately, that killer landed ~1s AFTER the fresh backend had been
        // spawned, so it killed the new backend too -> GUI stayed Offline forever
        // (observed: newborn backend dies at t+1.3s, port 11028 never binds).
        // Fix: (a) run the cleanup synchronously so it finishes before we spawn,
        // (b) kill only the process that actually owns the port, never by name.
        let own_pid = std::process::id();
        let kill = format!(
            "Get-NetTCPConnection -LocalPort {port} -ErrorAction SilentlyContinue \
             | Where-Object {{ $_.OwningProcess -ne {own_pid} }} \
             | ForEach-Object {{ taskkill /F /PID $_.OwningProcess /T }}"
        );
        let _ = Command::new("powershell.exe")
            .args(["-NoProfile", "-Command", &kill])
            .stdout(Stdio::null()).stderr(Stdio::null())
            .status();
        // Give the OS a moment to release the port before the new backend binds.
        thread::sleep(Duration::from_millis(1200));
        true
    }
    #[cfg(not(windows))]
    { true }
}

fn stop_managed_child(state: &BackendProcess) {
    if let Some(mut child) = state.0.lock().unwrap().take() {
        let _ = child.kill();
        let _ = child.wait();
    }
}

pub fn spawn_backend(app: AppHandle, state: &BackendProcess) -> Result<String, String> {
    stop_managed_child(state);
    log_line(&app, "spawn_backend: killing old processes...");
    let _ = free_port(BACKEND_PORT);  // best-effort kill; Python E10048 retry handles leftovers
    log_line(&app, "spawn_backend: processes killed, materializing backend...");

    let backend_path = materialize_backend(&app)?;
    let workdir = app
        .path()
        .executable_dir()
        .ok()
        .unwrap_or_else(|| install_dir_from_backend(&backend_path));

    log_line(
        &app,
        &format!(
            "spawning {} (cwd {}) on port {BACKEND_PORT}",
            backend_path.display(),
            workdir.display()
        ),
    );

    // Strip \\?\ prefix from the path — harmless for CreateProcess but
    // avoids confusing child processes that inherit the path.
    let canon: PathBuf = backend_path.to_string_lossy().replace(r"\\?\", "").into();
    log_line(&app, &format!("spawning via: {canon:?}"));

    let mut command = Command::new(&canon);
    command
        .current_dir(&workdir)
        .env("MCP_PORT", BACKEND_PORT.to_string())
        .env("MCP_HOST", "127.0.0.1")
        .env("PYTHONUNBUFFERED", "1")
        .env("INKSCAPE_TAURI", "1")
        .stdout(Stdio::null())
        .stderr(Stdio::null());

    #[cfg(windows)]
    {
        use std::os::windows::process::CommandExt;
        // No creation flags — let the backend inherit the parent's console.
        // CREATE_NO_WINDOW + Stdio::piped() breaks PyInstaller's console init
        // even with console=False in the spec. The backend needs a valid
        // stderr handle to initialize loguru and uvicorn.
    }

    let mut child = command
        .spawn()
        .map_err(|e| format!("Failed to spawn {}: {e}", backend_path.display()))?;

    // Check if child exited immediately (crash before Python starts)
    let stdout = child.stdout.take();
    let stderr = child.stderr.take();
    state.0.lock().unwrap().replace(child);

    if let Some(out) = stdout {
        let app_handle = app.clone();
        thread::spawn(move || watch_backend_stream(out, app_handle));
    }

    if let Some(err) = stderr {
        let app_handle = app.clone();
        thread::spawn(move || watch_backend_stream(err, app_handle));
    }
    let health_app = app.clone();
    thread::spawn(move || {
        let addr = SocketAddr::from_str(&format!("127.0.0.1:{BACKEND_PORT}")).unwrap();
        let mut attempts = 0;
        loop {
            thread::sleep(Duration::from_secs(2));
            attempts += 1;
            match TcpStream::connect_timeout(&addr, Duration::from_secs(2)) {
                Ok(_) => {
                    log_line(&health_app, &format!("Backend health check PASSED on port {BACKEND_PORT} (attempt {})", attempts));
                    let _ = health_app.emit("backend-status", "ready");
                    return;
                }
                Err(e) => {
                    if attempts % 15 == 0 {
                        log_line(&health_app, &format!("Backend health check: {e} (attempt {})", attempts));
                    }
                }
            }
        }
    });

    Ok(format!("Backend starting on port {BACKEND_PORT}"))
}

fn watch_backend_stream<R: std::io::Read + Send + 'static>(stream: R, app: AppHandle) {
    let reader = BufReader::new(stream);
    let mut ready = false;
    for line in reader.lines().map_while(Result::ok) {
        log_line(&app, &line);
        if !ready
            && (line.contains("Uvicorn running") || line.contains("Application startup complete"))
        {
            ready = true;
            let _ = app.emit("backend-status", "ready");
        }
    }
}
