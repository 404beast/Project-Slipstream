//! Finding and checking the player's disc copy, and opening .iso images
//! read-only with Windows' own Mount-DiskImage.

use crate::sfo;
use crate::target::Target;
use crate::util::{file_size, hidden, human_bytes, sha256_file};
use serde_json::{json, Value};
use std::path::{Path, PathBuf};
use std::process::{Command, Output};

fn powershell(script: &str, iso: &Path) -> std::io::Result<Output> {
    let mut c = Command::new("powershell");
    c.args(["-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-Command", script])
        .env("SLIPSTREAM_ISO", iso); // the path never goes into the script text
    hidden(&mut c).output()
}

/// Returns (drive root, mounted_by_us).
pub fn mount_iso(iso: &Path) -> Result<(PathBuf, bool), String> {
    let script = "$ErrorActionPreference='Stop';\
        $img = Get-DiskImage -ImagePath $env:SLIPSTREAM_ISO;\
        $ours = $false;\
        if (-not $img.Attached) { $img = Mount-DiskImage -ImagePath $env:SLIPSTREAM_ISO -Access ReadOnly -StorageType ISO -PassThru; $ours = $true };\
        $letter = $null;\
        for ($i = 0; $i -lt 20 -and -not $letter; $i++) { $letter = ($img | Get-Volume).DriveLetter; if (-not $letter) { Start-Sleep -Milliseconds 250 } };\
        Write-Output \"$letter|$ours\"";
    let out = powershell(script, iso).map_err(|e| format!("Windows could not open the disc image ({e})."))?;
    let stdout = String::from_utf8_lossy(&out.stdout);
    let last = stdout.lines().map(str::trim).filter(|l| !l.is_empty()).last().unwrap_or("");
    match last.split_once('|') {
        Some((letter, ours)) if out.status.success() && !letter.trim().is_empty() => {
            Ok((PathBuf::from(format!("{}:\\", letter.trim())), ours.trim().eq_ignore_ascii_case("true")))
        }
        _ => {
            let err = String::from_utf8_lossy(&out.stderr);
            let detail = err.lines().chain(stdout.lines()).map(str::trim).find(|l| !l.is_empty()).unwrap_or("");
            Err(format!("Windows could not open the disc image. {detail} Extract it with 7-Zip and choose the folder instead."))
        }
    }
}

pub fn dismount_iso(iso: &Path) {
    let _ = powershell("Dismount-DiskImage -ImagePath $env:SLIPSTREAM_ISO | Out-Null", iso);
}

pub fn is_iso(p: &Path) -> bool {
    p.is_file() && p.extension().is_some_and(|e| e.eq_ignore_ascii_case("iso"))
}

/// The folder holding PARAM.SFO and USRDIR: PS3_GAME itself, the dump root
/// above it, or one folder further down.
pub fn find_ps3_game(folder: &Path) -> Option<PathBuf> {
    let mut candidates = vec![folder.to_path_buf(), folder.join("PS3_GAME")];
    if let Ok(rd) = std::fs::read_dir(folder) {
        let mut subs: Vec<PathBuf> = rd.flatten().map(|e| e.path()).filter(|p| p.is_dir()).collect();
        subs.sort();
        candidates.extend(subs.into_iter().map(|s| s.join("PS3_GAME")));
    }
    candidates.into_iter().find(|c| c.join("PARAM.SFO").is_file() && c.join("USRDIR").is_dir())
}

pub fn find_decrypted_elf(usrdir: &Path) -> Option<PathBuf> {
    ["EMAIN.ELF", "EMAIN.elf", "emain.elf"].iter().map(|n| usrdir.join(n)).find(|p| p.is_file())
}

fn matches(path: &Path, bytes: u64, sha: &str) -> bool {
    file_size(path) == Some(bytes) && sha256_file(path).map(|h| h == sha).unwrap_or(false)
}

fn check(id: &str, label: &str, ok: bool, detail: impl Into<String>) -> Value {
    json!({"id": id, "label": label, "ok": ok, "detail": detail.into()})
}

/// Checks one PS3_GAME folder against the target. Hashes only the small
/// files (SELF and ELF), never GT.VOL.
pub fn inspect_game_dir(game: &Path, t: &Target) -> Value {
    let mut checks = Vec::new();
    let mut report = json!({"game_dir": game.display().to_string(), "ok": false, "needs_executable": true});

    let sfo = match sfo::read(&game.join("PARAM.SFO")) {
        Ok(s) => s,
        Err(e) => {
            checks.push(check("sfo", "Game information", false, format!("PARAM.SFO could not be read ({e}).")));
            report["checks"] = Value::Array(checks);
            return report;
        }
    };
    let get = |k: &str| sfo.get(k).cloned().unwrap_or_default();
    let (title_id, version, app_ver) = (get("TITLE_ID"), get("VERSION"), get("APP_VER"));
    report["title_id"] = json!(title_id);
    report["title"] = json!(get("TITLE"));
    report["version"] = json!(version);
    report["app_ver"] = json!(app_ver);

    let id_ok = title_id == t.title_id;
    checks.push(check("title", "Game and region", id_ok, if id_ok {
        format!("{title_id} ({} disc)", t.region)
    } else {
        format!("This copy is {}. Only the {} disc, {}, is supported.",
                if title_id.is_empty() { "unknown" } else { &title_id }, t.region, t.title_id)
    }));
    let ver_ok = app_ver.is_empty() || app_ver == t.app_ver;
    checks.push(check("version", "Disc version", ver_ok, if ver_ok {
        format!("Version {}", if app_ver.is_empty() { &version } else { &app_ver })
    } else {
        format!("Version {app_ver}; only {} is supported.", t.app_ver)
    }));

    let usrdir = game.join("USRDIR");
    let vol = usrdir.join("GT.VOL");
    report["gtvol_path"] = json!(vol.display().to_string());
    let vol_size = file_size(&vol);
    let vol_ok = vol_size == Some(t.gtvol_bytes);
    checks.push(check("volume", "Game data (GT.VOL)", vol_ok, match vol_size {
        _ if vol_ok => human_bytes(t.gtvol_bytes as f64),
        None => "GT.VOL is missing from USRDIR.".into(),
        Some(n) => format!("GT.VOL is {n} bytes; the disc's is {}. The copy is incomplete or damaged.", t.gtvol_bytes),
    }));

    let selfp = usrdir.join("EMAIN.SELF");
    let self_ok = selfp.is_file() && matches(&selfp, t.self_bytes, &t.self_sha256);
    report["self_path"] = json!(if selfp.is_file() { selfp.display().to_string() } else { String::new() });
    checks.push(check("self", "Game executable", self_ok, if self_ok {
        "Matches the retail disc"
    } else if selfp.is_file() {
        "EMAIN.SELF does not match the retail disc. The dump may be damaged or encrypted."
    } else {
        "EMAIN.SELF is missing from USRDIR."
    }));

    let elf = find_decrypted_elf(&usrdir).filter(|e| matches(e, t.elf_bytes, &t.elf_sha256));
    report["elf_path"] = json!(elf.as_ref().map(|e| e.display().to_string()).unwrap_or_default());
    report["needs_executable"] = json!(elf.is_none());
    checks.push(json!({
        "id": "decrypted", "label": "Decrypted executable", "ok": true, "optional": true, "found": elf.is_some(),
        "detail": if elf.is_some() { "Found beside the disc files" } else { "Not found. You will be asked for it, or for RPCS3 to make it, next." }
    }));

    report["ok"] = json!(id_ok && ver_ok && vol_ok && self_ok);
    report["checks"] = Value::Array(checks);
    report
}

pub fn check_elf(path: &Path, t: &Target) -> (bool, String) {
    if !path.is_file() {
        return (false, "That file does not exist.".into());
    }
    if matches(path, t.elf_bytes, &t.elf_sha256) {
        return (true, "Matches the expected decrypted executable".into());
    }
    let mut head = [0u8; 4];
    let is_self = std::fs::File::open(path)
        .and_then(|mut f| std::io::Read::read_exact(&mut f, &mut head))
        .is_ok()
        && &head == b"SCE\0";
    if is_self {
        (false, "That is the encrypted EMAIN.SELF. Choose the decrypted EMAIN.ELF, or let RPCS3 decrypt it.".into())
    } else {
        (false, format!("This executable does not match the {} {} disc executable.", t.title_id, t.app_ver))
    }
}

pub fn check_rpcs3(path: &Path) -> (bool, String) {
    let named = path.file_name().is_some_and(|n| n.eq_ignore_ascii_case("rpcs3.exe"));
    if path.is_file() && named {
        (true, "RPCS3 will decrypt a temporary copy of EMAIN.SELF".into())
    } else {
        (false, "Choose rpcs3.exe from your RPCS3 folder.".into())
    }
}
