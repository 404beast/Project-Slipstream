//! gt6_settings.toml: a line-based editor that keeps comments and keys it
//! does not know, and the settings list the launcher shows
//! (launcher/modern/settings_schema.json, built into the executable).

use crate::paths::Paths;
use regex::Regex;
use serde_json::{json, Map, Value};
use std::path::Path;
use std::sync::{LazyLock, Mutex};

pub const SCHEMA_JSON: &str = include_str!("../../modern/settings_schema.json");

static SECTION: LazyLock<Regex> = LazyLock::new(|| Regex::new(r"^\s*\[([A-Za-z0-9_.-]+)\]\s*(#.*)?$").unwrap());
static KEYLINE: LazyLock<Regex> = LazyLock::new(|| Regex::new(r"^(\s*)([A-Za-z0-9_-]+)(\s*=\s*)(.*)$").unwrap());
static VALUE: LazyLock<Regex> =
    LazyLock::new(|| Regex::new(r#"^("(?:[^"\\]|\\.)*"|'[^']*'|[^#\s][^#]*?)(\s*(#.*)?)$"#).unwrap());

pub const HEADER: &str = "# Gran Turismo 6 (ps3recomp) settings, written by the Project Slipstream launcher.\n\
# Read when the game starts. Keys not listed here keep the game's defaults;\n\
# the game fills in the rest the first time it saves from its F1 menu.\n";

// ---------------------------------------------------------------- TOML lines

pub fn parse_value(raw: &str) -> Value {
    let raw = raw.trim();
    let tok = VALUE.captures(raw).map(|c| c[1].trim().to_string()).unwrap_or_else(|| raw.to_string());
    if tok.starts_with('"') {
        return serde_json::from_str::<String>(&tok).map(Value::String).unwrap_or_else(|_| json!(tok.trim_matches('"')));
    }
    if tok.len() >= 2 && tok.starts_with('\'') && tok.ends_with('\'') {
        return json!(tok[1..tok.len() - 1]);
    }
    match tok.as_str() {
        "true" => return json!(true),
        "false" => return json!(false),
        _ => {}
    }
    if let Ok(i) = tok.parse::<i64>() {
        return json!(i);
    }
    if let Ok(f) = tok.parse::<f64>() {
        return json!(f);
    }
    json!(tok)
}

pub fn literal(v: &Value) -> String {
    match v {
        Value::Bool(b) => b.to_string(),
        Value::Number(n) if n.is_f64() => {
            let s = n.as_f64().unwrap_or(0.0).to_string();
            if s.contains(['.', 'e', 'E']) { s } else { format!("{s}.0") }
        }
        Value::Number(n) => n.to_string(),
        Value::String(s) => format!("\"{}\"", s.replace('\\', "\\\\").replace('"', "\\\"")),
        other => format!("\"{}\"", other.to_string().replace('"', "\\\"")),
    }
}

/// {"section.key": value} for every key = value line.
pub fn read(text: &str) -> Map<String, Value> {
    let mut out = Map::new();
    let mut section = String::new();
    for line in text.lines() {
        if line.trim_start().starts_with('#') {
            continue;
        }
        if let Some(c) = SECTION.captures(line) {
            section = c[1].to_string();
            continue;
        }
        if let Some(c) = KEYLINE.captures(line) {
            if !section.is_empty() {
                out.insert(format!("{section}.{}", &c[2]), parse_value(&c[4]));
            }
        }
    }
    out
}

/// Set one key, keeping everything else (comments included) as it was. A
/// missing key goes at the end of its section, a missing section at the end.
pub fn set(text: &str, dotted: &str, value: &Value) -> String {
    let (section, key) = dotted.rsplit_once('.').unwrap_or(("", dotted));
    let mut lines: Vec<String> = text.split_inclusive('\n').map(str::to_string).collect();
    if let Some(last) = lines.last_mut() {
        if !last.ends_with('\n') {
            last.push('\n');
        }
    }
    let lit = literal(value);
    let mut current = String::new();
    let mut last_in_section: Option<usize> = None;
    for i in 0..lines.len() {
        let body = lines[i].trim_end_matches(['\r', '\n']).to_string();
        if let Some(c) = SECTION.captures(&body) {
            current = c[1].to_string();
            if current == section {
                last_in_section = Some(i);
            }
            continue;
        }
        if current != section {
            continue;
        }
        if !body.trim().is_empty() {
            last_in_section = Some(i);
        }
        if body.trim_start().starts_with('#') {
            continue;
        }
        if let Some(k) = KEYLINE.captures(&body) {
            if &k[2] == key {
                let trailing = VALUE
                    .captures(k[4].trim())
                    .filter(|v| v.get(3).is_some())
                    .map(|v| v[2].to_string())
                    .unwrap_or_default();
                let eol = &lines[i][body.len()..];
                let eol = if eol.is_empty() { "\n" } else { eol };
                lines[i] = format!("{}{key}{}{lit}{trailing}{eol}", &k[1], &k[3]);
                return lines.concat();
            }
        }
    }
    match last_in_section {
        Some(i) => lines.insert(i + 1, format!("{key} = {lit}\n")),
        None => {
            if lines.last().is_some_and(|l| !l.trim().is_empty()) {
                lines.push("\n".into());
            }
            lines.push(format!("[{section}]\n{key} = {lit}\n"));
        }
    }
    lines.concat()
}

// ---------------------------------------------------------------- schema

pub fn schema() -> Value {
    serde_json::from_str(SCHEMA_JSON).expect("settings_schema.json is valid JSON")
}

/// Drops "unavailable" from settings whose files are all beside the engine.
fn mark_available(schema: &mut Value, folder: &Path) {
    for c in schema["categories"].as_array_mut().into_iter().flatten() {
        for s in c["settings"].as_array_mut().into_iter().flatten().filter_map(Value::as_object_mut) {
            let Some(Value::Array(needs)) = s.remove("needs") else { continue };
            if needs.iter().all(|n| folder.join(n.as_str().unwrap_or_default()).is_file()) {
                s.remove("unavailable");
            }
        }
    }
}

pub fn index(schema: &Value) -> Map<String, Value> {
    let mut out = Map::new();
    for c in schema["categories"].as_array().into_iter().flatten() {
        for s in c["settings"].as_array().into_iter().flatten() {
            out.insert(s["key"].as_str().unwrap_or_default().to_string(), s.clone());
        }
    }
    out
}

fn same_choice(c: &Value, v: &Value) -> Option<Value> {
    match (c, v) {
        (Value::Bool(a), Value::Bool(b)) if a == b => Some(c.clone()),
        (Value::String(a), Value::String(b)) if a == b => Some(c.clone()),
        (Value::Number(a), Value::Number(b)) => {
            if a.is_f64() {
                let (x, y) = (a.as_f64()?, b.as_f64()?);
                ((x - y).abs() < 1e-9).then(|| c.clone())
            } else {
                (!b.is_f64() && a.as_i64() == b.as_i64()).then(|| c.clone())
            }
        }
        _ => None,
    }
}

/// The value to write, or why it is refused.
pub fn validate(spec: &Value, value: &Value, schema: &Value) -> Result<Value, String> {
    match spec["type"].as_str().unwrap_or("") {
        "toggle" => value.as_bool().map(Value::Bool).ok_or_else(|| "must be on or off".into()),
        "choice" => spec["choices"]
            .as_array()
            .into_iter()
            .flatten()
            .find_map(|c| same_choice(&c["value"], value))
            .ok_or_else(|| "is not one of the choices".into()),
        "range" => {
            let n = match value {
                Value::Number(n) if n.is_i64() || n.is_u64() => n.as_i64(),
                Value::Number(n) => n.as_f64().filter(|f| f.fract() == 0.0).map(|f| f as i64),
                _ => None,
            }
            .ok_or("must be a whole number")?;
            let (min, max) = (spec["min"].as_i64().unwrap_or(i64::MIN), spec["max"].as_i64().unwrap_or(i64::MAX));
            if (min..=max).contains(&n) { Ok(json!(n)) } else { Err(format!("must be {min} to {max}")) }
        }
        "key" => {
            let ok = schema["keys"].as_array().into_iter().flatten().any(|k| k == value);
            if ok { Ok(value.clone()) } else { Err("is not a key the game can use".into()) }
        }
        "text" => {
            let s = value.as_str().ok_or("is not valid text")?;
            let max = spec["maxlength"].as_u64().unwrap_or(200) as usize;
            if s.chars().count() > max || s.chars().any(|c| (c as u32) < 32) {
                return Err("is not valid text".into());
            }
            if let Some(p) = spec["pattern"].as_str() {
                if !Regex::new(p).map(|r| r.is_match(s)).unwrap_or(false) {
                    return Err("has characters the game cannot show".into());
                }
            }
            Ok(json!(s))
        }
        _ => Err("unknown setting type".into()),
    }
}

// ---------------------------------------------------------------- file

pub struct Settings {
    paths: Paths,
    lock: Mutex<()>,
}

impl Settings {
    pub fn new(paths: Paths) -> Self {
        Settings { paths, lock: Mutex::new(()) }
    }

    pub fn read(&self) -> Value {
        let mut schema = schema();
        let path = self.paths.settings();
        let text = std::fs::read_to_string(&path).unwrap_or_default();
        let current = read(&text);
        let mut values = Map::new();
        for (key, spec) in index(&schema) {
            let v = current.get(&key).cloned().unwrap_or_else(|| spec["default"].clone());
            values.insert(key, validate(&spec, &v, &schema).unwrap_or_else(|_| spec["default"].clone()));
        }
        mark_available(&mut schema, self.paths.exe.parent().unwrap_or(Path::new(".")));
        json!({"schema": schema, "values": values, "path": path.display().to_string(), "exists": path.is_file()})
    }

    pub fn write(&self, changes: &Map<String, Value>) -> Result<Value, String> {
        let schema = schema();
        let idx = index(&schema);
        let mut clean = Vec::new();
        for (key, value) in changes {
            let spec = idx.get(key).ok_or_else(|| format!("{key} is not a setting the launcher knows"))?;
            let v = validate(spec, value, &schema).map_err(|e| format!("{} {e}", spec["label"].as_str().unwrap_or(key)))?;
            clean.push((key.clone(), v));
        }
        {
            let _guard = self.lock.lock().unwrap_or_else(|e| e.into_inner());
            let path = self.paths.settings();
            let mut text = std::fs::read_to_string(&path).unwrap_or_else(|_| HEADER.to_string());
            for (key, v) in &clean {
                text = set(&text, key, v);
            }
            if let Some(parent) = path.parent() {
                std::fs::create_dir_all(parent).map_err(|e| e.to_string())?;
            }
            let tmp = path.with_file_name("gt6_settings.toml.tmp");
            std::fs::write(&tmp, text.as_bytes()).map_err(|e| e.to_string())?;
            std::fs::rename(&tmp, &path).map_err(|e| e.to_string())?;
        }
        Ok(self.read())
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::collections::BTreeSet;

    #[test]
    fn line_editor_keeps_comments_and_unknown_keys() {
        let src = "# header\n\n[video]\n# Resolution comment\nresolution = \"720p\"  # trailing\nmsaa = 4\n\n[input]\nkeyboard = true\nunknown_key = \"kept\"\n";
        let out = set(src, "video.resolution", &json!("1440p"));
        assert!(out.contains("resolution = \"1440p\"  # trailing"));
        assert!(out.contains("# Resolution comment") && out.contains("unknown_key = \"kept\""));
        let out = set(&out, "video.vsync", &json!(false));
        assert!(out.contains("msaa = 4\nvsync = false\n\n[input]"));
        let out = set(&out, "audio.output", &json!("5.1"));
        assert!(out.ends_with("\n[audio]\noutput = \"5.1\"\n"));
        let out = set(&out, "game.player_name", &json!("A \"quoted\" \\ name"));
        let vals = read(&out);
        assert_eq!(vals["game.player_name"], json!("A \"quoted\" \\ name"));
        assert_eq!(vals["video.msaa"], json!(4));
        assert_eq!(vals["input.keyboard"], json!(true));
        assert_eq!(read("[performance]\nvblank_hz = 59.94\n")["performance.vblank_hz"], json!(59.94));
        assert_eq!(set("[a]\nx = 1", "a.x", &json!(2)), "[a]\nx = 2\n");
        assert_eq!(set("[p]\n", "p.hz", &json!(60.0)), "[p]\nhz = 60.0\n");
    }

    #[test]
    fn every_setting_is_read_by_the_engine() {
        let cpp = std::fs::read_to_string(concat!(env!("CARGO_MANIFEST_DIR"), "/../../src/gt6_settings.cpp")).unwrap();
        let re = Regex::new(r#"tbl\["(\w+)"\]\["(\w+)"\]"#).unwrap();
        let engine: BTreeSet<String> = re.captures_iter(&cpp).map(|c| format!("{}.{}", &c[1], &c[2])).collect();
        let s = schema();
        let idx = index(&s);
        let missing: Vec<_> = idx.keys().filter(|k| !k.starts_with("keyboard.") && !engine.contains(*k)).collect();
        assert!(missing.is_empty(), "not read by the engine: {missing:?}");
        assert_eq!(idx.keys().filter(|k| k.starts_with("keyboard.")).count(), 16);
        for (key, spec) in &idx {
            assert!(validate(spec, &spec["default"], &s).is_ok(), "default of {key}");
        }
    }

    #[test]
    fn unavailable_settings_follow_the_files_beside_the_engine() {
        let dir = crate::testutil::TempDir::new("available");
        let engine = dir.path().join("build");
        std::fs::create_dir_all(&engine).unwrap();
        let st = Settings::new(Paths::new(dir.path().to_path_buf(), Some(engine.join("gt6.exe"))));
        let off = || -> BTreeSet<String> {
            index(&st.read()["schema"]).into_iter().filter(|(_, s)| s["unavailable"] == json!(true)).map(|(k, _)| k).collect()
        };
        let before = off();
        assert!(before.contains("input.sdl_rumble") && before.contains("input.button_prompts") && !before.contains("video.resolution"));
        std::fs::write(engine.join("SDL2.dll"), b"").unwrap();
        std::fs::write(engine.join("dxil.dll"), b"").unwrap(); // half of DXC is not enough
        let after = off();
        assert!(!after.contains("input.sdl_rumble") && after.contains("input.button_prompts") && after.contains("video.shader_compiler"));
        // Nothing is taken away, and saved values are left alone.
        assert_eq!(index(&st.read()["schema"]).len(), index(&schema()).len());
        let mut ch = Map::new();
        ch.insert("video.vsync".into(), json!(false));
        std::fs::write(st.paths.settings(), "[video]\naspect = \"21:9\"\n").unwrap();
        assert_eq!(st.write(&ch).unwrap()["values"]["video.aspect"], json!("21:9"));
    }

    #[test]
    fn validation_matches_the_engine_ranges() {
        let s = schema();
        let idx = index(&s);
        for bad in [json!("900p"), json!(720), json!(true)] {
            assert!(validate(&idx["video.resolution"], &bad, &s).is_err());
        }
        assert_eq!(validate(&idx["performance.vblank_hz"], &json!(62.5), &s), Ok(json!(62.5)));
        for bad in [json!(true), json!(21), json!(3.5)] {
            assert!(validate(&idx["input.trigger_deadzone"], &bad, &s).is_err());
        }
        assert!(validate(&idx["game.player_name"], &json!("bad\"name"), &s).is_err());
        assert_eq!(validate(&idx["debug.verbose_log"], &json!(true), &s), Ok(json!(true)));
    }

    #[test]
    fn settings_file_round_trip() {
        let dir = crate::testutil::TempDir::new("settings");
        let st = Settings::new(Paths::new(dir.path().to_path_buf(), None));
        let r = st.read();
        assert_eq!(r["exists"], json!(false));
        assert_eq!(r["values"]["video.resolution"], json!("720p"));
        let mut ch = Map::new();
        ch.insert("video.resolution".into(), json!("1080p"));
        ch.insert("wheel.ffb_strength".into(), json!(55));
        st.write(&ch).unwrap();
        let text = std::fs::read_to_string(dir.path().join("gt6_settings.toml")).unwrap();
        assert!(text.starts_with("# Gran Turismo 6") && text.contains("resolution = \"1080p\"") && text.contains("ffb_strength = 55"));
        let mut bad = Map::new();
        bad.insert("video.resolution".into(), json!("8K"));
        assert!(st.write(&bad).is_err());
        assert!(std::fs::read_to_string(dir.path().join("gt6_settings.toml")).unwrap().contains("\"1080p\""));
        std::fs::write(dir.path().join("gt6_settings.toml"), "[video]\nresolution = \"nonsense\"\n").unwrap();
        assert_eq!(st.read()["values"]["video.resolution"], json!("720p"));
    }
}
