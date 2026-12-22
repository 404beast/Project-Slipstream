//! The game process: build/gt6.exe with GT6_ROOT and GT6_SETTINGS set.

use crate::paths::{installed_state, Paths};
use crate::target::Target;
use crate::util::hidden;
use serde_json::{json, Value};
use std::fs::File;
use std::os::windows::process::CommandExt;
use std::process::{Child, Command};
use std::sync::Mutex;
use std::time::Instant;

const CREATE_NEW_CONSOLE: u32 = 0x0000_0010;

struct Inner {
    child: Option<Child>,
    started: Instant,
    last_exit: Option<i32>,
}

pub struct Game {
    paths: Paths,
    inner: Mutex<Inner>,
    build: Mutex<Option<Child>>,
}

impl Game {
    pub fn new(paths: Paths) -> Self {
        Game { paths, inner: Mutex::new(Inner { child: None, started: Instant::now(), last_exit: None }), build: Mutex::new(None) }
    }

    pub fn status(&self) -> Value {
        let mut g = self.inner.lock().unwrap_or_else(|e| e.into_inner());
        let mut running = false;
        if let Some(child) = g.child.as_mut() {
            match child.try_wait() {
                Ok(None) => running = true,
                Ok(Some(s)) => {
                    g.last_exit = Some(s.code().unwrap_or(-1));
                    g.child = None;
                }
                Err(_) => g.child = None,
            }
        }
        json!({
            "running": running,
            "uptime": if running { g.started.elapsed().as_secs_f64() } else { 0.0 },
            "last_exit": g.last_exit,
        })
    }

    pub fn running(&self) -> bool {
        self.status()["running"] == json!(true)
    }

    /// Is a build started from this launcher still open?
    pub fn building(&self) -> bool {
        let mut b = self.build.lock().unwrap_or_else(|e| e.into_inner());
        let open = b.as_mut().is_some_and(|c| matches!(c.try_wait(), Ok(None)));
        if !open {
            *b = None;
        }
        open
    }

    /// Opens scripts/player/build_game.ps1 in its own console window: it can
    /// ask before installing tools, and the player sees its progress.
    pub fn start_build(&self, target: &Target) -> Result<(), String> {
        let script = self.paths.root.join("scripts").join("player").join("build_game.ps1");
        if !script.is_file() {
            return Err("The build files are missing. Run setup again.".into());
        }
        if self.running() {
            return Err("Close the game before building it.".into());
        }
        if self.building() {
            return Err("The build window is already open.".into());
        }
        if installed_state(&self.paths, target, false)["ready"] != json!(true) {
            return Err("Game files are not set up yet.".into());
        }
        let child = Command::new("powershell.exe")
            .args(["-NoProfile", "-ExecutionPolicy", "Bypass", "-File"])
            .arg(&script)
            .current_dir(&self.paths.root)
            .creation_flags(CREATE_NEW_CONSOLE)
            .spawn()
            .map_err(|e| format!("Could not start the build: {e}"))?;
        *self.build.lock().unwrap_or_else(|e| e.into_inner()) = Some(child);
        Ok(())
    }

    pub fn start(&self, target: &Target) -> Result<Value, String> {
        if self.running() {
            return Err("The game is already running.".into());
        }
        if !self.paths.exe.is_file() {
            return Err("The game is not built yet. Choose Build the game first.".into());
        }
        if self.building() {
            return Err("Wait until the game is built.".into());
        }
        if installed_state(&self.paths, target, false)["ready"] != json!(true) {
            return Err("Game files are not set up yet.".into());
        }
        let logs = self.paths.logs();
        std::fs::create_dir_all(&logs).map_err(|e| e.to_string())?;
        let out = File::create(logs.join("play.out")).map_err(|e| e.to_string())?;
        let err = File::create(logs.join("play.err")).map_err(|e| e.to_string())?;
        let mut cmd = Command::new(&self.paths.exe);
        cmd.current_dir(&self.paths.root)
            .env("GT6_ROOT", &self.paths.root)
            .env("GT6_SETTINGS", self.paths.settings())
            .env_remove("PS3_HEADLESS")
            .stdout(out)
            .stderr(err);
        if std::env::var_os("PS3_VERBOSE").is_none() {
            cmd.env("PS3_VERBOSE", "0");
        }
        let child = hidden(&mut cmd).spawn().map_err(|e| format!("Could not start the game: {e}"))?;
        {
            let mut g = self.inner.lock().unwrap_or_else(|e| e.into_inner());
            g.child = Some(child);
            g.started = Instant::now();
            g.last_exit = None;
        }
        Ok(self.status())
    }
}
