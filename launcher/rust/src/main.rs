//! Project Slipstream launcher (Rust).
//!
//! One executable: a native window (WebView2) showing the launcher page,
//! which is built in. The page talks to this program through the window's
//! own `slipstream://` protocol, so no network port is opened.
//!
//!     slipstream-launcher.exe [--root DIR] [--exe PATH]
//!
//! --root   the game folder (holds input/, gamedata/, gt6_settings.toml).
//!          Default: GT6_ROOT, else found from where the launcher lives.
//! --exe    the engine. Default: <root>\gt6.exe if present, else <root>\build\gt6.exe.

#![cfg_attr(not(test), windows_subsystem = "windows")]

mod api;
mod disc;
mod fetch;
mod game;
mod paths;
mod settings;
mod setup;
mod sfo;
mod target;
#[cfg(test)]
mod testutil;
mod util;

use std::path::PathBuf;
use std::sync::Arc;
use std::time::{Duration, Instant};
use tao::dpi::LogicalSize;
use tao::event::{Event, WindowEvent};
use tao::event_loop::{ControlFlow, EventLoopBuilder};
use tao::platform::windows::{IconExtWindows, WindowExtWindows};
use tao::window::{Icon, WindowBuilder};
use wry::{WebContext, WebViewBuilder, WebViewBuilderExtWindows};

const WEBVIEW2_DOWNLOAD: &str = "https://go.microsoft.com/fwlink/p/?LinkId=2124703";

enum UserEvent {
    SetupEnded,
}

struct Args {
    root: Option<PathBuf>,
    exe: Option<PathBuf>,
}

fn parse_args() -> Result<Args, String> {
    let mut a = Args { root: None, exe: None };
    let mut it = std::env::args_os().skip(1);
    while let Some(arg) = it.next() {
        let mut value = |name: &str| it.next().map(PathBuf::from).ok_or_else(|| format!("{name} needs a path"));
        match arg.to_string_lossy().as_ref() {
            "--root" => a.root = Some(value("--root")?),
            "--exe" => a.exe = Some(value("--exe")?),
            other => return Err(format!("Unknown option: {other}\n\nUse: slipstream-launcher.exe [--root DIR] [--exe PATH]")),
        }
    }
    Ok(a)
}

fn fatal(msg: &str) -> ! {
    rfd::MessageDialog::new()
        .set_title("Project Slipstream")
        .set_description(msg)
        .set_level(rfd::MessageLevel::Error)
        .show();
    std::process::exit(1)
}

/// Lets a development build test setup against fake dumps
/// (scripts/test/launcher_modern.py --make-fake-disc writes the file).
/// Release builds only accept the locked target.
fn target() -> target::Target {
    let t = target::Target::locked();
    #[cfg(debug_assertions)]
    if let Some(p) = std::env::var_os("SLIPSTREAM_TEST_TARGET") {
        let v: serde_json::Value = std::fs::read_to_string(&p)
            .ok()
            .and_then(|s| serde_json::from_str(&s).ok())
            .unwrap_or_else(|| fatal("SLIPSTREAM_TEST_TARGET is not a readable JSON file."));
        let s = |k: &str, d: &str| v[k].as_str().unwrap_or(d).to_string();
        let n = |k: &str, d: u64| v[k].as_u64().unwrap_or(d);
        return target::Target {
            title_id: s("title_id", &t.title_id),
            region: s("region", &t.region),
            app_ver: s("app_ver", &t.app_ver),
            self_bytes: n("self_bytes", t.self_bytes),
            self_sha256: s("self_sha256", &t.self_sha256),
            elf_bytes: n("elf_bytes", t.elf_bytes),
            elf_sha256: s("elf_sha256", &t.elf_sha256),
            gtvol_bytes: n("gtvol_bytes", t.gtvol_bytes),
        };
    }
    t
}

fn main() {
    let args = parse_args().unwrap_or_else(|e| fatal(&e));
    let paths = paths::Paths::discover(args.root, args.exe);
    let app = Arc::new(api::App::new(paths, target()));

    let event_loop = EventLoopBuilder::<UserEvent>::with_user_event().build();
    let proxy = event_loop.create_proxy();
    let window = WindowBuilder::new()
        .with_title("Project Slipstream")
        .with_inner_size(LogicalSize::new(1366.0, 820.0))
        .with_min_inner_size(LogicalSize::new(960.0, 600.0))
        .with_window_icon(Icon::from_resource(1, None).ok())
        .with_visible(false)
        .build(&event_loop)
        .unwrap_or_else(|e| fatal(&format!("Could not open the launcher window: {e}")));
    app.set_parent_window(window.hwnd());

    let mut context = WebContext::new(Some(util::local_app_dir().join("launcher-webview")));
    let handler_app = app.clone();
    let webview = WebViewBuilder::new_with_web_context(&mut context)
        .with_url("slipstream://localhost/")
        .with_asynchronous_custom_protocol("slipstream".into(), move |_id, request, responder| {
            // Off the window's thread: inspecting a disc or opening a file
            // picker must not freeze the window.
            let app = handler_app.clone();
            std::thread::spawn(move || responder.respond(app.respond(&request)));
        })
        // Links never navigate the launcher away from its own page.
        .with_navigation_handler(|url| url.starts_with("http://slipstream.localhost/"))
        .with_new_window_req_handler(|_, _| wry::NewWindowResponse::Deny)
        .with_background_color((10, 11, 13, 255))
        .with_devtools(cfg!(debug_assertions))
        .with_browser_accelerator_keys(cfg!(debug_assertions))
        .with_default_context_menus(cfg!(debug_assertions))
        .with_back_forward_navigation_gestures(false)
        .build(&window)
        .unwrap_or_else(|e| {
            fatal(&format!(
                "The launcher needs the Microsoft Edge WebView2 Runtime, which Windows 10 and 11 normally include.\n\n\
                 Install it from {WEBVIEW2_DOWNLOAD} and start the launcher again.\n\n({e})"
            ))
        });
    window.set_visible(true);

    let mut closing_since: Option<Instant> = None;
    event_loop.run(move |event, _, control_flow| {
        *control_flow = ControlFlow::Wait;
        let _keep = (&webview, &context);
        match event {
            Event::WindowEvent { event: WindowEvent::CloseRequested, .. } => {
                if !app.busy() {
                    *control_flow = ControlFlow::Exit;
                    return;
                }
                let stop = rfd::MessageDialog::new()
                    .set_title("Setup is still running")
                    .set_description("Stop setup and close? Anything half-copied is removed; you can run setup again later.")
                    .set_buttons(rfd::MessageButtons::YesNo)
                    .set_parent(&window)
                    .show();
                if stop == rfd::MessageDialogResult::Yes {
                    app.cancel_setup();
                    window.set_visible(false);
                    closing_since = Some(Instant::now());
                    let (app, proxy) = (app.clone(), proxy.clone());
                    std::thread::spawn(move || {
                        let t0 = Instant::now();
                        while app.busy() && t0.elapsed() < Duration::from_secs(30) {
                            std::thread::sleep(Duration::from_millis(100));
                        }
                        let _ = proxy.send_event(UserEvent::SetupEnded);
                    });
                }
            }
            Event::UserEvent(UserEvent::SetupEnded) if closing_since.is_some() => *control_flow = ControlFlow::Exit,
            _ => {}
        }
    });
}
