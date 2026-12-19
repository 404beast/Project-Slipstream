// Builds the window/taskbar icon and the Windows manifest into the exe.
fn main() {
    println!("cargo:rerun-if-changed=launcher.rc");
    println!("cargo:rerun-if-changed=launcher.manifest");
    println!("cargo:rerun-if-changed=../../assets/branding/slipstream.ico");
    println!("cargo:rerun-if-changed=../modern/ui");
    println!("cargo:rerun-if-changed=../modern/settings_schema.json");
    println!("cargo:rerun-if-changed=../../config/slipstream-player.json");
    embed_resource::compile("launcher.rc", embed_resource::NONE).manifest_optional().unwrap();
}
