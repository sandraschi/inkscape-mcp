use std::fs::{self, OpenOptions};
use std::io::{BufRead, BufReader, Write};
use std::net::{SocketAddr, TcpListener, TcpStream};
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
// Operator port (WEBAPP_PORTS inkscape-mcp-native), never the dev backend's 11028,
// so the installed app and start.ps1 can run side by side.
pub const BACKEND_PORT: u16 = 11276;
#[cfg(windows)]
const CREATE_NO_WINDOW: u32 = 0x0800_0000;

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

/// Run taskkill without flashing a console window.
#[cfg(windows)]
fn taskkill(args: &[&str]) {
    use std::os::windows::process::CommandExt;
    let _ = Command::new("taskkill.exe")
        .args(args)
        .creation_flags(CREATE_NO_WINDOW)
        .stdin(Stdio::null())
        .stdout(Stdio::null())
        .stderr(Stdio::null())
        .status();
}

/// Wait until the port can be bound; if it is taken, kill a leftover backend of this app.
///
/// Image-name only: never kill whoever owns the port (TAURI_PRODUCTION_PITFALLS.md
/// section 15: that once killed Docker Desktop) and never this app's own exe
/// (issue #14). Only when the port is taken, because the same exe can be another MCP
/// client's stdio server, and synchronous, so it cannot hit the backend spawned right
/// after it (issue #15).
fn free_port(port: u16) -> bool {
    for attempt in 0..240 {
        // The same bind the backend is about to do.
        if TcpListener::bind(("127.0.0.1", port)).is_ok() {
            return true;
        }
        if attempt == 0 {
            #[cfg(windows)]
            taskkill(&["/F", "/T", "/IM", BACKEND_NAME]);
        }
        thread::sleep(Duration::from_millis(500));
    }
    false
}

/// Stop the backend started by this app. The backend is a PyInstaller onefile exe:
/// the child we hold is its bootloader and the server is a grandchild, so the whole
/// tree has to go, or the server survives and keeps the port.
pub fn stop_managed_child(state: &BackendProcess) {
    if let Some(mut child) = state.0.lock().unwrap().take() {
        #[cfg(windows)]
        taskkill(&["/F", "/T", "/PID", &child.id().to_string()]);
        let _ = child.kill();
        let _ = child.wait();
    }
}

pub fn spawn_backend(app: AppHandle, state: &BackendProcess) -> Result<String, String> {
    stop_managed_child(state);
    if !free_port(BACKEND_PORT) {
        let msg = format!("port {BACKEND_PORT} is held by another program");
        log_line(&app, &msg);
        return Err(msg);
    }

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
        .stdin(Stdio::null())
        .stdout(Stdio::piped())
        .stderr(Stdio::piped());

    #[cfg(windows)]
    {
        use std::os::windows::process::CommandExt;
        command.creation_flags(CREATE_NO_WINDOW);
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
