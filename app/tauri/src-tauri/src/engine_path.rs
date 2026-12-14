//! Which engine executable to start, and where it comes from.
//!
//! Order: `OCTAPRO_ENGINE` > embedded zip (only in `embedded-engine` builds, extracted to the
//! per-user cache; the resource dir is then ignored so a stray `engine/` folder cannot mask a
//! broken embedded path) > `<resource_dir>/engine/` > `<exe_dir>/engine/`.

use std::ffi::OsString;
use std::path::{Path, PathBuf};

use engine_client::process::{resolve_engine_path, ENGINE_ENV};
use engine_client::unpack::{ensure_unpacked, Unpacked};

#[cfg(feature = "embedded-engine")]
pub const CACHE_ENV: &str = "OCTAPRO_ENGINE_CACHE";

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Source {
    Env,
    Embedded,
    Resource,
    Default,
}

impl Source {
    pub fn as_str(self) -> &'static str {
        match self {
            Source::Env => "env",
            Source::Embedded => "embedded",
            Source::Resource => "resource",
            Source::Default => "default",
        }
    }
}

/// The compiled-in engine zip with its cache key and candidate cache roots.
pub struct Embedded<'a> {
    pub zip: &'a [u8],
    pub key: &'a str,
    pub roots: Vec<PathBuf>,
}

pub fn exe_name() -> &'static str {
    if cfg!(windows) {
        "octapro-engine.exe"
    } else {
        "octapro-engine"
    }
}

#[cfg(feature = "embedded-engine")]
static ENGINE_ZIP: &[u8] = include_bytes!(env!("OCTAPRO_ENGINE_ZIP_PATH"));

/// The payload of this build (`None` without the `embedded-engine` feature).
#[cfg(feature = "embedded-engine")]
pub fn embedded() -> Option<Embedded<'static>> {
    Some(Embedded {
        zip: ENGINE_ZIP,
        key: env!("OCTAPRO_ENGINE_KEY"),
        roots: engine_client::unpack::cache_root(
            std::env::var_os(CACHE_ENV),
            std::env::var_os("LOCALAPPDATA"),
            &std::env::temp_dir(),
        ),
    })
}

#[cfg(not(feature = "embedded-engine"))]
pub fn embedded() -> Option<Embedded<'static>> {
    None
}

pub type Resolved = (PathBuf, Source, Option<Unpacked>);

pub fn resolve(
    env: Option<OsString>,
    resource_dir: Option<PathBuf>,
    embedded: Option<&Embedded>,
) -> Result<Resolved, String> {
    if let Some(v) = env.filter(|v| !v.is_empty()) {
        return Ok((PathBuf::from(v), Source::Env, None));
    }
    if let Some(e) = embedded {
        let u = ensure_unpacked(e.zip, e.key, &e.roots, exe_name()).map_err(|e| e.to_string())?;
        return Ok((u.exe.clone(), Source::Embedded, Some(u)));
    }
    if let Some(res) = resource_dir {
        let p = res.join("engine").join(exe_name());
        if p.exists() {
            return Ok((p, Source::Resource, None));
        }
    }
    let exe_dir = std::env::current_exe()
        .ok()
        .and_then(|p| p.parent().map(Path::to_path_buf))
        .unwrap_or_default();
    Ok((resolve_engine_path(None, &exe_dir), Source::Default, None))
}

/// `resolve` with the real environment.
pub fn resolve_for_app(resource_dir: Option<PathBuf>) -> Result<Resolved, String> {
    resolve(
        std::env::var_os(ENGINE_ENV),
        resource_dir,
        embedded().as_ref(),
    )
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::io::{Cursor, Write};

    fn zip_with_engine() -> Vec<u8> {
        let mut buf = Vec::new();
        {
            let mut w = zip::ZipWriter::new(Cursor::new(&mut buf));
            let o = zip::write::SimpleFileOptions::default();
            w.start_file(exe_name(), o).unwrap();
            w.write_all(b"engine").unwrap();
            w.finish().unwrap();
        }
        buf
    }

    fn tmp(tag: &str) -> PathBuf {
        let p = std::env::temp_dir().join(format!("octapro-ep-{tag}-{}", std::process::id()));
        let _ = std::fs::remove_dir_all(&p);
        std::fs::create_dir_all(&p).unwrap();
        p
    }

    fn resource_dir_with_engine(base: &Path) -> PathBuf {
        let res = base.join("res");
        std::fs::create_dir_all(res.join("engine")).unwrap();
        std::fs::write(res.join("engine").join(exe_name()), b"r").unwrap();
        res
    }

    #[test]
    fn env_wins_over_everything() {
        let base = tmp("env");
        let zip = zip_with_engine();
        let emb = Embedded {
            zip: &zip,
            key: "k",
            roots: vec![base.join("c")],
        };
        let (p, s, u) = resolve(
            Some("/x/engine".into()),
            Some(resource_dir_with_engine(&base)),
            Some(&emb),
        )
        .unwrap();
        assert_eq!((p, s), (PathBuf::from("/x/engine"), Source::Env));
        assert!(u.is_none());
        assert!(!base.join("c").exists(), "must not extract when env is set");
        let _ = std::fs::remove_dir_all(base);
    }

    #[test]
    fn embedded_ignores_resource_dir() {
        let base = tmp("emb");
        let zip = zip_with_engine();
        let emb = Embedded {
            zip: &zip,
            key: "k",
            roots: vec![base.join("c")],
        };
        let (p, s, u) = resolve(None, Some(resource_dir_with_engine(&base)), Some(&emb)).unwrap();
        assert_eq!(s, Source::Embedded);
        assert!(p.starts_with(base.join("c")));
        assert!(u.unwrap().extracted);
        let _ = std::fs::remove_dir_all(base);
    }

    #[test]
    fn embedded_extraction_error_is_reported() {
        let base = tmp("err");
        let blocker = base.join("f");
        std::fs::write(&blocker, b"x").unwrap();
        let zip = zip_with_engine();
        let emb = Embedded {
            zip: &zip,
            key: "k",
            roots: vec![blocker.join("sub")],
        };
        let err = resolve(None, None, Some(&emb)).unwrap_err();
        assert!(err.contains("cannot unpack engine to"), "{err}");
        let _ = std::fs::remove_dir_all(base);
    }

    #[test]
    fn without_embedded_resource_beats_default() {
        let base = tmp("res");
        let res = resource_dir_with_engine(&base);
        let (p, s, _) = resolve(None, Some(res.clone()), None).unwrap();
        assert_eq!(s, Source::Resource);
        assert_eq!(p, res.join("engine").join(exe_name()));
        let (_, s, _) = resolve(None, Some(base.join("nothing")), None).unwrap();
        assert_eq!(s, Source::Default);
        let (_, s, _) = resolve(Some("".into()), None, None).unwrap();
        assert_eq!(s, Source::Default);
        let _ = std::fs::remove_dir_all(base);
    }

    #[test]
    fn source_names() {
        let names: Vec<_> = [
            Source::Env,
            Source::Embedded,
            Source::Resource,
            Source::Default,
        ]
        .iter()
        .map(|s| s.as_str())
        .collect();
        assert_eq!(names, ["env", "embedded", "resource", "default"]);
    }
}
