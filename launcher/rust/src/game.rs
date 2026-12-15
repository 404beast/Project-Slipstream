//! The game process: build/gt6.exe with GT6_ROOT and GT6_SETTINGS set.

use crate::paths::{installed_state, Paths};
use crate::target::Target;
use crate::util::hidden;
use serde_json::{json, Value};
use std::fs::File;
use std::process::{Child, Command};
use std::sync::Mutex;
use std::time::Instant;

struct Inner {
    child: Option<Child>,
    started: Instant,
    last_exit: Option<i32>,
}

pub struct Game {
    paths: Paths,
    inner: Mutex<Inner>,
}

impl Game {
    pub fn new(paths: Paths) -> Self {
        Game { paths, inner: Mutex::new(Inner { child: None, started: Instant::now(), last_exit: None }) }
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

    pub fn start(&self, target: &Target) -> Result<Value, String> {
        if self.running() {
            return Err("The game is already running.".into());
        }
        if !self.paths.exe.is_file() {
            return Err("The game engine is not built yet (build\\gt6.exe). Build it with scripts\\build.cmd.".into());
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
