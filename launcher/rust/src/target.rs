//! The locked target, from docs/TARGET.md. Change both together.

use serde_json::{json, Value};

#[derive(Clone, Debug)]
pub struct Target {
    pub title_id: String,
    pub region: String,
    pub app_ver: String,
    pub self_bytes: u64,
    pub self_sha256: String,
    pub elf_bytes: u64,
    pub elf_sha256: String,
    pub gtvol_bytes: u64,
}

impl Target {
    pub fn locked() -> Self {
        Target {
            title_id: "BCUS98296".into(),
            region: "US".into(),
            app_ver: "01.00".into(),
            self_bytes: 8_843_160,
            self_sha256: "a6e344cc539a1e806e4af5640dc48d62b838a07a16ef3ef15e05d71e60e728a1".into(),
            elf_bytes: 22_371_400,
            elf_sha256: "fc834ef41709d38081a6aa01e5156a8295200600ae9214b87646da2f44f24f3f".into(),
            gtvol_bytes: 15_407_310_848,
        }
    }

    pub fn to_json(&self) -> Value {
        json!({
            "title_id": self.title_id, "region": self.region, "app_ver": self.app_ver,
            "self_bytes": self.self_bytes, "self_sha256": self.self_sha256,
            "elf_bytes": self.elf_bytes, "elf_sha256": self.elf_sha256,
            "gtvol_bytes": self.gtvol_bytes,
        })
    }
}
