//! The decryption tool setup fetches for the player: the official RPCS3
//! build pinned in config/slipstream-player.json (shared with the GT5
//! launcher). RPCS3 holds the PS3 keys; none are in this launcher. It is
//! downloaded over HTTPS, its SHA-256 is checked before anything in it runs,
//! and setup deletes it once the executable is decrypted.
//!
//! SLIPSTREAM_RPCS3_ARCHIVE=<file> uses a local copy of that same archive
//! instead of downloading it (the SHA-256 still has to match).

use serde_json::Value;
use std::path::PathBuf;

const PINS: &str = include_str!("../../../config/slipstream-player.json");

#[derive(Clone)]
pub struct Pinned {
    pub url: String,
    pub sha256: String,
    pub bytes: u64,
}

#[derive(Clone)]
pub struct Tools {
    pub rpcs3: Pinned,
    /// 7-Zip's own extractor, only for Windows versions whose tar cannot
    /// read .7z files.
    pub sevenzip: Pinned,
    pub archive: Option<PathBuf>,
}

impl Tools {
    pub fn pinned() -> Tools {
        let v: Value = serde_json::from_str(PINS).expect("slipstream-player.json is valid JSON");
        let pin = |name: &str| Pinned {
            url: v[format!("{name}_url")].as_str().unwrap_or_default().into(),
            sha256: v[format!("{name}_sha256")].as_str().unwrap_or_default().into(),
            bytes: v[format!("{name}_bytes")].as_u64().unwrap_or_default(),
        };
        Tools {
            rpcs3: pin("rpcs3"),
            sevenzip: pin("sevenzip"),
            archive: std::env::var_os("SLIPSTREAM_RPCS3_ARCHIVE").filter(|v| !v.is_empty()).map(PathBuf::from),
        }
    }
}

/// A program that comes with Windows, by full path so nothing else named
/// curl or tar on PATH is run.
pub fn system_tool(name: &str) -> PathBuf {
    let root = std::env::var_os("SystemRoot").map(PathBuf::from).unwrap_or_else(|| PathBuf::from(r"C:\Windows"));
    root.join("System32").join(name)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn pins_are_complete_and_official() {
        let t = Tools::pinned();
        assert!(t.rpcs3.url.starts_with("https://github.com/RPCS3/rpcs3-binaries-win/releases/download/"));
        assert!(t.sevenzip.url.starts_with("https://github.com/ip7z/7zip/releases/download/"));
        for p in [&t.rpcs3, &t.sevenzip] {
            assert!(p.sha256.len() == 64 && p.bytes > 0);
        }
    }
}
