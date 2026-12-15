//! PS3 PARAM.SFO reader: key -> value (ints shown as decimal text).

use std::collections::HashMap;
use std::path::Path;

const DAMAGED: &str = "PARAM.SFO is damaged";

pub fn parse(data: &[u8]) -> Result<HashMap<String, String>, String> {
    if data.len() < 20 || &data[..4] != b"\0PSF" {
        return Err("not a PARAM.SFO file".into());
    }
    let u32le = |o: usize| data.get(o..o + 4).map(|b| u32::from_le_bytes([b[0], b[1], b[2], b[3]]) as usize);
    let u16le = |o: usize| data.get(o..o + 2).map(|b| u16::from_le_bytes([b[0], b[1]]) as usize);
    let key_start = u32le(8).ok_or(DAMAGED)?;
    let data_start = u32le(12).ok_or(DAMAGED)?;
    let count = u32le(16).ok_or(DAMAGED)?;
    if count > 256 || 20 + count * 16 > data.len() {
        return Err(DAMAGED.into());
    }
    let mut out = HashMap::new();
    for i in 0..count {
        let e = 20 + i * 16;
        let (koff, fmt) = (u16le(e).ok_or(DAMAGED)?, u16le(e + 2).ok_or(DAMAGED)?);
        let (dlen, doff) = (u32le(e + 4).ok_or(DAMAGED)?, u32le(e + 12).ok_or(DAMAGED)?);
        let k0 = key_start + koff;
        let rest = data.get(k0..).ok_or(DAMAGED)?;
        let k1 = rest.iter().position(|&b| b == 0).ok_or(DAMAGED)?;
        let key = String::from_utf8_lossy(&rest[..k1]).into_owned();
        let start = data_start + doff;
        let raw = data.get(start..start + dlen).unwrap_or(&[]);
        let value = if fmt == 0x0404 && raw.len() >= 4 {
            u32::from_le_bytes([raw[0], raw[1], raw[2], raw[3]]).to_string()
        } else {
            let end = raw.iter().position(|&b| b == 0).unwrap_or(raw.len());
            String::from_utf8_lossy(&raw[..end]).into_owned()
        };
        out.insert(key, value);
    }
    Ok(out)
}

pub fn read(path: &Path) -> Result<HashMap<String, String>, String> {
    let data = std::fs::read(path).map_err(|e| e.to_string())?;
    parse(&data)
}

/// Builds a minimal SFO, as the PS3 lays it out. For tests and fake dumps.
#[cfg(test)]
pub fn build(fields: &[(&str, &str)], ints: &[(&str, u32)]) -> Vec<u8> {
    let mut entries: Vec<(String, Vec<u8>, u16)> = fields
        .iter()
        .map(|(k, v)| (k.to_string(), [v.as_bytes(), &[0]].concat(), 0x0204))
        .chain(ints.iter().map(|(k, v)| (k.to_string(), v.to_le_bytes().to_vec(), 0x0404)))
        .collect();
    entries.sort_by(|a, b| a.0.cmp(&b.0));
    let (mut keys, mut datas, mut index) = (Vec::new(), Vec::new(), Vec::new());
    for (k, raw, fmt) in &entries {
        let maxlen = (raw.len() + 3) & !3;
        index.extend((keys.len() as u16).to_le_bytes());
        index.extend(fmt.to_le_bytes());
        index.extend((raw.len() as u32).to_le_bytes());
        index.extend((maxlen as u32).to_le_bytes());
        index.extend((datas.len() as u32).to_le_bytes());
        keys.extend(k.as_bytes());
        keys.push(0);
        datas.extend(raw);
        datas.resize(datas.len() + (maxlen - raw.len()), 0);
    }
    keys.resize((keys.len() + 3) & !3, 0);
    let key_start = 20 + index.len();
    let data_start = key_start + keys.len();
    let mut out = b"\0PSF".to_vec();
    for v in [0x0101u32, key_start as u32, data_start as u32, entries.len() as u32] {
        out.extend(v.to_le_bytes());
    }
    out.extend(index);
    out.extend(keys);
    out.extend(datas);
    out
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn reads_strings_and_ints() {
        let b = build(&[("TITLE_ID", "BCUS98296"), ("APP_VER", "01.00")], &[("PARENTAL_LEVEL", 3)]);
        let s = parse(&b).unwrap();
        assert_eq!(s["TITLE_ID"], "BCUS98296");
        assert_eq!(s["APP_VER"], "01.00");
        assert_eq!(s["PARENTAL_LEVEL"], "3");
    }

    #[test]
    fn rejects_other_files_and_damage() {
        assert!(parse(b"garbage").is_err());
        let mut b = build(&[("TITLE_ID", "BCUS98296")], &[]);
        b[16] = 200; // more entries than the file holds
        assert!(parse(&b).is_err());
    }
}
