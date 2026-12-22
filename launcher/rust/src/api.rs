//! Everything the page asks for. The page (launcher/modern/ui, built in)
//! and this API share one origin, the window's own custom protocol: no
//! network port is opened, so no other program or web page can reach it.

use crate::disc::{check_elf, check_rpcs3, dismount_iso, find_ps3_game, inspect_game_dir, is_iso, mount_iso};
use crate::game::Game;
use crate::paths::{installed_state, Paths};
use crate::settings::{self, Settings};
use crate::fetch::Tools;
use crate::setup::{Executable, Mode, SetupJob};
use crate::target::Target;
use crate::util::{clean_path, free_bytes, local_app_dir, same_volume};
use serde_json::{json, Map, Value};
use std::path::PathBuf;
use std::num::NonZeroIsize;
use std::sync::{Arc, Mutex, OnceLock};
use std::time::{SystemTime, UNIX_EPOCH};
use wry::http::{header, Request, Response};

const INDEX: &[u8] = include_bytes!("../../modern/ui/index.html");
const FILES: &[(&str, &[u8], &str)] = &[
    ("/", INDEX, "text/html; charset=utf-8"),
    ("/index.html", INDEX, "text/html; charset=utf-8"),
    ("/styles.css", include_bytes!("../../modern/ui/styles.css"), "text/css; charset=utf-8"),
    ("/app.js", include_bytes!("../../modern/ui/app.js"), "text/javascript; charset=utf-8"),
    ("/hero.png", include_bytes!("../../../assets/banner.png"), "image/png"),
    ("/icon.ico", include_bytes!("../../../assets/branding/slipstream.ico"), "image/x-icon"),
];
const CSP: &str = "default-src 'self'; img-src 'self' data:; style-src 'self' 'unsafe-inline'; \
                   script-src 'self'; connect-src 'self'; frame-ancestors 'none'";

struct Memory {
    path: PathBuf,
    data: Map<String, Value>,
}

impl Memory {
    fn load(path: PathBuf) -> Self {
        let data = std::fs::read_to_string(&path)
            .ok()
            .and_then(|t| serde_json::from_str::<Value>(&t).ok())
            .and_then(|v| v.as_object().cloned())
            .unwrap_or_default();
        Memory { path, data }
    }
    fn update(&mut self, key: &str, v: Value) {
        if v.is_string() || v.is_boolean() || v.is_number() {
            self.data.insert(key.into(), v);
            if let Some(dir) = self.path.parent() {
                let _ = std::fs::create_dir_all(dir);
            }
            let _ = std::fs::write(&self.path, serde_json::to_string_pretty(&self.data).unwrap_or_default());
        }
    }
}

pub struct App {
    pub paths: Paths,
    target: Target,
    settings: Settings,
    game: Game,
    job: Mutex<Option<Arc<SetupJob>>>,
    memory: Mutex<Memory>,
    parent: OnceLock<isize>,
}

type ApiResult = Result<(u16, Value), String>;

impl App {
    pub fn new(paths: Paths, target: Target) -> Self {
        App {
            settings: Settings::new(paths.clone()),
            game: Game::new(paths.clone()),
            paths,
            target,
            job: Mutex::new(None),
            memory: Mutex::new(Memory::load(local_app_dir().join("launcher.json"))),
            parent: OnceLock::new(),
        }
    }

    fn job(&self) -> Option<Arc<SetupJob>> {
        self.job.lock().unwrap_or_else(|e| e.into_inner()).clone()
    }

    /// The launcher window, so file pickers open on top of it.
    pub fn set_parent_window(&self, hwnd: isize) {
        let _ = self.parent.set(hwnd);
    }

    pub fn cancel_setup(&self) {
        if let Some(j) = self.job() {
            j.cancel.store(true, std::sync::atomic::Ordering::Relaxed);
        }
    }

    pub fn busy(&self) -> bool {
        self.job().is_some_and(|j| j.running())
    }

    fn remember(&self, key: &str, v: Value) {
        self.memory.lock().unwrap_or_else(|e| e.into_inner()).update(key, v);
    }

    pub fn respond(&self, req: &Request<Vec<u8>>) -> Response<Vec<u8>> {
        let path = req.uri().path().to_string();
        let method = req.method().as_str().to_string();
        if let Some(route) = path.strip_prefix("/api/") {
            let body = if method == "POST" {
                match serde_json::from_slice::<Value>(req.body()) {
                    Ok(v @ Value::Object(_)) => v,
                    Ok(_) | Err(_) if req.body().is_empty() => json!({}),
                    _ => return json_response(400, &json!({"error": "Bad JSON"})),
                }
            } else {
                json!({})
            };
            let (code, value) = self.api(&method, route, &body).unwrap_or_else(|e| (400, json!({"error": e})));
            return json_response(code, &value);
        }
        if method != "GET" {
            return plain(405, "");
        }
        match FILES.iter().find(|(p, _, _)| *p == path) {
            Some((_, bytes, mime)) => Response::builder()
                .status(200)
                .header(header::CONTENT_TYPE, *mime)
                .header(header::CACHE_CONTROL, "no-store")
                .header("X-Content-Type-Options", "nosniff")
                .header("Content-Security-Policy", CSP)
                .body(bytes.to_vec())
                .unwrap_or_else(|_| plain(500, "")),
            None => plain(404, "Not found"),
        }
    }

    fn api(&self, method: &str, route: &str, body: &Value) -> ApiResult {
        let s = |k: &str| body[k].as_str().unwrap_or("").to_string();
        let p = &self.paths;
        match (method, route) {
            (_, "ping") => Ok((200, json!({"ok": true}))),
            ("GET", "state") => Ok((200, self.state())),
            ("POST", "inspect") => self.inspect(&s("source")),
            ("POST", "check-elf") => {
                let (ok, detail) = check_elf(&clean_path(&s("path")), &self.target);
                Ok((200, json!({"ok": ok, "detail": detail})))
            }
            ("POST", "check-rpcs3") => {
                let (ok, detail) = check_rpcs3(&clean_path(&s("path")));
                Ok((200, json!({"ok": ok, "detail": detail})))
            }
            ("POST", "pick") => Ok((200, json!({"path": pick(&s("mode"), self.parent.get().copied())?}))),
            ("POST", "setup/start") => {
                if self.busy() {
                    return Ok((409, json!({"error": "Setup is already running."})));
                }
                if self.game.running() {
                    return Ok((409, json!({"error": "Close the game before running setup."})));
                }
                if self.game.building() {
                    return Ok((409, json!({"error": "Wait until the game is built."})));
                }
                let opt = |k: &str| Some(s(k)).filter(|v| !v.trim().is_empty()).map(|v| clean_path(&v));
                let exe = match (opt("elf"), opt("rpcs3")) {
                    (Some(e), _) => Executable::Elf(e),
                    (_, Some(r)) => Executable::Rpcs3(r),
                    _ if body["fetch"] == json!(true) => Executable::Fetch(Tools::pinned()),
                    _ => Executable::None,
                };
                let job = SetupJob::start(p.clone(), self.target.clone(), clean_path(&s("source")), exe, Mode::parse(&s("mode")));
                *self.job.lock().unwrap_or_else(|e| e.into_inner()) = Some(job.clone());
                Ok((200, job.snapshot()))
            }
            ("GET", "setup/status") => Ok((200, self.job().map(|j| j.snapshot()).unwrap_or(json!({"running": false, "idle": true})))),
            ("POST", "setup/cancel") => {
                self.cancel_setup();
                Ok((200, json!({"ok": true})))
            }
            ("GET", "settings") => Ok((200, self.settings.read())),
            ("POST", "settings") => {
                let changes = body["changes"].as_object().ok_or("No changes sent.")?;
                Ok((200, self.settings.write(changes)?))
            }
            ("POST", "settings/reset") => {
                let schema = settings::schema();
                let cat = schema["categories"].as_array().into_iter().flatten()
                    .find(|c| c["id"] == body["category"]).ok_or("Unknown category.")?;
                let defaults: Map<String, Value> = cat["settings"].as_array().into_iter().flatten()
                    .map(|x| (x["key"].as_str().unwrap_or("").to_string(), x["default"].clone())).collect();
                Ok((200, self.settings.write(&defaults)?))
            }
            ("POST", "play") => {
                if self.busy() {
                    return Ok((409, json!({"error": "Wait for setup to finish."})));
                }
                Ok((200, self.game.start(&self.target)?))
            }
            ("POST", "build") => {
                if self.busy() {
                    return Ok((409, json!({"error": "Wait for setup to finish."})));
                }
                self.game.start_build(&self.target)?;
                Ok((200, json!({"ok": true})))
            }
            ("GET", "game") => Ok((200, self.game.status())),
            ("POST", "open") => {
                let dir = match s("what").as_str() {
                    "logs" => p.logs(),
                    "root" => p.root.clone(),
                    "shadercache" => p.shadercache(),
                    "saves" => p.gamedata(),
                    _ => return Err("Unknown folder.".into()),
                };
                std::fs::create_dir_all(&dir).map_err(|e| e.to_string())?;
                std::process::Command::new("explorer").arg(&dir).spawn().map_err(|e| e.to_string())?;
                Ok((200, json!({"ok": true})))
            }
            ("POST", "memory") => {
                for k in ["theme", "reduce_motion", "sound"] {
                    if !body[k].is_null() {
                        self.remember(k, body[k].clone());
                    }
                }
                Ok((200, json!({"ok": true})))
            }
            _ => Ok((404, json!({"error": "Not found."}))),
        }
    }

    fn state(&self) -> Value {
        let p = &self.paths;
        let built = std::fs::metadata(&p.exe).ok().and_then(|m| m.modified().ok()).map(utc_stamp);
        json!({
            "version": env!("CARGO_PKG_VERSION"),
            "target": self.target.to_json(),
            "installed": installed_state(p, &self.target, false),
            "engine": {"path": p.exe.display().to_string(), "exists": p.exe.is_file(), "built": built, "building": self.game.building()},
            "root": p.root.display().to_string(),
            "settings_path": p.settings().display().to_string(),
            "game": self.game.status(),
            "setup_running": self.busy(),
            "memory": Value::Object(self.memory.lock().unwrap_or_else(|e| e.into_inner()).data.clone()),
        })
    }

    fn inspect(&self, source: &str) -> ApiResult {
        let src = clean_path(source);
        if source.trim().is_empty() {
            return Err("Choose your disc image or folder first.".into());
        }
        let fail = |id: &str, label: &str, detail: &str| Ok((200, json!({"ok": false, "checks": [{"id": id, "label": label, "ok": false, "detail": detail}]})));
        let mut rep = if is_iso(&src) {
            let (drive, ours) = mount_iso(&src)?;
            let game = find_ps3_game(&drive);
            let rep = game.as_deref().map(|g| inspect_game_dir(g, &self.target));
            if ours {
                dismount_iso(&src);
            }
            let Some(mut rep) = rep else { return fail("layout", "Disc layout", "The image has no PS3_GAME folder.") };
            rep["source_kind"] = json!("iso");
            rep["can_link"] = json!(false);
            rep["game_dir"] = json!("");
            rep
        } else if src.is_dir() {
            let Some(game) = find_ps3_game(&src) else {
                return fail("layout", "Disc layout", "No PS3_GAME folder (with PARAM.SFO and USRDIR) in that folder.");
            };
            let mut rep = inspect_game_dir(&game, &self.target);
            rep["source_kind"] = json!("folder");
            rep["can_link"] = json!(same_volume(&game, &self.paths.root));
            rep
        } else {
            return fail("exists", "Location", "That path is not a folder or an .iso file.");
        };
        rep["free_bytes"] = json!(free_bytes(&self.paths.root));
        rep["already_installed"] = installed_state(&self.paths, &self.target, false)["ready"].clone();
        self.remember("last_source", json!(src.display().to_string()));
        Ok((200, rep))
    }
}

/// A window handle the file dialog can be parented to.
struct Parent(NonZeroIsize);

impl raw_window_handle::HasWindowHandle for Parent {
    fn window_handle(&self) -> Result<raw_window_handle::WindowHandle<'_>, raw_window_handle::HandleError> {
        let raw = raw_window_handle::RawWindowHandle::Win32(raw_window_handle::Win32WindowHandle::new(self.0));
        // SAFETY: the launcher window lives for the whole run.
        Ok(unsafe { raw_window_handle::WindowHandle::borrow_raw(raw) })
    }
}

impl raw_window_handle::HasDisplayHandle for Parent {
    fn display_handle(&self) -> Result<raw_window_handle::DisplayHandle<'_>, raw_window_handle::HandleError> {
        Ok(raw_window_handle::DisplayHandle::windows())
    }
}

fn pick(mode: &str, parent: Option<isize>) -> Result<String, String> {
    let mut d = rfd::FileDialog::new();
    if let Some(h) = parent.and_then(NonZeroIsize::new) {
        d = d.set_parent(&Parent(h));
    }
    let picked = match mode {
        "iso" => d.set_title("Choose your disc image (.iso)").add_filter("Disc image", &["iso"]).add_filter("All files", &["*"]).pick_file(),
        "folder" => d.set_title("Choose the folder you extracted your disc to").pick_folder(),
        "elf" => d.set_title("Choose EMAIN.ELF or rpcs3.exe").add_filter("EMAIN.ELF or rpcs3.exe", &["elf", "exe"]).add_filter("All files", &["*"]).pick_file(),
        _ => return Err("unknown picker".into()),
    };
    Ok(picked.map(|p| p.display().to_string()).unwrap_or_default())
}

fn json_response(code: u16, v: &Value) -> Response<Vec<u8>> {
    Response::builder()
        .status(code)
        .header(header::CONTENT_TYPE, "application/json")
        .header(header::CACHE_CONTROL, "no-store")
        .body(serde_json::to_vec(v).unwrap_or_default())
        .unwrap_or_else(|_| plain(500, ""))
}

fn plain(code: u16, text: &str) -> Response<Vec<u8>> {
    let mut r = Response::new(text.as_bytes().to_vec());
    *r.status_mut() = wry::http::StatusCode::from_u16(code).unwrap_or(wry::http::StatusCode::INTERNAL_SERVER_ERROR);
    r
}

/// "YYYY-MM-DD HH:MM UTC" without a date library.
fn utc_stamp(t: SystemTime) -> String {
    let secs = t.duration_since(UNIX_EPOCH).map(|d| d.as_secs() as i64).unwrap_or(0);
    let (days, rem) = (secs.div_euclid(86_400), secs.rem_euclid(86_400));
    // Howard Hinnant's civil_from_days.
    let z = days + 719_468;
    let era = z.div_euclid(146_097);
    let doe = z - era * 146_097;
    let yoe = (doe - doe / 1460 + doe / 36_524 - doe / 146_096) / 365;
    let doy = doe - (365 * yoe + yoe / 4 - yoe / 100);
    let mp = (5 * doy + 2) / 153;
    let d = doy - (153 * mp + 2) / 5 + 1;
    let m = if mp < 10 { mp + 3 } else { mp - 9 };
    let y = yoe + era * 400 + i64::from(m <= 2);
    format!("{y:04}-{m:02}-{d:02} {:02}:{:02} UTC", rem / 3600, rem % 3600 / 60)
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::testutil::TempDir;
    use std::time::Duration;

    fn req(method: &str, path: &str, body: Value) -> Request<Vec<u8>> {
        Request::builder().method(method).uri(format!("http://slipstream.localhost{path}"))
            .body(if method == "POST" { serde_json::to_vec(&body).unwrap() } else { Vec::new() }).unwrap()
    }

    #[test]
    fn serves_the_page_and_answers_the_api() {
        let d = TempDir::new("api");
        let app = App::new(Paths::new(d.path().to_path_buf(), None), Target::locked());
        let r = app.respond(&req("GET", "/", json!(null)));
        assert_eq!(r.status(), 200);
        assert!(String::from_utf8_lossy(r.body()).contains("Project Slipstream"));
        assert_eq!(app.respond(&req("GET", "/../Cargo.toml", json!(null))).status(), 404);
        let st: Value = serde_json::from_slice(app.respond(&req("GET", "/api/state", json!(null))).body()).unwrap();
        assert_eq!(st["installed"]["ready"], json!(false));
        let r = app.respond(&req("POST", "/api/settings", json!({"changes": {"video.msaa": 8}})));
        assert_eq!(r.status(), 200);
        assert_eq!(serde_json::from_slice::<Value>(r.body()).unwrap()["values"]["video.msaa"], json!(8));
        let r = app.respond(&req("POST", "/api/settings", json!({"changes": {"video.msaa": 3}})));
        assert_eq!(r.status(), 400);
        assert!(String::from_utf8_lossy(r.body()).contains("Anti-aliasing"));
        assert_eq!(app.respond(&req("POST", "/api/play", json!({}))).status(), 400);
        assert_eq!(st["engine"]["building"], json!(false));
        let r = app.respond(&req("POST", "/api/build", json!({})));
        assert_eq!(r.status(), 400);
        assert!(String::from_utf8_lossy(r.body()).contains("build files are missing"));
        std::fs::create_dir_all(d.path().join("scripts/player")).unwrap();
        std::fs::write(d.path().join("scripts/player/build_game.ps1"), "exit 0").unwrap();
        let r = app.respond(&req("POST", "/api/build", json!({})));
        assert!(String::from_utf8_lossy(r.body()).contains("not set up yet"));
        let r = app.respond(&req("POST", "/api/inspect", json!({"source": d.path().join("nowhere").display().to_string()})));
        assert!(String::from_utf8_lossy(r.body()).contains("not a folder or an .iso"));
    }

    #[test]
    fn utc_stamps_are_right() {
        assert_eq!(utc_stamp(UNIX_EPOCH), "1970-01-01 00:00 UTC");
        assert_eq!(utc_stamp(UNIX_EPOCH + Duration::from_secs(1_797_352_511)), "2026-12-15 16:35 UTC");
        assert_eq!(utc_stamp(UNIX_EPOCH + Duration::from_secs(951_782_400)), "2000-02-29 00:00 UTC");
        assert_eq!(utc_stamp(UNIX_EPOCH + Duration::from_secs(4_107_542_399)), "2100-02-28 23:59 UTC");
    }

    #[test]
    fn the_page_is_the_shared_one() {
        // Built from launcher/modern/ui, so the Python and Rust launchers show one page.
        assert!(std::path::Path::new(concat!(env!("CARGO_MANIFEST_DIR"), "/../modern/ui/app.js")).is_file());
    }
}
