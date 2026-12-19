//! First-time setup, run on its own thread. Puts what the engine reads in
//! place under the game root:
//!     input/EMAIN.ELF            decrypted executable (SHA-256 checked)
//!     input/pkg/PARAM.SFO
//!     input/pkg/USRDIR/GT.VOL    hard link when possible, else a copy
//!     input/target               the title ID
//! Anything wrong with the disc copy is refused before a file is written.
//! The decrypted executable comes from the player, or setup makes it with a
//! temporary download of the official RPCS3 (see fetch.rs).

use crate::disc::{check_elf, check_rpcs3, dismount_iso, find_ps3_game, inspect_game_dir, is_iso, mount_iso};
use crate::fetch::{system_tool, Pinned, Tools};
use crate::paths::{installed_state, Paths};
use crate::target::Target;
use crate::util::{file_size, free_bytes, hidden, human_bytes, same_volume, sha256_file};
use serde_json::{json, Value};
use std::fs::{self, File};
use std::io::{Read, Write};
use std::path::{Path, PathBuf};
use std::process::{Command, ExitStatus};
use std::sync::atomic::{AtomicBool, Ordering};
use std::sync::{Arc, Mutex};
use std::time::{Duration, Instant};

const STEPS: [(&str, &str); 4] = [
    ("check", "Checking your game copy"),
    ("executable", "Preparing the game executable"),
    ("data", "Placing the game data"),
    ("finish", "Finishing up"),
];

#[derive(Clone, Copy, PartialEq, Eq)]
pub enum Mode {
    Auto,
    Link,
    Copy,
}

impl Mode {
    pub fn parse(s: &str) -> Mode {
        match s {
            "link" => Mode::Link,
            "copy" => Mode::Copy,
            _ => Mode::Auto,
        }
    }
}

/// Where the decrypted executable comes from when there is none beside the
/// disc files.
#[derive(Clone)]
pub enum Executable {
    /// Nothing chosen: only an ELF already in place will do.
    None,
    Elf(PathBuf),
    /// The player's own rpcs3.exe.
    Rpcs3(PathBuf),
    /// Download RPCS3, decrypt, delete it again.
    Fetch(Tools),
}

/// Windows' exit code for a program whose DLLs are missing.
const STATUS_DLL_NOT_FOUND: i32 = 0xC000_0135_u32 as i32;

fn matches_pin(file: &Path, pin: &Pinned) -> bool {
    file_size(file) == Some(pin.bytes) && sha256_file(file).is_ok_and(|h| h == pin.sha256)
}

enum Stop {
    Cancelled,
    Failed(String),
}

impl From<String> for Stop {
    fn from(s: String) -> Self {
        Stop::Failed(s)
    }
}
impl From<&str> for Stop {
    fn from(s: &str) -> Self {
        Stop::Failed(s.into())
    }
}
impl From<std::io::Error> for Stop {
    fn from(e: std::io::Error) -> Self {
        Stop::Failed(e.to_string())
    }
}

struct Step {
    id: &'static str,
    label: &'static str,
    status: &'static str,
    detail: String,
}

struct State {
    running: bool,
    done: bool,
    error: String,
    cancelled: bool,
    steps: Vec<Step>,
    progress: f64,
    bytes_done: u64,
    bytes_total: u64,
    rate: f64,
    log: Vec<(f64, String)>,
}

pub struct SetupJob {
    paths: Paths,
    target: Target,
    source: PathBuf,
    executable: Executable,
    mode: Mode,
    pub cancel: AtomicBool,
    started: Instant,
    state: Mutex<State>,
}

impl SetupJob {
    pub fn start(paths: Paths, target: Target, source: PathBuf, executable: Executable, mode: Mode) -> Arc<SetupJob> {
        let job = Arc::new(SetupJob {
            paths,
            target,
            source,
            executable,
            mode,
            cancel: AtomicBool::new(false),
            started: Instant::now(),
            state: Mutex::new(State {
                running: true,
                done: false,
                error: String::new(),
                cancelled: false,
                steps: STEPS.iter().map(|(id, label)| Step { id, label, status: "pending", detail: String::new() }).collect(),
                progress: 0.0,
                bytes_done: 0,
                bytes_total: 0,
                rate: 0.0,
                log: Vec::new(),
            }),
        });
        let worker = job.clone();
        std::thread::spawn(move || worker.run());
        job
    }

    fn st(&self) -> std::sync::MutexGuard<'_, State> {
        self.state.lock().unwrap_or_else(|e| e.into_inner())
    }

    pub fn running(&self) -> bool {
        self.st().running
    }

    pub fn snapshot(&self) -> Value {
        let s = self.st();
        json!({
            "running": s.running, "done": s.done, "error": s.error, "cancelled": s.cancelled,
            "steps": s.steps.iter().map(|x| json!({"id": x.id, "label": x.label, "status": x.status, "detail": x.detail})).collect::<Vec<_>>(),
            "progress": s.progress, "bytes_done": s.bytes_done, "bytes_total": s.bytes_total, "rate": s.rate,
            "eta": if s.rate > 0.0 { json!((s.bytes_total.saturating_sub(s.bytes_done)) as f64 / s.rate) } else { Value::Null },
            "log": s.log.iter().map(|(t, m)| json!({"t": (t * 10.0).round() / 10.0, "msg": m})).collect::<Vec<_>>(),
        })
    }

    /// Waits for the job to end (tests).
    #[cfg(test)]
    pub fn wait(&self) -> Value {
        let t0 = Instant::now();
        while self.running() && t0.elapsed() < Duration::from_secs(60) {
            std::thread::sleep(Duration::from_millis(10));
        }
        self.snapshot()
    }

    fn log(&self, msg: impl Into<String>) {
        let t = self.started.elapsed().as_secs_f64();
        self.st().log.push((t, msg.into()));
    }

    fn step(&self, id: &str, status: &'static str, detail: &str) {
        {
            let mut s = self.st();
            if let Some(x) = s.steps.iter_mut().find(|x| x.id == id) {
                x.status = status;
                if !detail.is_empty() {
                    x.detail = detail.to_string();
                }
            }
        }
        if !detail.is_empty() {
            self.log(detail);
        }
    }

    fn progress(&self, done: u64, total: u64, rate: f64) {
        let mut s = self.st();
        s.bytes_done = done;
        s.bytes_total = total;
        s.rate = rate;
        s.progress = if total > 0 { done as f64 / total as f64 } else { 0.0 };
    }

    fn check_cancel(&self) -> Result<(), Stop> {
        if self.cancel.load(Ordering::Relaxed) { Err(Stop::Cancelled) } else { Ok(()) }
    }

    fn run(self: Arc<Self>) {
        let mut current = "check";
        let mut mounted = false;
        let result = (|| -> Result<(), Stop> {
            let (game, ours, from_iso) = self.open_source()?;
            mounted = ours;
            let report = inspect_game_dir(&game, &self.target);
            if let Some(bad) = report["checks"].as_array().into_iter().flatten().find(|c| c["ok"] == json!(false)) {
                return Err(bad["detail"].as_str().unwrap_or("The disc copy did not pass its checks.").into());
            }
            let ver = report["app_ver"].as_str().filter(|v| !v.is_empty()).or(report["version"].as_str()).unwrap_or("");
            self.step("check", "done", &format!("{} version {ver}: all checks passed", report["title_id"].as_str().unwrap_or("")));
            self.check_cancel()?;

            current = "executable";
            self.step("executable", "active", "");
            self.prepare_executable(&game, &report)?;
            self.check_cancel()?;

            current = "data";
            self.step("data", "active", "");
            self.place_data(&game, from_iso)?;

            current = "finish";
            self.step("finish", "active", "");
            fs::write(self.paths.target_file(), format!("{}\n", self.target.title_id))?;
            fs::create_dir_all(self.paths.gamedata())?;
            let state = installed_state(&self.paths, &self.target, true);
            if state["ready"] != json!(true) {
                let bad: Vec<&str> = state["items"].as_array().into_iter().flatten()
                    .filter(|i| i["ok"] == json!(false)).filter_map(|i| i["label"].as_str()).collect();
                return Err(format!("The files were placed but a final check failed: {}.", bad.join(", ")).into());
            }
            self.step("finish", "done", "Setup complete");
            Ok(())
        })();
        match result {
            Ok(()) => {
                let mut s = self.st();
                s.done = true;
                s.progress = 1.0;
            }
            Err(Stop::Cancelled) => {
                self.step(current, "failed", "Cancelled");
                self.st().cancelled = true;
            }
            Err(Stop::Failed(msg)) => {
                self.step(current, "failed", &msg);
                self.st().error = msg;
            }
        }
        if mounted {
            dismount_iso(&self.source);
            self.log("Disc image closed");
        }
        self.st().running = false;
    }

    fn open_source(&self) -> Result<(PathBuf, bool, bool), Stop> {
        self.step("check", "active", "");
        let src = &self.source;
        if is_iso(src) {
            self.log("Opening the disc image");
            let (drive, ours) = mount_iso(src)?;
            return match find_ps3_game(&drive) {
                Some(game) => Ok((game, ours, true)),
                None => {
                    if ours {
                        dismount_iso(src);
                    }
                    Err("The disc image has no PS3_GAME folder. Is it a PS3 disc?".into())
                }
            };
        }
        if !src.is_dir() {
            return Err("Choose your disc image (.iso) or the folder you extracted it to.".into());
        }
        let game = find_ps3_game(src).ok_or("No PS3_GAME folder (with PARAM.SFO and USRDIR) was found in that folder.")?;
        Ok((game, false, false))
    }

    fn install_elf(&self, from: &Path) -> Result<(), Stop> {
        let dest = self.paths.elf();
        if fs::canonicalize(from).ok() != fs::canonicalize(&dest).ok() || !dest.exists() {
            let part = dest.with_file_name("EMAIN.ELF.part");
            fs::copy(from, &part)?;
            fs::rename(&part, &dest)?;
        }
        Ok(())
    }

    fn prepare_executable(&self, game: &Path, report: &Value) -> Result<(), Stop> {
        let dest = self.paths.elf();
        fs::create_dir_all(self.paths.input())?;
        let mut candidates: Vec<(&str, PathBuf)> = Vec::new();
        if let Executable::Elf(e) = &self.executable {
            candidates.push(("the file you chose", e.clone()));
        }
        if let Some(p) = report["elf_path"].as_str().filter(|p| !p.is_empty()) {
            candidates.push(("beside the disc files", PathBuf::from(p)));
        }
        if dest.is_file() {
            candidates.push(("the existing setup", dest.clone()));
        }
        for (place, path) in candidates {
            let (ok, detail) = check_elf(&path, &self.target);
            if ok {
                self.install_elf(&path)?;
                self.step("executable", "done", &format!("Decrypted executable from {place}"));
                return Ok(());
            }
            if place == "the file you chose" {
                return Err(detail.into());
            }
        }
        let tmp = std::env::temp_dir().join(format!("slipstream-decrypt-{}-{}", std::process::id(), self.started.elapsed().as_nanos()));
        let (result, detail) = match &self.executable {
            Executable::Rpcs3(exe) => {
                let (ok, detail) = check_rpcs3(exe);
                if !ok {
                    return Err(detail.into());
                }
                fs::create_dir_all(&tmp)?;
                (self.decrypt_in(&tmp, game, exe, false), "Decrypted with your RPCS3")
            }
            Executable::Fetch(tools) => {
                fs::create_dir_all(&tmp)?;
                let r = self.fetch_rpcs3(&tmp, tools).and_then(|exe| self.decrypt_in(&tmp, game, &exe, true));
                (r, "Decrypted; the temporary RPCS3 was deleted")
            }
            _ => return Err("A decrypted EMAIN.ELF is needed. Let setup make it, or choose your own.".into()),
        };
        let removed = fs::remove_dir_all(&tmp); // our own temporary folder
        result?;
        if removed.is_err() {
            self.log(format!("Could not delete the temporary folder {}; you can delete it yourself", tmp.display()));
            self.step("executable", "done", "Decrypted");
        } else {
            self.step("executable", "done", detail);
        }
        Ok(())
    }

    /// Runs a helper with its output in logs/<name>.out and .err. Cancelling
    /// setup, or running past the limit, stops it. tick runs while it works.
    fn run_tool(&self, cmd: &mut Command, name: &str, limit: Duration, tick: impl Fn()) -> Result<ExitStatus, Stop> {
        fs::create_dir_all(self.paths.logs())?;
        cmd.stdin(std::process::Stdio::null())
            .stdout(File::create(self.paths.logs().join(format!("{name}.out")))?)
            .stderr(File::create(self.paths.logs().join(format!("{name}.err")))?);
        let mut child = hidden(cmd).spawn()?;
        let t0 = Instant::now();
        loop {
            if let Some(s) = child.try_wait()? {
                return Ok(s);
            }
            let cancelled = self.cancel.load(Ordering::Relaxed);
            if cancelled || t0.elapsed() > limit {
                let _ = child.kill(); // the helper we started
                let _ = child.wait();
                return Err(if cancelled {
                    Stop::Cancelled
                } else {
                    format!("Setup gave up after {} minutes. See logs\\{name}.err.", limit.as_secs() / 60).into()
                });
            }
            tick();
            std::thread::sleep(Duration::from_millis(100));
        }
    }

    /// Downloads one pinned file into dir and checks it.
    fn download(&self, what: &str, pin: &Pinned, dir: &Path, name: &str) -> Result<(), Stop> {
        let file = dir.join(name);
        let t0 = Instant::now();
        let mut cmd = Command::new(system_tool("curl.exe"));
        cmd.current_dir(dir)
            .args(["--fail", "--location", "--silent", "--show-error", "--proto", "=https", "--proto-redir", "=https"])
            .args(["--connect-timeout", "30", "--speed-limit", "1000", "--speed-time", "60", "--retry", "2"])
            .args(["--user-agent", "slipstream-setup", "--output", name, &pin.url]);
        let status = self.run_tool(&mut cmd, "download", Duration::from_secs(3600), || {
            let done = file_size(&file).unwrap_or(0).min(pin.bytes);
            self.progress(done, pin.bytes, done as f64 / t0.elapsed().as_secs_f64().max(1e-3));
        });
        self.progress(0, 0, 0.0);
        if !status?.success() {
            return Err(format!("{what} could not be downloaded. Check your internet connection and try again, or choose your own \
                                EMAIN.ELF or rpcs3.exe. Details are in logs\\download.err.").into());
        }
        if !matches_pin(&file, pin) {
            return Err(format!("The {what} download was incomplete or is not the expected file, so it was not used. Try again.").into());
        }
        Ok(())
    }

    /// Fetches, checks and unpacks RPCS3 under tmp. Returns its rpcs3.exe.
    fn fetch_rpcs3(&self, tmp: &Path, tools: &Tools) -> Result<PathBuf, Stop> {
        let dir = tmp.join("rpcs3");
        fs::create_dir_all(&dir)?;
        match &tools.archive {
            Some(local) => {
                if !matches_pin(local, &tools.rpcs3) {
                    return Err(format!("{} is not the RPCS3 build this launcher expects.", local.display()).into());
                }
                fs::copy(local, tmp.join("rpcs3.7z"))?;
            }
            None => {
                self.step("executable", "active", "Downloading RPCS3 from its official GitHub page");
                self.download("RPCS3", &tools.rpcs3, tmp, "rpcs3.7z")?;
            }
        }
        self.step("executable", "active", "Unpacking RPCS3");
        let exe = dir.join("rpcs3.exe");
        // Relative names: some Windows versions of tar cannot open paths with
        // letters outside the system code page, such as a user name.
        let limit = Duration::from_secs(600);
        let tar = system_tool("tar.exe");
        if tar.is_file() {
            self.run_tool(Command::new(tar).args(["-xf", "../rpcs3.7z"]).current_dir(&dir), "unpack", limit, || {})?;
        }
        if !exe.is_file() {
            // Windows 10's tar cannot read .7z.
            self.download("The 7-Zip extractor", &tools.sevenzip, tmp, "7zr.exe")?;
            self.run_tool(Command::new(tmp.join("7zr.exe")).args(["x", "-y", "../rpcs3.7z"]).current_dir(&dir), "unpack", limit, || {})?;
        }
        if !exe.is_file() {
            return Err("RPCS3 could not be unpacked. See logs\\unpack.err, and check the free space on your system drive.".into());
        }
        Ok(exe)
    }

    fn decrypt_in(&self, tmp: &Path, game: &Path, rpcs3: &Path, fetched: bool) -> Result<(), Stop> {
        self.step("executable", "active", "Decrypting a temporary copy of the executable");
        let selfp = tmp.join("EMAIN.SELF");
        fs::copy(game.join("USRDIR").join("EMAIN.SELF"), &selfp)?;
        let mut cmd = Command::new(rpcs3);
        if fetched {
            cmd.arg("--allow-any-location"); // RPCS3 refuses to run from a temporary folder otherwise
        }
        cmd.arg("--decrypt").arg(&selfp).current_dir(rpcs3.parent().unwrap_or(Path::new(".")));
        let status = self.run_tool(&mut cmd, "decrypt", Duration::from_secs(600), || {})?;
        if status.code() == Some(STATUS_DLL_NOT_FOUND) {
            return Err("RPCS3 needs the Microsoft Visual C++ runtime, which this PC does not have. Install it from \
                        https://aka.ms/vs/17/release/vc_redist.x64.exe and try again.".into());
        }
        let produced = fs::read_dir(tmp)?.flatten().map(|e| e.path())
            .find(|p| p.extension().is_some_and(|x| x.eq_ignore_ascii_case("elf")));
        let produced = match produced {
            Some(p) if status.success() => p,
            _ => return Err("RPCS3 could not decrypt EMAIN.SELF. See logs\\decrypt.err.".into()),
        };
        let (ok, detail) = check_elf(&produced, &self.target);
        if !ok {
            return Err(format!("RPCS3 produced an executable that does not match: {detail}").into());
        }
        self.install_elf(&produced)
    }

    fn place_data(&self, game: &Path, from_iso: bool) -> Result<(), Stop> {
        let src_vol = game.join("USRDIR").join("GT.VOL");
        let dest_vol = self.paths.gtvol();
        let dest_dir = dest_vol.parent().unwrap_or(Path::new(".")).to_path_buf();
        fs::create_dir_all(&dest_dir)?;
        fs::copy(game.join("PARAM.SFO"), self.paths.sfo())?;

        if dest_vol.is_file() {
            if same_file::is_same_file(&src_vol, &dest_vol).unwrap_or(false) {
                self.step("data", "done", "Game data already linked");
                return Ok(());
            }
            if file_size(&dest_vol) == Some(self.target.gtvol_bytes) {
                self.step("data", "done", "Game data already in place");
                return Ok(());
            }
        }

        let can_link = !from_iso && same_volume(&src_vol, &dest_dir);
        if matches!(self.mode, Mode::Auto | Mode::Link) && can_link {
            let tmp = dest_dir.join("GT.VOL.link");
            let _ = fs::remove_file(&tmp);
            match fs::hard_link(&src_vol, &tmp) {
                Ok(()) => {
                    if dest_vol.exists() {
                        fs::remove_file(&dest_vol)?;
                    }
                    fs::rename(&tmp, &dest_vol)?;
                    self.step("data", "done", "Game data linked (no extra disk space used)");
                    return Ok(());
                }
                Err(e) if self.mode == Mode::Link => return Err(format!("Could not link GT.VOL ({e}). Choose Copy instead.").into()),
                Err(e) => self.log(format!("Linking was not possible ({e}); copying instead")),
            }
        } else if self.mode == Mode::Link {
            return Err("Linking needs the extracted disc folder on the same drive as the game. Choose Copy instead.".into());
        }

        let total = file_size(&src_vol).unwrap_or(0);
        let free = free_bytes(&dest_dir);
        if free < total + (256 << 20) {
            return Err(format!("Not enough free space: copying needs {}, the drive has {} free.",
                               human_bytes(total as f64), human_bytes(free as f64)).into());
        }
        self.log(format!("Copying {} of game data", human_bytes(total as f64)));
        let part = dest_dir.join("GT.VOL.part");
        let copied = self.copy_with_progress(&src_vol, &part, total);
        if copied.is_err() {
            let _ = fs::remove_file(&part);
        }
        let done = copied?;
        if done != total {
            let _ = fs::remove_file(&part);
            return Err("The copy ended early. The disc copy may be damaged.".into());
        }
        fs::rename(&part, &dest_vol)?;
        self.progress(total, total, 0.0);
        self.step("data", "done", &format!("Game data copied ({})", human_bytes(total as f64)));
        Ok(())
    }

    fn copy_with_progress(&self, from: &Path, to: &Path, total: u64) -> Result<u64, Stop> {
        let mut fi = File::open(from)?;
        let mut fo = File::create(to)?;
        let mut buf = vec![0u8; 16 << 20];
        let (mut done, t0) = (0u64, Instant::now());
        let mut last = Instant::now() - Duration::from_secs(1);
        loop {
            self.check_cancel()?;
            let n = fi.read(&mut buf)?;
            if n == 0 {
                break;
            }
            fo.write_all(&buf[..n])?;
            done += n as u64;
            #[cfg(test)]
            if total >= 32 << 20 && tests::CANCEL_BIG_COPIES.load(Ordering::Relaxed) {
                self.cancel.store(true, Ordering::Relaxed);
            }
            if last.elapsed() > Duration::from_millis(250) {
                last = Instant::now();
                self.progress(done, total, done as f64 / t0.elapsed().as_secs_f64().max(1e-3));
            }
        }
        fo.flush()?;
        Ok(done)
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::testutil::{fake_disc, TempDir};

    /// Cancels a copy of 32 MB or more after its first block (only the
    /// cancel test copies that much).
    pub static CANCEL_BIG_COPIES: AtomicBool = AtomicBool::new(false);

    fn run(paths: &Paths, t: &Target, src: &Path, elf: Option<&Path>, mode: Mode) -> Value {
        let exe = elf.map(|e| Executable::Elf(e.into())).unwrap_or(Executable::None);
        SetupJob::start(paths.clone(), t.clone(), src.into(), exe, mode).wait()
    }

    #[test]
    fn full_pipeline_on_fake_dumps() {
        let d = TempDir::new("setup");
        let disc = d.path().join("disc");
        let (t, elf_bytes) = fake_disc(&disc, "BCUS98296", "01.00", true, 4096);
        let rep = inspect_game_dir(&find_ps3_game(&disc).unwrap(), &t);
        assert_eq!(rep["ok"], json!(true));
        assert_eq!(rep["needs_executable"], json!(false));
        assert!(find_ps3_game(&disc.join("PS3_GAME")).is_some() && find_ps3_game(d.path()).is_some());

        let root = d.path().join("game");
        fs::create_dir_all(&root).unwrap();
        let paths = Paths::new(root.clone(), None);
        let st = run(&paths, &t, &disc, None, Mode::Link);
        assert_eq!(st["done"], json!(true), "{st}");
        assert_eq!(installed_state(&paths, &t, true)["ready"], json!(true));
        assert_eq!(fs::read_to_string(paths.target_file()).unwrap().trim(), "BCUS98296");
        assert!(same_file::is_same_file(paths.gtvol(), disc.join("PS3_GAME/USRDIR/GT.VOL")).unwrap());
        let again = run(&paths, &t, &disc, None, Mode::Auto);
        assert!(again["steps"].as_array().unwrap().iter().any(|s| s["detail"].as_str().unwrap().contains("already")));

        let root2 = d.path().join("game2");
        fs::create_dir_all(&root2).unwrap();
        let p2 = Paths::new(root2, None);
        assert_eq!(run(&p2, &t, &disc, None, Mode::Copy)["done"], json!(true));
        assert!(!same_file::is_same_file(p2.gtvol(), disc.join("PS3_GAME/USRDIR/GT.VOL")).unwrap());
        assert_eq!(fs::read(p2.gtvol()).unwrap(), fs::read(disc.join("PS3_GAME/USRDIR/GT.VOL")).unwrap());
        assert!(!p2.gtvol().with_file_name("GT.VOL.part").exists());

        // No ELF beside the dump: the player's own file, or a clear request.
        let disc2 = d.path().join("disc2");
        fake_disc(&disc2, "BCUS98296", "01.00", false, 4096);
        let rep = inspect_game_dir(&find_ps3_game(&disc2).unwrap(), &t);
        assert_eq!((rep["ok"].clone(), rep["needs_executable"].clone()), (json!(true), json!(true)));
        let mine = d.path().join("mine.elf");
        fs::write(&mine, &elf_bytes).unwrap();
        let root3 = d.path().join("game3");
        fs::create_dir_all(&root3).unwrap();
        assert_eq!(run(&Paths::new(root3, None), &t, &disc2, Some(&mine), Mode::Auto)["done"], json!(true));
        let root4 = d.path().join("game4");
        fs::create_dir_all(&root4).unwrap();
        let st = run(&Paths::new(root4.clone(), None), &t, &disc2, None, Mode::Auto);
        assert!(st["error"].as_str().unwrap().contains("decrypted EMAIN.ELF is needed"));
        let bad = d.path().join("bad.elf");
        fs::write(&bad, b"\x7fELF not the right one").unwrap();
        let st = run(&Paths::new(root4, None), &t, &disc2, Some(&bad), Mode::Auto);
        assert!(st["error"].as_str().unwrap().contains("does not match"));
        assert!(check_elf(&disc2.join("PS3_GAME/USRDIR/EMAIN.SELF"), &t).1.starts_with("That is the encrypted"));
    }

    #[test]
    fn wrong_copies_are_refused_before_writing() {
        let d = TempDir::new("refuse");
        let (t, _) = fake_disc(&d.path().join("ref"), "BCUS98296", "01.00", true, 4096);
        for (name, title, ver, vol, expect) in [
            ("other", "BCES01893", "01.00", 4096, "Only the US disc"),
            ("ver", "BCUS98296", "01.22", 4096, "only 01.00"),
            ("short", "BCUS98296", "01.00", 2048, "incomplete or damaged"),
        ] {
            let disc = d.path().join(name);
            fake_disc(&disc, title, ver, true, vol);
            let root = d.path().join(format!("{name}-root"));
            fs::create_dir_all(&root).unwrap();
            let st = run(&Paths::new(root.clone(), None), &t, &disc, None, Mode::Auto);
            assert!(st["error"].as_str().unwrap().contains(expect), "{name}: {st}");
            assert!(!root.join("input").exists(), "{name} wrote files");
        }
    }

    #[test]
    fn cancel_leaves_no_partial_copy() {
        let d = TempDir::new("cancel");
        let disc = d.path().join("big");
        let (t, _) = fake_disc(&disc, "BCUS98296", "01.00", true, 64 << 20);
        let root = d.path().join("root");
        fs::create_dir_all(&root).unwrap();
        let paths = Paths::new(root, None);
        CANCEL_BIG_COPIES.store(true, Ordering::Relaxed);
        let st = SetupJob::start(paths.clone(), t, disc, Executable::None, Mode::Copy).wait();
        CANCEL_BIG_COPIES.store(false, Ordering::Relaxed);
        assert_eq!(st["cancelled"], json!(true), "{st}");
        assert!(!paths.gtvol().exists() && !paths.gtvol().with_file_name("GT.VOL.part").exists());
    }

    /// A stand-in rpcs3.exe, zipped, with the pins that make it genuine. It
    /// writes `answer` as EMAIN.elf beside the SELF it is told to decrypt.
    fn fake_tools(dir: &Path, answer: &[u8]) -> Tools {
        let w = dir.join("fake-rpcs3");
        fs::create_dir_all(&w).unwrap();
        fs::write(w.join("answer.bin"), answer).unwrap();
        fs::write(w.join("rpcs3.rs"), r#"fn main() {
            let a: Vec<String> = std::env::args().skip(1).collect();
            assert_eq!(&a[..2], ["--allow-any-location", "--decrypt"]);
            let p = std::path::Path::new(&a[2]);
            assert!(std::fs::read(p).unwrap().starts_with(b"SCE\0"));
            std::fs::write(p.with_extension("elf"), include_bytes!("answer.bin")).unwrap();
        }"#).unwrap();
        let rustc = Path::new(env!("CARGO")).with_file_name("rustc.exe");
        assert!(Command::new(rustc).args(["rpcs3.rs", "-o", "rpcs3.exe"]).current_dir(&w).status().unwrap().success());
        assert!(Command::new(system_tool("tar.exe")).args(["-a", "-cf", "rpcs3.zip", "rpcs3.exe"]).current_dir(&w).status().unwrap().success());
        let archive = w.join("rpcs3.zip");
        let pin = Pinned { url: "https://invalid.example/rpcs3.7z".into(), sha256: sha256_file(&archive).unwrap(), bytes: file_size(&archive).unwrap() };
        Tools { sevenzip: pin.clone(), rpcs3: pin, archive: Some(archive) }
    }

    /// Held by tests that decrypt, so decrypt_leftovers sees only its own.
    static DECRYPTING: std::sync::Mutex<()> = std::sync::Mutex::new(());

    fn decrypt_leftovers() -> Vec<PathBuf> {
        let mine = format!("slipstream-decrypt-{}-", std::process::id());
        fs::read_dir(std::env::temp_dir()).unwrap().flatten().map(|e| e.path())
            .filter(|p| p.file_name().unwrap().to_string_lossy().starts_with(&mine)).collect()
    }

    #[test]
    fn setup_fetches_rpcs3_decrypts_and_cleans_up() {
        let _one = DECRYPTING.lock().unwrap_or_else(|e| e.into_inner());
        let d = TempDir::new("fetch");
        let disc = d.path().join("disc");
        let (t, elf) = fake_disc(&disc, "BCUS98296", "01.00", false, 4096);
        let go = |name: &str, tools: Tools| {
            let root = d.path().join(name);
            fs::create_dir_all(&root).unwrap();
            let paths = Paths::new(root, None);
            let st = SetupJob::start(paths.clone(), t.clone(), disc.clone(), Executable::Fetch(tools), Mode::Auto).wait();
            (paths, st)
        };
        let good = fake_tools(d.path(), &elf);
        let (paths, st) = go("ok", good.clone());
        assert_eq!(st["done"], json!(true), "{st}");
        assert_eq!(fs::read(paths.elf()).unwrap(), elf);
        assert!(st["steps"][1]["detail"].as_str().unwrap().contains("deleted"));

        // A changed archive is never unpacked or run.
        let mut changed = good.clone();
        changed.rpcs3.sha256 = "0".repeat(64);
        let (paths, st) = go("changed", changed);
        assert!(st["error"].as_str().unwrap().contains("not the RPCS3 build"), "{st}");
        assert!(!paths.elf().exists() && !paths.logs().join("decrypt.out").exists());

        // No connection: a clear way forward, nothing installed.
        let mut offline = good;
        offline.archive = None;
        let (paths, st) = go("offline", offline);
        assert!(st["error"].as_str().unwrap().contains("Check your internet connection"), "{st}");
        assert!(!paths.elf().exists());

        // A decrypt that gives the wrong executable is refused.
        let (paths, st) = go("wrong", fake_tools(&d.path().join("w"), b"\x7fELF wrong"));
        assert!(st["error"].as_str().unwrap().contains("does not match"), "{st}");
        assert!(!paths.elf().exists());

        assert_eq!(decrypt_leftovers(), Vec::<PathBuf>::new());
    }

    /// Cancelling while a helper runs (a download, the decrypt) stops that
    /// helper at once and deletes the temporary folder.
    #[test]
    fn cancel_stops_the_decrypt() {
        let _one = DECRYPTING.lock().unwrap_or_else(|e| e.into_inner());
        let d = TempDir::new("fetchcancel");
        let disc = d.path().join("disc");
        let (t, _) = fake_disc(&disc, "BCUS98296", "01.00", false, 4096);
        let w = d.path().join("slow");
        fs::create_dir_all(&w).unwrap();
        fs::write(w.join("rpcs3.rs"), r#"fn main() { std::thread::sleep(std::time::Duration::from_secs(60)) }"#).unwrap();
        let rustc = Path::new(env!("CARGO")).with_file_name("rustc.exe");
        assert!(Command::new(rustc).args(["rpcs3.rs", "-o", "rpcs3.exe"]).current_dir(&w).status().unwrap().success());
        let root = d.path().join("root");
        fs::create_dir_all(&root).unwrap();
        let paths = Paths::new(root, None);
        let exe = w.join("rpcs3.exe");
        let job = SetupJob::start(paths.clone(), t, disc, Executable::Rpcs3(exe.clone()), Mode::Auto);
        let t0 = Instant::now();
        while !paths.logs().join("decrypt.err").exists() && t0.elapsed() < Duration::from_secs(20) {
            std::thread::sleep(Duration::from_millis(20));
        }
        job.cancel.store(true, Ordering::Relaxed);
        let st = job.wait();
        assert_eq!(st["cancelled"], json!(true), "{st}");
        assert!(t0.elapsed() < Duration::from_secs(25) && !paths.elf().exists());
        fs::remove_file(&exe).expect("the helper is no longer running");
        assert_eq!(decrypt_leftovers(), Vec::<PathBuf>::new());
    }

    /// The real thing: downloads the pinned RPCS3 (36 MB) and decrypts the
    /// real EMAIN.SELF. Only small files are copied from the disc; GT.VOL is
    /// a stand-in. Run it with SLIPSTREAM_TEST_DISC=<folder with PS3_GAME>:
    ///     cargo test live_decrypt -- --ignored --nocapture
    #[test]
    #[ignore = "needs the player's own disc copy and downloads RPCS3"]
    fn live_decrypt() {
        let _one = DECRYPTING.lock().unwrap_or_else(|e| e.into_inner());
        let real = find_ps3_game(Path::new(&std::env::var_os("SLIPSTREAM_TEST_DISC").expect("SLIPSTREAM_TEST_DISC is set"))).unwrap();
        let d = TempDir::new("live");
        let game = d.path().join("disc").join("PS3_GAME");
        fs::create_dir_all(game.join("USRDIR")).unwrap();
        fs::copy(real.join("PARAM.SFO"), game.join("PARAM.SFO")).unwrap();
        fs::copy(real.join("USRDIR").join("EMAIN.SELF"), game.join("USRDIR").join("EMAIN.SELF")).unwrap();
        fs::write(game.join("USRDIR").join("GT.VOL"), [0u8; 4096]).unwrap();
        let mut t = Target::locked();
        t.gtvol_bytes = 4096;
        let root = d.path().join("root");
        fs::create_dir_all(&root).unwrap();
        let paths = Paths::new(root, None);
        let job = SetupJob::start(paths.clone(), t.clone(), d.path().join("disc"), Executable::Fetch(Tools::pinned()), Mode::Copy);
        while job.running() {
            std::thread::sleep(Duration::from_millis(100));
        }
        let st = job.snapshot();
        println!("{}", serde_json::to_string_pretty(&st).unwrap());
        for name in ["download.err", "unpack.err", "decrypt.out", "decrypt.err"] {
            println!("--- {name}\n{}", String::from_utf8_lossy(&fs::read(paths.logs().join(name)).unwrap_or_default()));
        }
        assert_eq!(st["done"], json!(true));
        assert!(check_elf(&paths.elf(), &t).0);
        assert_eq!(decrypt_leftovers(), Vec::<PathBuf>::new());
    }
}
