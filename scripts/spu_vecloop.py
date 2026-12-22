#!/usr/bin/env python3
"""Run hot self-looping blocks of lifted SPU code as vector code.

Each entry of "spu_vec_loops" in config/targets.json is [image directory,
block address, counter register, [control registers]]: a lifted block that jumps back to its own
start until the counter, lowered by one each pass, reaches zero. This adds a
copy of the loop in which the SPU registers are __m128i locals and each
operation is its vector form (src/gt6_spu_vec.h), and a call to it at the top
of the block. The copy runs every pass but the last; the lifted block does
the last one and goes on as it always did. The last element names the shuffle
control registers that hold constant bytes (0xFF, 0x80); the copy looks at the
others on entry and leaves the whole loop to the lifted block if one does too.

The copy is made from the user's own lifted file, so nothing taken from the
game is in this repo. A statement the script does not know is an error.

GT6_SPU_VECLOOP at run time: 1 on (default), 0 off; off without AVX2 + FMA.
Only with the local-store probes compiled out (SPU_LS_NO_PROBES, the default).
Run after every SPU lift or --chain, after spu_region.py.

    python scripts/spu_vecloop.py            # patch (idempotent)
    python scripts/spu_vecloop.py --check    # report, change nothing
    python scripts/spu_vecloop.py --restore  # undo
"""
import re
import sys
from pathlib import Path

GEN = Path(__file__).resolve().parent.parent / "generated" / "spu_lifted"
HEADER = "../../../src/gt6_spu_vec.h"
MARK = "/* spu_vecloop */"
BEGIN = "/* spu_vecloop begin */"
END = "/* spu_vecloop end */"
MIN_PASSES = 8      # below this, setting up costs more than it saves
R = r"ctx->gpr\[(\d+)\]"
TWO = "fm fa fs fi a ah sfh avgb absdb clgt clgth sumb".split()
THREE = "fma fms fnms selb shufb".split()
IMM = "ai rotqbii shlqbii rotqbyi cuflt cfltu".split()
ONE = "gb frest".split()
ADDR = rf"({R}\._u32\[0\](?: \+ (?:{R}\._u32\[0\]|-?(?:0x[0-9A-Fa-f]+|\d+)))?)"


def _addr(text):
    return re.sub(R + r"\._u32\[0\]", r"W0(g\1)", text)


def translate(line):
    """One lifted statement -> (C text, written register or None)."""
    s = line.strip()
    if not s or re.fullmatch(r"/\*.*\*/;?", s):
        return "", None
    m = re.fullmatch(rf"{R} = spu_(\w+)\((.*)\);", s)
    if m:
        d, op, args = int(m.group(1)), m.group(2), m.group(3)
        if op == "ls_read128" and (a := re.fullmatch(rf"ctx, {ADDR}", args)):
            return f"g{d} = v_rd({_addr(a.group(1))});", d
        parts = args.split(", ")
        n = 3 if op in THREE else 2 if op in TWO or op in IMM else 1 if op in ONE else 0
        regs = parts[:-1] if op in IMM else parts
        if n == len(parts) and all(re.fullmatch(R, p) for p in regs) and \
                (op not in IMM or re.fullmatch(r"-?(?:0x[0-9A-Fa-f]+|\d+)", parts[-1])):
            return f"g{d} = v_{op}({re.sub(R, r'g\1', args)});", d
    m = re.fullmatch(rf"spu_ls_write128\(ctx, {ADDR}, {R}\);", s)
    if m:
        return f"v_wr({_addr(m.group(1))}, g{m.groups()[-1]});", None
    raise ValueError(f"unknown statement: {s}")


def emit(name, body, counter, constants):
    """The vector copy of a loop body (lifted lines without the jump back)."""
    if sum(l.strip() == f"ctx->gpr[{counter}] = spu_ai(ctx->gpr[{counter}], -1);" for l in body) != 1 or \
            sum(re.match(rf"\s*ctx->gpr\[{counter}\]\S* = ", l) is not None for l in body) != 1:
        raise ValueError(f"register {counter} is not lowered by one exactly once per pass")
    done = [t for t in map(translate, body) if t[0]]
    code = "\n".join("        " + t for t, _ in done)
    written = sorted({w for _, w in done if w is not None})
    used = sorted({int(r) for r in re.findall(r"\bg(\d+)\b", code)})
    # a shuffle whose control register the loop never writes has its masks worked out once
    fixed = sorted({int(r) for r in re.findall(r"v_shufb\(g\d+, g\d+, g(\d+)\)", code)} - set(written))
    for r in fixed:
        p, z = ("p", "") if r in constants else ("z", "z")
        code = re.sub(rf"v_shufb\((g\d+), \1, g{r}\)", rf"v_shufs{z}(\1, P{r})", code)
        code = re.sub(rf"v_shufb\((g\d+), (g\d+), g{r}\)", rf"v_shuf{p}(\1, \2, P{r})", code)
    plain = [f"v_nok(P{r})" for r in fixed if r not in constants]
    used = [r for r in used if re.search(rf"\bg{r}\b", code) or r in fixed]
    return [f'static __attribute__((noinline, target("avx2,fma"))) void {name}(spu_context* ctx) {{',
            "    uint8_t* const ls = ctx->ls;",
            *(f"    __m128i g{r} = v_in(ctx->gpr[{r}]);" for r in used),
            *(f"    const v_shuf P{r} = v_prep(g{r});" for r in fixed),
            *([f"    if (!({' & '.join(plain)})) return;"] if plain else []),
            "    do {", *code.split("\n"), f"    }} while (W0(g{counter}) > 1);",
            *(f"    ctx->gpr[{r}] = v_out(g{r});" for r in written), "}"]


def strip(text):
    out, skip = [], False
    for l in text.split("\n"):
        if l == BEGIN:
            skip = True
        elif l == END:
            skip = False
        elif not skip and MARK not in l:
            out.append(l)
    return out


def patch(text, image, loops):
    lines = strip(text)
    if not loops:
        return "\n".join(lines)
    block = [BEGIN, "#ifdef SPU_LS_NO_PROBES", f'#include "{HEADER}"',
             "extern volatile int g_gt6_spu_vecloop;", "int gt6_spu_vecloop_init(void);",
             "#define GT6_VL_ON() (g_gt6_spu_vecloop >= 0 ? g_gt6_spu_vecloop : gt6_spu_vecloop_init())"]
    for addr, counter, constants in loops:
        head, label = f"void gt6_{image}_spu_func_{addr:08X}(spu_context* ctx) {{", f"loc_{addr:08X}"
        if lines.count(head) != 1:
            raise ValueError(f"block {addr:#x}: function not found")
        i = lines.index(head)
        back = f"        if (ctx->gpr[{counter}]._u32[0] != 0) goto {label};"
        end = next((k for k in range(i, len(lines)) if lines[k] == "}"), len(lines))
        if f"{label}:" not in lines[i + 1:i + 3] or back not in lines[i:end]:
            raise ValueError(f"block {addr:#x}: not a loop on register {counter}")
        start, stop = lines.index(f"{label}:", i), lines.index(back, i)
        fn = f"gt6_vl_{image}_{addr:08X}"
        try:
            block += emit(fn, [l for l in lines[start + 1:stop] if "/* spu_native_patch */" not in l], counter, constants)
        except ValueError as e:
            raise ValueError(f"block {addr:#x}: {e}") from None
        lines[i + 1:i + 1] = [f"#ifdef SPU_LS_NO_PROBES {MARK}",
                              f"        if ((int32_t)ctx->gpr[{counter}]._u32[0] >= {MIN_PASSES} && GT6_VL_ON()) {fn}(ctx); {MARK}",
                              f"#endif {MARK}"]
    block += ["#endif", END]
    at = max(i for i, l in enumerate(lines[:40]) if l.startswith("#include")) + 1
    while "/* spu_native_patch */" in lines[at]:   # that script's declarations come first, whichever ran last
        at += 1
    return "\n".join(lines[:at] + block + lines[at:])


def main():
    import target
    mode = sys.argv[1] if len(sys.argv) > 1 else ""
    by_image = {}
    for image, addr, counter, constants in target.TARGET.get("spu_vec_loops", []):
        by_image.setdefault(image, []).append((int(addr, 16), counter, constants))
    bad = 0
    for image in sorted(set(by_image) | {d.name for d in GEN.glob("*") if d.is_dir()}):
        src = GEN / image / "spu_recomp.c"
        if not src.exists():
            continue
        text = src.read_text(encoding="utf-8")
        loops = [] if mode == "--restore" else by_image.get(image, [])
        if not loops and BEGIN not in text:
            continue
        try:
            new = patch(text, image, loops)
        except ValueError as e:
            bad = 1
            print(f"  {image}: NOT patched: {e}")
            continue
        if mode == "--check":
            print(f"  {image}: {'patched' if new == text else 'needs patching'} ({len(loops)} loops)")
        else:
            if new != text:
                src.write_text(new, encoding="utf-8", newline="\n")
            print(f"  {image}: {len(loops)} loops" if loops else f"  {image}: restored")
    return bad


if __name__ == "__main__":
    sys.exit(main())
