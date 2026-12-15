//! The game root (where the engine looks for input/ and gamedata/) and what
//! is installed there.

use crate::sfo;
use crate::target::Target;
use crate::util::{file_size, sha256_file};
use serde_json::{json, Value};
use std::path::{Path, PathBuf};

#[derive(Clone, Debug)]
pub struct Paths {
    pub root: PathBuf,
    pub exe: PathBuf,
}

impl Paths {
    pub fn new(root: PathBuf, exe: Option<PathBuf>) -> Self {
        let root = std::fs::canonicalize(&root).map(strip_verbatim).unwrap_or(root);
        let exe = exe.unwrap_or_else(|| {
            let packaged = root.join("gt6.exe");
            if packaged.is_file() { packaged } else { root.join("build").join("gt6.exe") }
        });
        Paths { root, exe }
    }

    /// --root, else GT6_ROOT, else the first folder at or above the launcher
    /// that holds the game or its build (a source checkout or a player
    /// folder), else the launcher's own folder.
    pub fn discover(root: Option<PathBuf>, exe: Option<PathBuf>) -> Self {
        if let Some(r) = root.or_else(|| std::env::var_os("GT6_ROOT").filter(|v| !v.is_empty()).map(PathBuf::from)) {
            return Paths::new(r, exe);
        }
        let here = std::env::current_exe().ok().and_then(|e| e.parent().map(Path::to_path_buf)).unwrap_or_else(|| PathBuf::from("."));
        let found = here.ancestors().take(7).find(|d| {
            d.join("input").join("EMAIN.ELF").is_file()
                || d.join("build").join("gt6.exe").is_file()
                || d.join("gt6.exe").is_file()
                || (d.join("CMakeLists.txt").is_file() && d.join("launcher").is_dir())
        });
        Paths::new(found.map(Path::to_path_buf).unwrap_or(here), exe)
    }

    pub fn input(&self) -> PathBuf { self.root.join("input") }
    pub fn elf(&self) -> PathBuf { self.input().join("EMAIN.ELF") }
    pub fn pkg(&self) -> PathBuf { self.input().join("pkg") }
    pub fn sfo(&self) -> PathBuf { self.pkg().join("PARAM.SFO") }
    pub fn gtvol(&self) -> PathBuf { self.pkg().join("USRDIR").join("GT.VOL") }
    pub fn target_file(&self) -> PathBuf { self.input().join("target") }
    pub fn settings(&self) -> PathBuf { self.root.join("gt6_settings.toml") }
    pub fn logs(&self) -> PathBuf { self.root.join("logs") }
    pub fn shadercache(&self) -> PathBuf { self.root.join("shadercache") }
    pub fn gamedata(&self) -> PathBuf { self.root.join("gamedata") }
}

/// `\\?\C:\x` -> `C:\x`, so paths shown to the player and handed to the
/// engine look normal.
fn strip_verbatim(p: PathBuf) -> PathBuf {
    let s = p.to_string_lossy();
    match s.strip_prefix(r"\\?\") {
        Some(rest) if !rest.starts_with("UNC\\") => PathBuf::from(rest),
        _ => p,
    }
}

/// What is in place. deep also hashes the ELF (22 MB).
pub fn installed_state(paths: &Paths, t: &Target, deep: bool) -> Value {
    let mut elf_ok = file_size(&paths.elf()) == Some(t.elf_bytes);
    if elf_ok && deep {
        elf_ok = sha256_file(&paths.elf()).map(|h| h == t.elf_sha256).unwrap_or(false);
    }
    let sfo_ok = sfo::read(&paths.sfo()).map(|s| s.get("TITLE_ID") == Some(&t.title_id)).unwrap_or(false);
    let vol_ok = file_size(&paths.gtvol()) == Some(t.gtvol_bytes);
    let item = |id: &str, label: &str, ok: bool, bad: &str| json!({"id": id, "label": label, "ok": ok, "detail": if ok { "In place" } else { bad }});
    json!({
        "ready": elf_ok && sfo_ok && vol_ok,
        "items": [
            item("elf", "Executable", elf_ok, "Missing or does not match"),
            item("sfo", "Game information", sfo_ok, "Missing"),
            item("volume", "Game data", vol_ok, "Missing or incomplete"),
        ]
    })
}
