fn main() {
    #[cfg(feature = "embedded-engine")]
    embed_engine();
    tauri_build::build();
}

/// `embedded-engine`: hash the engine zip named by `OCTAPRO_ENGINE_ZIP` and hand its path and
/// the cache key (`<version>-<sha256[:16]>`) to `include_bytes!` / the extraction code.
#[cfg(feature = "embedded-engine")]
fn embed_engine() {
    use sha2::{Digest, Sha256};
    println!("cargo:rerun-if-env-changed=OCTAPRO_ENGINE_ZIP");
    let path = std::env::var("OCTAPRO_ENGINE_ZIP")
        .expect("feature embedded-engine needs OCTAPRO_ENGINE_ZIP (see app/ci/pack_engine.py)");
    let path =
        std::fs::canonicalize(&path).unwrap_or_else(|e| panic!("OCTAPRO_ENGINE_ZIP {path}: {e}"));
    println!("cargo:rerun-if-changed={}", path.display());
    let bytes = std::fs::read(&path).expect("read OCTAPRO_ENGINE_ZIP");
    assert!(!bytes.is_empty(), "OCTAPRO_ENGINE_ZIP is empty");
    let hex: String = Sha256::digest(&bytes)
        .iter()
        .map(|b| format!("{b:02x}"))
        .collect();
    let version = std::env::var("CARGO_PKG_VERSION").expect("CARGO_PKG_VERSION");
    println!("cargo:rustc-env=OCTAPRO_ENGINE_ZIP_PATH={}", path.display());
    println!(
        "cargo:rustc-env=OCTAPRO_ENGINE_KEY={version}-{}",
        &hex[..16]
    );
}
