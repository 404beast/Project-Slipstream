//! Test helpers: private temporary folders and fake disc dumps. No game
//! files are read or needed.

use crate::sfo;
use crate::target::Target;
use crate::util::hex;
use sha2::{Digest, Sha256};
use std::path::{Path, PathBuf};
use std::sync::atomic::{AtomicU32, Ordering};

static NEXT: AtomicU32 = AtomicU32::new(0);

pub struct TempDir(PathBuf);

impl TempDir {
    pub fn new(tag: &str) -> Self {
        let n = NEXT.fetch_add(1, Ordering::Relaxed);
        let p = std::env::temp_dir().join(format!("slipstream-launcher-test-{}-{tag}-{n}", std::process::id()));
        let _ = std::fs::remove_dir_all(&p);
        std::fs::create_dir_all(&p).unwrap();
        TempDir(p)
    }
    pub fn path(&self) -> &Path {
        &self.0
    }
}

impl Drop for TempDir {
    fn drop(&mut self) {
        let _ = std::fs::remove_dir_all(&self.0); // only folders this test made
    }
}

/// <root>/PS3_GAME/{PARAM.SFO, USRDIR/{EMAIN.SELF, [EMAIN.ELF], GT.VOL}}.
/// Returns the target that makes it 'genuine', and the ELF's bytes.
pub fn fake_disc(root: &Path, title: &str, app_ver: &str, with_elf: bool, vol_bytes: usize) -> (Target, Vec<u8>) {
    let usr = root.join("PS3_GAME").join("USRDIR");
    std::fs::create_dir_all(&usr).unwrap();
    std::fs::write(
        root.join("PS3_GAME").join("PARAM.SFO"),
        sfo::build(&[("TITLE_ID", title), ("APP_VER", app_ver), ("VERSION", "01.00"), ("TITLE", "Fake racing game"), ("CATEGORY", "DG")],
                   &[("PARENTAL_LEVEL", 3)]),
    )
    .unwrap();
    let selfb = [b"SCE\0".as_slice(), &b"fake encrypted executable".repeat(40)].concat();
    let elfb = [b"\x7fELF".as_slice(), &b"fake decrypted executable".repeat(60)].concat();
    std::fs::write(usr.join("EMAIN.SELF"), &selfb).unwrap();
    if with_elf {
        std::fs::write(usr.join("EMAIN.ELF"), &elfb).unwrap();
    }
    let vol: Vec<u8> = (0..vol_bytes).map(|i| i as u8).collect();
    std::fs::write(usr.join("GT.VOL"), vol).unwrap();
    let t = Target {
        self_bytes: selfb.len() as u64,
        self_sha256: hex(&Sha256::digest(&selfb)),
        elf_bytes: elfb.len() as u64,
        elf_sha256: hex(&Sha256::digest(&elfb)),
        gtvol_bytes: vol_bytes as u64,
        ..Target::locked()
    };
    (t, elfb)
}
