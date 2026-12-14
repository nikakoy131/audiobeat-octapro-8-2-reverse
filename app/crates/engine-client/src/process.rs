//! Locating and spawning the engine process.

use std::ffi::OsString;
use std::path::{Path, PathBuf};
use std::process::{Child, ChildStderr, ChildStdin, ChildStdout, Command, Stdio};

use crate::ClientConfig;

pub const ENGINE_ENV: &str = "OCTAPRO_ENGINE";

/// `CREATE_NO_WINDOW` process creation flag (winbase.h).
#[cfg(windows)]
const CREATE_NO_WINDOW: u32 = 0x0800_0000;

/// `OCTAPRO_ENGINE` if set, else `<exe_dir>/engine/octapro-engine` (`.exe` on Windows).
pub fn resolve_engine_path(env_value: Option<OsString>, exe_dir: &Path) -> PathBuf {
    if let Some(v) = env_value.filter(|v| !v.is_empty()) {
        return PathBuf::from(v);
    }
    let name = if cfg!(windows) {
        "octapro-engine.exe"
    } else {
        "octapro-engine"
    };
    exe_dir.join("engine").join(name)
}

/// The engine path for the running application.
pub fn default_engine_path() -> PathBuf {
    let exe_dir = std::env::current_exe()
        .ok()
        .and_then(|p| p.parent().map(Path::to_path_buf))
        .unwrap_or_default();
    resolve_engine_path(std::env::var_os(ENGINE_ENV), &exe_dir)
}

pub struct Spawned {
    pub child: Child,
    pub stdin: ChildStdin,
    pub stdout: ChildStdout,
    pub stderr: ChildStderr,
}

pub fn spawn(cfg: &ClientConfig) -> std::io::Result<Spawned> {
    let mut cmd = Command::new(&cfg.program);
    cmd.args(&cfg.args)
        .stdin(Stdio::piped())
        .stdout(Stdio::piped())
        .stderr(Stdio::piped());
    for (k, v) in &cfg.envs {
        cmd.env(k, v);
    }
    // The engine is a console program: without this flag a GUI app on Windows pops up a console
    // window for it.
    #[cfg(windows)]
    {
        use std::os::windows::process::CommandExt;
        cmd.creation_flags(CREATE_NO_WINDOW);
    }
    let mut child = cmd.spawn()?;
    let stdin = child.stdin.take().expect("piped stdin");
    let stdout = child.stdout.take().expect("piped stdout");
    let stderr = child.stderr.take().expect("piped stderr");
    Ok(Spawned {
        child,
        stdin,
        stdout,
        stderr,
    })
}
