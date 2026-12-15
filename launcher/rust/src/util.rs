//! Small helpers: hashing, sizes, volumes, hidden child processes.

use sha2::{Digest, Sha256};
use std::fs::File;
use std::io::{self, Read};
use std::os::windows::process::CommandExt;
use std::path::{Component, Path, PathBuf, Prefix};
use std::process::Command;

/// CREATE_NO_WINDOW: helper processes (PowerShell, RPCS3) get no console.
pub const CREATE_NO_WINDOW: u32 = 0x0800_0000;

pub fn hidden(cmd: &mut Command) -> &mut Command {
    cmd.creation_flags(CREATE_NO_WINDOW)
}

pub fn hex(bytes: &[u8]) -> String {
    bytes.iter().map(|b| format!("{b:02x}")).collect()
}

pub fn sha256_file(path: &Path) -> io::Result<String> {
    let mut f = File::open(path)?;
    let mut h = Sha256::new();
    let mut buf = vec![0u8; 4 << 20];
    loop {
        let n = f.read(&mut buf)?;
        if n == 0 {
            break;
        }
        h.update(&buf[..n]);
    }
    Ok(hex(&h.finalize()))
}

pub fn file_size(path: &Path) -> Option<u64> {
    std::fs::metadata(path).ok().filter(|m| m.is_file()).map(|m| m.len())
}

pub fn local_app_dir() -> PathBuf {
    let base = std::env::var_os("LOCALAPPDATA")
        .map(PathBuf::from)
        .or_else(|| std::env::var_os("USERPROFILE").map(|h| PathBuf::from(h).join("AppData").join("Local")))
        .unwrap_or_else(|| PathBuf::from("."));
    base.join("ProjectSlipstream")
}

pub fn human_bytes(n: f64) -> String {
    const UNITS: [&str; 5] = ["B", "KB", "MB", "GB", "TB"];
    let (mut n, mut i) = (n, 0);
    while n.abs() >= 1024.0 && i < UNITS.len() - 1 {
        n /= 1024.0;
        i += 1;
    }
    if i == 0 {
        format!("{} B", n as i64)
    } else {
        format!("{n:.1} {}", UNITS[i])
    }
}

/// The drive (or UNC share) a path lives on, lower-cased.
fn volume_of(p: &Path) -> Option<String> {
    let c = std::fs::canonicalize(p).ok()?;
    match c.components().next()? {
        Component::Prefix(pre) => Some(match pre.kind() {
            Prefix::VerbatimDisk(d) | Prefix::Disk(d) => (d as char).to_ascii_lowercase().to_string(),
            Prefix::VerbatimUNC(s, sh) | Prefix::UNC(s, sh) => {
                format!("{}\\{}", s.to_string_lossy(), sh.to_string_lossy()).to_lowercase()
            }
            other => format!("{other:?}").to_lowercase(),
        }),
        _ => Some(String::new()),
    }
}

pub fn same_volume(a: &Path, b: &Path) -> bool {
    matches!((volume_of(a), volume_of(b)), (Some(x), Some(y)) if x == y)
}

/// Free bytes for the caller on the volume holding `p` (an existing folder).
pub fn free_bytes(p: &Path) -> u64 {
    use std::os::windows::ffi::OsStrExt;
    use windows_sys::Win32::Storage::FileSystem::GetDiskFreeSpaceExW;
    let wide: Vec<u16> = p.as_os_str().encode_wide().chain(Some(0)).collect();
    let mut free: u64 = 0;
    // SAFETY: a NUL-terminated wide string and a valid out pointer; the
    // other two outputs are optional.
    let ok = unsafe { GetDiskFreeSpaceExW(wide.as_ptr(), &mut free, std::ptr::null_mut(), std::ptr::null_mut()) };
    if ok != 0 {
        free
    } else {
        0
    }
}

/// A path as the player typed or pasted it: trimmed, outer quotes removed.
pub fn clean_path(s: &str) -> PathBuf {
    PathBuf::from(s.trim().trim_matches('"'))
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn sizes_read_like_the_python_launcher() {
        assert_eq!(human_bytes(512.0), "512 B");
        assert_eq!(human_bytes(4096.0), "4.0 KB");
        assert_eq!(human_bytes(15_407_310_848.0), "14.3 GB");
    }

    #[test]
    fn pasted_paths_lose_their_quotes() {
        assert_eq!(clean_path("  \"C:\\Games\\disc.iso\" "), PathBuf::from("C:\\Games\\disc.iso"));
    }
}
