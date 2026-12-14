//! Extract the embedded engine zip once into a per-user cache directory.
//!
//! Layout: `<root>/<key>/` holds the engine tree and a `.complete` marker. Extraction goes to
//! `<root>/<key>.partial-<pid>` first and is renamed into place, so two instances starting at
//! once cannot see a half-written directory (the loser of the rename uses the winner's copy).
//! Platform-neutral so it is unit-tested on Linux; only the Windows build embeds a zip.

use std::ffi::OsString;
use std::fs;
use std::io::{self, Cursor};
use std::path::{Path, PathBuf};
use std::time::{Duration, Instant, SystemTime};

pub const COMPLETE_MARKER: &str = ".complete";
/// Partial directories older than this are considered abandoned.
const STALE_PARTIAL: Duration = Duration::from_secs(3600);

#[derive(Debug, thiserror::Error)]
pub enum UnpackError {
    #[error("no cache directory candidates")]
    NoRoots,
    #[error("cannot unpack engine to {dir}: {error}")]
    Failed { dir: PathBuf, error: String },
    #[error("zip entry {0:?} escapes the target directory")]
    PathTraversal(String),
}

#[derive(Debug, Clone, PartialEq)]
pub struct Unpacked {
    pub dir: PathBuf,
    pub exe: PathBuf,
    /// `true` when this call extracted, `false` when an existing copy was reused.
    pub extracted: bool,
    pub millis: u128,
}

/// Candidate cache roots in order: `OCTAPRO_ENGINE_CACHE`, `%LOCALAPPDATA%\OctaPro\engine`,
/// `<temp>\OctaPro\engine`. Empty values are ignored.
pub fn cache_root(
    env: Option<OsString>,
    local_app_data: Option<OsString>,
    temp: &Path,
) -> Vec<PathBuf> {
    let mut roots = Vec::new();
    if let Some(v) = env.filter(|v| !v.is_empty()) {
        roots.push(PathBuf::from(v));
    }
    if let Some(v) = local_app_data.filter(|v| !v.is_empty()) {
        roots.push(PathBuf::from(v).join("OctaPro").join("engine"));
    }
    roots.push(temp.join("OctaPro").join("engine"));
    roots
}

fn is_complete(dir: &Path, exe_name: &str) -> bool {
    dir.join(COMPLETE_MARKER).is_file() && dir.join(exe_name).is_file()
}

/// Make sure `<root>/<key>` holds the extracted zip; try the roots in order.
pub fn ensure_unpacked(
    zip: &[u8],
    key: &str,
    roots: &[PathBuf],
    exe_name: &str,
) -> Result<Unpacked, UnpackError> {
    let mut last = None;
    for root in roots {
        match try_root(zip, key, root, exe_name) {
            Ok(u) => return Ok(u),
            // a corrupt zip fails identically everywhere
            Err(e @ UnpackError::PathTraversal(_)) => return Err(e),
            Err(e) => last = Some(e),
        }
    }
    Err(last.unwrap_or(UnpackError::NoRoots))
}

fn fail(dir: &Path, e: impl std::fmt::Display) -> UnpackError {
    UnpackError::Failed {
        dir: dir.to_path_buf(),
        error: e.to_string(),
    }
}

fn try_root(zip: &[u8], key: &str, root: &Path, exe_name: &str) -> Result<Unpacked, UnpackError> {
    let start = Instant::now();
    let finished = |dir: PathBuf, extracted: bool| Unpacked {
        exe: dir.join(exe_name),
        dir,
        extracted,
        millis: start.elapsed().as_millis(),
    };
    let target = root.join(key);
    if is_complete(&target, exe_name) {
        return Ok(finished(target, false));
    }
    if target.exists() {
        fs::remove_dir_all(&target).map_err(|e| fail(&target, e))?;
    }
    fs::create_dir_all(root).map_err(|e| fail(root, e))?;
    remove_stale_partials(root, key);
    let partial = root.join(format!("{key}.partial-{}", std::process::id()));
    if partial.exists() {
        fs::remove_dir_all(&partial).map_err(|e| fail(&partial, e))?;
    }
    if let Err(e) = extract(zip, &partial) {
        let _ = fs::remove_dir_all(&partial);
        return Err(match e {
            ExtractError::Traversal(n) => UnpackError::PathTraversal(n),
            ExtractError::Io(m) => fail(root, m),
        });
    }
    let extracted = promote(&partial, &target, exe_name).map_err(|e| fail(&target, e))?;
    Ok(finished(target, extracted))
}

/// Rename `partial` to `target`. If a finished copy is already there (another instance won the
/// race), drop `partial` and report `false`.
fn promote(partial: &Path, target: &Path, exe_name: &str) -> io::Result<bool> {
    fs::write(partial.join(COMPLETE_MARKER), b"")?;
    if is_complete(target, exe_name) {
        let _ = fs::remove_dir_all(partial);
        return Ok(false);
    }
    match fs::rename(partial, target) {
        Ok(()) => Ok(true),
        Err(e) => {
            if is_complete(target, exe_name) {
                let _ = fs::remove_dir_all(partial);
                Ok(false)
            } else {
                let _ = fs::remove_dir_all(partial);
                Err(e)
            }
        }
    }
}

enum ExtractError {
    Traversal(String),
    Io(String),
}

impl<E: std::fmt::Display> From<E> for ExtractError {
    fn from(e: E) -> Self {
        ExtractError::Io(e.to_string())
    }
}

fn extract(zip: &[u8], dest: &Path) -> Result<(), ExtractError> {
    let mut archive = zip::ZipArchive::new(Cursor::new(zip))?;
    fs::create_dir_all(dest)?;
    // validate every name before writing anything
    for i in 0..archive.len() {
        let f = archive.by_index(i)?;
        let raw = f.name().map(|n| n.into_owned()).unwrap_or_default();
        // the zip crate would quietly strip a leading root; an absolute entry is a broken zip
        let absolute = raw.starts_with(['/', '\\']) || raw.as_bytes().get(1) == Some(&b':');
        if absolute || f.enclosed_name().is_none() {
            return Err(ExtractError::Traversal(raw));
        }
    }
    for i in 0..archive.len() {
        let mut f = archive.by_index(i)?;
        let rel = f.enclosed_name().ok_or_else(|| {
            ExtractError::Traversal(f.name().map(|n| n.into_owned()).unwrap_or_default())
        })?;
        let out = dest.join(rel);
        if f.is_dir() {
            fs::create_dir_all(&out)?;
            continue;
        }
        if let Some(parent) = out.parent() {
            fs::create_dir_all(parent)?;
        }
        let mut w = fs::File::create(&out)?;
        io::copy(&mut f, &mut w)?;
        #[cfg(unix)]
        if let Some(mode) = f.unix_mode() {
            use std::os::unix::fs::PermissionsExt;
            fs::set_permissions(&out, fs::Permissions::from_mode(mode & 0o777))?;
        }
    }
    Ok(())
}

fn age(path: &Path) -> Option<Duration> {
    let m = fs::metadata(path).ok()?.modified().ok()?;
    SystemTime::now().duration_since(m).ok()
}

/// Remove `<key>.partial-*` directories older than an hour (crashed extractions).
fn remove_stale_partials(root: &Path, key: &str) {
    let prefix = format!("{key}.partial-");
    let Ok(rd) = fs::read_dir(root) else { return };
    for entry in rd.flatten() {
        let name = entry.file_name().to_string_lossy().into_owned();
        if name.starts_with(&prefix) && age(&entry.path()).is_some_and(|a| a > STALE_PARTIAL) {
            let _ = fs::remove_dir_all(entry.path());
        }
    }
}

/// Best-effort removal of everything in `root` except `keep` (older versions) and the live
/// partial directories of `keep`. Errors (files in use by an older instance) are ignored.
pub fn cleanup_siblings(root: &Path, keep: &str) {
    let Ok(rd) = fs::read_dir(root) else { return };
    let keep_partial = format!("{keep}.partial-");
    for entry in rd.flatten() {
        let name = entry.file_name().to_string_lossy().into_owned();
        if name == keep || name.starts_with(&keep_partial) {
            continue;
        }
        let p = entry.path();
        let _ = if p.is_dir() {
            fs::remove_dir_all(&p)
        } else {
            fs::remove_file(&p)
        };
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::io::Write;
    use std::sync::atomic::{AtomicU32, Ordering};

    const EXE: &str = "octapro-engine";

    struct Tmp(PathBuf);
    impl Tmp {
        fn new() -> Self {
            static N: AtomicU32 = AtomicU32::new(0);
            let p = std::env::temp_dir().join(format!(
                "octapro-unpack-test-{}-{}",
                std::process::id(),
                N.fetch_add(1, Ordering::SeqCst)
            ));
            let _ = fs::remove_dir_all(&p);
            fs::create_dir_all(&p).unwrap();
            Tmp(p)
        }
    }
    impl Drop for Tmp {
        fn drop(&mut self) {
            let _ = fs::remove_dir_all(&self.0);
        }
    }

    fn make_zip(entries: &[(&str, &[u8])]) -> Vec<u8> {
        let mut buf = Vec::new();
        {
            let mut w = zip::ZipWriter::new(Cursor::new(&mut buf));
            let opts = zip::write::SimpleFileOptions::default()
                .compression_method(zip::CompressionMethod::Deflated)
                .unix_permissions(0o755);
            for (name, data) in entries {
                w.start_file(*name, opts).unwrap();
                w.write_all(data).unwrap();
            }
            w.finish().unwrap();
        }
        buf
    }

    fn good_zip() -> Vec<u8> {
        make_zip(&[(EXE, b"engine"), ("_internal/lib.bin", b"lib")])
    }

    #[test]
    fn root_candidate_order() {
        let temp = PathBuf::from("T");
        let r = cache_root(Some("E".into()), Some("L".into()), &temp);
        assert_eq!(
            r,
            vec![
                PathBuf::from("E"),
                PathBuf::from("L").join("OctaPro").join("engine"),
                temp.join("OctaPro").join("engine"),
            ]
        );
        let r = cache_root(Some("".into()), None, &temp);
        assert_eq!(r, vec![temp.join("OctaPro").join("engine")]);
    }

    #[test]
    fn first_call_extracts_second_reuses() {
        let t = Tmp::new();
        let roots = vec![t.0.join("cache")];
        let a = ensure_unpacked(&good_zip(), "k1", &roots, EXE).unwrap();
        assert!(a.extracted);
        assert_eq!(a.dir, roots[0].join("k1"));
        assert_eq!(fs::read(&a.exe).unwrap(), b"engine");
        assert_eq!(fs::read(a.dir.join("_internal/lib.bin")).unwrap(), b"lib");
        assert!(a.dir.join(COMPLETE_MARKER).is_file());
        let b = ensure_unpacked(&good_zip(), "k1", &roots, EXE).unwrap();
        assert!(!b.extracted);
        assert_eq!(a.exe, b.exe);
    }

    #[cfg(unix)]
    #[test]
    fn exec_bit_kept() {
        use std::os::unix::fs::PermissionsExt;
        let t = Tmp::new();
        let a = ensure_unpacked(&good_zip(), "k", std::slice::from_ref(&t.0), EXE).unwrap();
        assert_ne!(
            fs::metadata(&a.exe).unwrap().permissions().mode() & 0o100,
            0
        );
    }

    #[test]
    fn complete_marker_without_exe_reextracts() {
        let t = Tmp::new();
        let roots = vec![t.0.clone()];
        let a = ensure_unpacked(&good_zip(), "k", &roots, EXE).unwrap();
        fs::remove_file(&a.exe).unwrap();
        let b = ensure_unpacked(&good_zip(), "k", &roots, EXE).unwrap();
        assert!(b.extracted);
        assert!(b.exe.is_file());
    }

    #[test]
    fn incomplete_dir_and_own_partial_are_cleaned() {
        let t = Tmp::new();
        let roots = vec![t.0.clone()];
        fs::create_dir_all(t.0.join("k")).unwrap(); // no marker
        fs::write(t.0.join("k").join("junk"), b"x").unwrap();
        let partial = t.0.join(format!("k.partial-{}", std::process::id()));
        fs::create_dir_all(&partial).unwrap();
        fs::write(partial.join("old"), b"x").unwrap();
        let a = ensure_unpacked(&good_zip(), "k", &roots, EXE).unwrap();
        assert!(a.extracted);
        assert!(!a.dir.join("junk").exists());
        assert!(!partial.exists());
    }

    #[test]
    fn stale_partials_removed_fresh_ones_kept() {
        let t = Tmp::new();
        let old = t.0.join("k.partial-1");
        let fresh = t.0.join("k.partial-2");
        fs::create_dir_all(&old).unwrap();
        fs::create_dir_all(&fresh).unwrap();
        let f = fs::File::open(&old).unwrap();
        f.set_modified(SystemTime::now() - Duration::from_secs(2 * 3600))
            .unwrap();
        ensure_unpacked(&good_zip(), "k", std::slice::from_ref(&t.0), EXE).unwrap();
        assert!(!old.exists());
        assert!(fresh.exists());
    }

    #[test]
    fn traversal_and_absolute_entries_rejected() {
        for bad in ["../evil.txt", "/abs/evil.txt"] {
            let t = Tmp::new();
            let root = t.0.join("cache");
            let z = make_zip(&[(EXE, b"e"), (bad, b"x")]);
            let err = ensure_unpacked(&z, "k", std::slice::from_ref(&root), EXE).unwrap_err();
            assert!(matches!(err, UnpackError::PathTraversal(_)), "{bad}: {err}");
            assert!(!t.0.join("evil.txt").exists());
            assert!(!root.join("k").exists());
            let leftovers: Vec<_> = fs::read_dir(&root).unwrap().collect();
            assert!(leftovers.is_empty(), "partial left behind for {bad}");
        }
    }

    #[test]
    fn unwritable_first_root_falls_back_to_second() {
        let t = Tmp::new();
        let blocker = t.0.join("file");
        fs::write(&blocker, b"not a dir").unwrap();
        let roots = vec![blocker.join("sub"), t.0.join("good")];
        let a = ensure_unpacked(&good_zip(), "k", &roots, EXE).unwrap();
        assert!(a.dir.starts_with(t.0.join("good")));
        // every root bad -> error naming a directory
        let err = ensure_unpacked(&good_zip(), "k", &[blocker.join("x")], EXE).unwrap_err();
        assert!(err.to_string().contains("cannot unpack engine to"));
    }

    #[test]
    fn race_loser_uses_the_winner() {
        let t = Tmp::new();
        // winner finished first
        let target = t.0.join("k");
        fs::create_dir_all(&target).unwrap();
        fs::write(target.join(EXE), b"winner").unwrap();
        fs::write(target.join(COMPLETE_MARKER), b"").unwrap();
        // loser's finished partial
        let partial = t.0.join("k.partial-99");
        extract_ok(&partial);
        let extracted = promote(&partial, &target, EXE).unwrap();
        assert!(!extracted);
        assert!(!partial.exists());
        assert_eq!(fs::read(target.join(EXE)).unwrap(), b"winner");
    }

    fn extract_ok(dest: &Path) {
        assert!(extract(&good_zip(), dest).is_ok());
    }

    #[test]
    fn cleanup_keeps_current_key_and_ignores_errors() {
        let t = Tmp::new();
        for d in ["keep", "old1", "old2.partial-5", "keep.partial-7"] {
            fs::create_dir_all(t.0.join(d)).unwrap();
        }
        fs::write(t.0.join("stray.txt"), b"x").unwrap();
        cleanup_siblings(&t.0, "keep");
        assert!(t.0.join("keep").exists());
        assert!(t.0.join("keep.partial-7").exists());
        assert!(!t.0.join("old1").exists());
        assert!(!t.0.join("old2.partial-5").exists());
        assert!(!t.0.join("stray.txt").exists());
        cleanup_siblings(&t.0.join("missing"), "keep"); // must not panic
    }
}
