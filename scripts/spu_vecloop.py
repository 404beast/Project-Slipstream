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

A second copy runs two passes at once in 256-bit registers (emit_wide). A
register that only hands a value to the next pass is no obstacle: the pair's
second pass takes it from the first. What feeds itself (counters, running sums)
is worked out one pass after the other. Reads of later passes come before the
writes of earlier ones; the copy looks on entry whether a write could hit such
a read, and leaves the loop to the one-pass copy if so.

What costs time in it is keeping values: there are three to five times more than
host registers. So its round is written twice with "newest" and "the one
before" trading names, where one round would copy each value (swapped); a long
loop is cut in two stages, not three; counters used only in addresses are plain
numbers; two neighbouring lines are read and written as one of 32 bytes; and
pairs of operations whose middle value nothing else sees become one (clamp, rfi).
Shuffle controls from a table are checked once, on entry (v_table). Every result
is the same as the one-pass copy's.

GT6_SPU_VECLOOP at run time: 2 two passes at once (default), 1 one pass, 0 off;
off without AVX2 + FMA.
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
MIN_WIDE = 24       # the same for two passes at once
STAGES = 3          # see emit_wide
LONG = 100          # operations from which a loop is cut in two: more stages keep more values than fit in registers
KEEP = 16384        # bytes of a loop's output it can put back
COST = dict(rd=8, clamp=12, rfi=16, shuft=3, fm=3, fa=3, fs=3, fma=4, fms=4, fnms=4, cuflt=8, cfltu=12, frest=8, fi=14, sumb=6, shufb=4,
            gb=8, absdb=2, clgt=3, clgth=3, selb=2, rotqbii=2, shlqbii=2)   # cycles, roughly; others 1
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
    """The vector copies of a loop body (lifted lines without the jump back)."""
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
    return [f'static __attribute__((noinline, target("avx2,fma"))) void {name}(spu_context* ctx, uint32_t left) {{',
            "    uint8_t* const ls = ctx->ls;",
            *(f"    __m128i g{r} = v_in(ctx->gpr[{r}]);" for r in used),
            *(f"    const v_shuf P{r} = v_prep(g{r});" for r in fixed),
            *([f"    if (!({' & '.join(plain)})) return;"] if plain else []),
            "    do {", *code.split("\n"), f"    }} while (W0(g{counter}) > left);",
            *(f"    ctx->gpr[{r}] = v_out(g{r});" for r in written), "}",
            *emit_wide(name, [l.strip() for l in code.split("\n")], counter, plain)]


def emit_wide(name, code, counter, plain):
    """Two passes at once, and the function that shares the passes out.

    Two passes one after the other are one long chain of operations, too long
    for the processor to start the next pair meanwhile. So the pair's work is
    cut into STAGES pieces along that chain and each round of the loop does one
    piece of each of the last STAGES pairs, as the console's own code does.
    """
    st = []             # (written register or None, operation, arguments)
    for l in code:
        m = re.fullmatch(r"(?:g(\d+) = )?v_(\w+)\((.*)\);", l)
        st.append((int(m[1]) if m[1] else None, m[2], m[3].split(", ")))
    num = range(len(st))
    last = {d: i for i, (d, _, _) in enumerate(st) if d is not None}
    src, now = [], {}   # per statement: register -> (statement that made it, from the pass before) or None: never written
    for i, (d, _, args) in enumerate(st):
        src.append({r: (now[r], 0) if r in now else (last[r], 1) if r in last else None
                    for r in map(int, re.findall(r"\bg(\d+)\b", " ".join(args)))})
        if d is not None:
            now[d] = i
    # A plain copy is the value it copies, from that many passes before: copies need no work
    copy = {i for i, (d, op, args) in enumerate(st) if op in ("ai", "rotqbii", "shlqbii") and
            (int(args[1], 0) % 8 == 0 if op != "ai" else int(args[1], 0) == 0)}
    def origin(s):
        for _ in st:
            if s is None or s[0] not in copy:
                return s
            t = src[s[0]][int(st[s[0]][2][0][1:])]
            if t is None:
                break
            s = (t[0], s[1] + t[1])
        raise ValueError("a copy of nothing")
    old = {r: origin((i, 0)) for r, i in last.items()}      # what each register holds after a pass
    src = [{r: origin(s) for r, s in v.items()} for v in src]
    num = [i for i in num if i not in copy]
    carried = sorted({r for r in range(128) if any(f"g{r}" in re.findall(r"\bg\d+\b", " ".join(a)) and r in last and
                                                   r not in {d for d, _, _ in st[:i]} for i, (_, _, a) in enumerate(st))})
    # Two operations of which nothing else sees the value between them become one:
    # a float made a clamped number and that a float again, and the two steps of one over a number
    for i in list(num):
        s = src[i].get(int(st[i][2][-1 if st[i][1] == "fi" else 0][1:])) if st[i][1] in ("cuflt", "fi") else None
        if s and st[s[0]][1] == {"cuflt": "cfltu", "fi": "frest"}[st[i][1]] and all(old[r][0] != s[0] for r in carried) and \
                sum(v is not None and v[0] == s[0] for k in num for v in src[k].values()) == 1:
            (r, t), = src[s[0]].items()
            if t and (st[i][1] == "cuflt" or src[i][int(st[i][2][0][1:])] == (t[0], t[1] + s[1])):
                src[i] = {r: (t[0], t[1] + s[1])}
                st[i] = (st[i][0], "rfi", [f"g{r}"]) if st[i][1] == "fi" else \
                    (st[i][0], "clamp", [f"g{r}", st[s[0]][2][1], st[i][2][1]])
                num.remove(s[0])
    after = {i: {s[0] for s in src[i].values() if s} for i in num}
    reach = {}
    for i in num:
        seen, todo = set(), [i]
        while todo:
            for j in after[todo.pop()] - seen:
                seen.add(j)
                todo.append(j)
        reach[i] = seen
    # what feeds itself, with everything on the way round
    group = {i: tuple(sorted({i} | {j for j in reach[i] if i in reach[j]})) for i in num if i in reach[i]}
    if any(st[i][1] == "rd" for i in group):
        raise ValueError("a running value goes through memory")

    # Values that go up by the same step every pass: counters and plain copies of them, as (counter, passes behind, plus)
    steady = {}
    def line(i):
        if i not in steady:
            steady[i] = None
            d, op, args = st[i]
            if op == "ai" and group.get(i) == (i,):
                steady[i] = (i, 0, 0)
            elif op == "ai" and i not in group:
                s = src[i][int(args[0][1:])]
                if s and (b := line(s[0])):
                    steady[i] = (b[0], b[1] + s[1], b[2] + int(args[1], 0))
        return steady[i]
    step = lambda i: int(st[i][2][-1], 0)
    # Of these only addresses are made, from the plain numbers b<i>: what they are at the end is worked out there
    quiet = {i for i in num if line(i) == (i, 0, 0) and
             all(st[k][1] in ("rd", "wr") and f"W0(g{r})" in st[k][2][0] and (st[k][1] == "rd" or st[k][2][1] != f"g{r}")
                 for k in num if k != i for r, v in src[k].items() if v and v[0] == i)}

    def parts(i):
        """The terms of an address: (C text or None, statement it comes from, passes behind, plus)."""
        for a in st[i][2][0].split(" + "):
            m = re.fullmatch(r"W0\(g(\d+)\)", a)
            s = src[i][int(m[1])] if m else None
            if not s:
                yield (a if m else f"(uint32_t)({a})"), None, 0, 0
            elif b := line(s[0]):
                yield None, b[0], b[1] + s[1], b[2]
            else:
                yield None, int(m[1]), None, 0
    # one past the most passes any address lags: from there on every one is its counter plus a constant
    peel = max([p[2] + 1 for i in num if st[i][1] in ("rd", "wr") for p in parts(i) if p[1] is not None and p[2] is not None], default=0)
    # the same for the copies: from there on every register holds what its origin made that long ago
    peel = max([peel] + [s[1] + 1 for r, s in old.items()])

    # When each statement can start, in cycles, and from that its stage and its place in the round
    needs = {i: set() if st[i][1] == "rd" and all(p[2] is not None for p in parts(i)) else after[i] for i in num}
    start, end = {}, {}
    def when(i):
        if i not in start:
            m = group.get(i, (i,))
            t = max([when(j) for k in m for j in needs[k] if j not in m], default=0)
            for k in m:
                start[k] = t
                end[k] = t + (3 if any(s and s[1] % 2 for s in src[k].values()) else 0) + sum(COST.get(st[n][1], 1) for n in m) * (2 if i in group else 1)
        return end[i]
    span = max(when(i) for i in num) + 1
    users = {i: [j for j in num if i in needs[j]] for i in num}
    for i in num:       # a read that needs nothing first waits until just before its first use
        if st[i][1] == "rd" and not needs[i] and users[i]:
            start[i] = max(0, min(start[j] for j in users[i]) - COST["rd"])
    for i in num:       # a pair writes after all of its own reads
        if st[i][1] == "wr":
            start[i] = max(start[i], 1 + max(start[j] for j in num if st[j][1] == "rd"))
    writes = [i for i in num if st[i][1] == "wr"]
    order_of = lambda i: sorted((p[1], step(p[1])) for p in parts(i) if p[1] is not None and p[2] is not None)
    # reads whose second pass is the line after the first's: one of 32 bytes
    whole = {i for i in num if st[i][1] == "rd" and [n for _, n in order_of(i)] == [16] and
             all(p[1] is None or p[2] is not None for p in parts(i))}
    for i in writes:    # and the writes together, in their order
        start[i] = max(start[j] for j in writes)
    length = -(-span // (min(STAGES, 2) if len(num) >= LONG else STAGES))
    stage = {i: start[i] // length for i in num}
    depth = max(stage.values()) + 1
    order = sorted((i for i in num if group.get(i, (i,))[0] == i), key=lambda i: (start[i] % length, i))

    # x<j>_0 is what statement j made last, x<j>_1 the time before, and so on. `at` is the newest pair j has
    # made while the text below is written, so that every use can name the right one.
    at = {i: -1 for i in num if st[i][0] is not None}
    kept = dict.fromkeys(at, 0)
    def pair(j, p):
        assert at[j] >= p, "used before it is made"
        kept[j] = max(kept[j], at[j] - p)
        return f"x{j}_{at[j] - p}"

    def value(i, r, p, t=None):
        """The operand register r of statement i in pair p: both passes, or pass t."""
        s = src[i][r]
        if s is None:
            return f"g{r}" if t is not None else f"G{r}"
        j, back = s
        if t is None:
            return f"v2_prev({pair(j, p - back // 2 - 1)}, {pair(j, p - back // 2)})" if back % 2 else pair(j, p - back // 2)
        t -= back
        return f"y{j}_{t}" if t >= 0 and i in group and j in group[i] else f"v2_{t % 2}({pair(j, p + t // 2)})"

    def address(i, t, p=None):
        """An address for pass t of pair p; without p, of the loop's first pair, before it starts."""
        out = []
        for text, j, behind, plus in parts(i):
            if text is None and behind is None:
                text = f"W0({value(i, j, p, t)})"
            elif text is None:
                text = f"b{j} + (uint32_t)({(t + 1 - behind - (0 if p is None else 2 * stage[i])) * step(j) + plus})"
            out.append(text)
        return " + ".join(out)

    def most(i, r):
        """The largest number word 0 of register r can be, where the operations alone tell; else None."""
        s = src[i][r]
        if s is None:
            return None
        d, op, args = st[s[0]]
        if op == "gb":
            return 15
        if op in ("rotqbii", "shlqbii"):
            n, m = int(args[1], 0) & 7, most(s[0], int(args[0][1:]))
            return m if m is None or n == 0 else (m << n) | ((1 << n) - 1)
        return None

    # A write must not hit what a later pass reads: the reads of the next pairs come first here. Looked at
    # once, before the loop: the distance between two steady addresses never changes, and an address from a
    # table look-up lies within the table's reach. Where that reach is not known beforehand, the largest look-up
    # is noted on the way; if it turns out that a write could have hit the table, what was written is put back.
    checks, late, noted = [], [], set()
    steps = order_of
    for w in writes:
        if len(steps(w)) != 1 or steps(w)[0][1] != 16 or any(p[1] is not None and p[2] is None for p in parts(w)):
            raise ValueError("a write does not go up by 16 every pass")
        for q in (i for i in num if st[i][1] == "rd"):
            free = [p[1] for p in parts(q) if p[1] is not None and p[2] is None]
            if not free and steps(q) == steps(w):
                checks.append(f"v_ahead({address(w, 0)}, {address(q, 0)}, {2 * depth + 2})")
            elif len(free) == 1 and not steps(q):
                table = " + ".join(p[0] for p in parts(q) if p[0])
                m = most(q, free[0])
                if m is None:
                    j = src[q][free[0]][0]
                    noted.add(j)
                    late.append(f"v_within(w{w}, wrote, {table}, v2_most(m{j}))")
                else:
                    checks.append(f"v_within({address(w, 0)}, 32 * pairs, {table}, {m}u)")
            else:
                raise ValueError("a read's address cannot be told from the writes'")

    # Two passes' writes go out as one of 32 bytes, all of the first write before the second's: the same, unless
    # one write's second line is another's first. And nothing of 32 bytes may run over the end of local store.
    checks += [f"v_next({address(a, 0)}, {address(b, 0)})" for n, a in enumerate(writes) for b in writes[n + 1:]]
    checks += [f"v_over({address(i, 0)}, 32 * pairs)" for i in sorted(whole) + writes]
    checks = list(dict.fromkeys(checks))
    # Shuffle controls that come out of a table of up to 16 lines: looked at on entry for constant bytes (0x80 and
    # up; a table with one is left to the other copies) and taken from a copy made ready for v2_shuft
    tables = {}
    for i in num:
        uses = [k for k in num for v in src[k].values() if v and v[0] == i]
        if st[i][1] == "rd" and i not in whole and uses and all(old[r][0] != i for r in carried) and \
                all(st[k][1] == "shufb" and [src[k][int(a[1:])] is not None and src[k][int(a[1:])][0] == i for a in st[k][2]] == [False, False, True] for k in uses):
            ps = list(parts(i))
            free = [p for p in ps if p[1] is not None and p[2] is None]
            m = most(i, free[0][1]) if len(free) == 1 and all(p[1] is None for p in ps if p is not free[0]) else None
            if m is not None and m < 256:
                tables[i] = (" + ".join(p[0] for p in ps if p[0]), free[0][1])
                for k in uses:
                    st[k] = (st[k][0], "shuft", st[k][2])
    tabs = list(dict.fromkeys(t for t, _ in tables.values()))
    checks += [f"!v_table(ls, {t}, t{n})" for n, t in enumerate(tabs)]
    if noted & set(group):
        raise ValueError("a table look-up by a running value")
    def turn(q, go):
        """One round of the loop, the q-th from its start, with the stages go() names."""
        out = []
        def made(j, text):
            out.append((j, [(h, f"x{j}_{h} = x{j}_{h - 1};") for h in range(9, 0, -1)]))   # cut to what is kept, below
            out.append(f"x{j}_0 = {text};")
            at[j] += 1
        for i in (i for i in order if go(stage[i]) and i not in quiet):
            d, op, args = st[i]
            p = q - stage[i]
            put = lambda i, t=None: ", ".join(value(i, int(a[1:]), p, t) if re.fullmatch(r"g\d+", a) else a if t is not None else a.replace("P", "Q")
                                              for a in st[i][2])
            if i in group:
                out += [f"const __m128i y{m}_{t} = v_{st[m][1]}({put(m, t)});" for t in (0, 1) for m in group[i]]
                for m in group[i]:
                    made(m, f"v2_two(y{m}_0, y{m}_1)")
            elif i in tables:
                made(i, "v2_two(" + ", ".join(f"t{tabs.index(tables[i][0])}[W0({value(i, tables[i][1], p, t)}) >> 4]" for t in (0, 1)) + ")")
            elif i in whole:
                made(i, f"v2_rd2({address(i, 0, p)})")
            elif op == "rd":
                made(i, f"v2_rd({address(i, 0, p)}, {address(i, 1, p)})")
            elif op != "wr":
                made(i, f"v2_{op}({put(i)})")
                if i in noted:
                    out.append(f"m{i} = _mm256_max_epu32(m{i}, x{i}_0);")
            elif i == writes[0]:
                out += [f"const __m256i s{w} = v2_sw({value(w, int(st[w][2][1][1:]), p)});" for w in writes]
                out += [f"v2_put({address(w, 0, p)}, s{w});" for w in writes]
        return out + [f"b{b} += (uint32_t)({2 * step(b)});" for b in num if line(b) == (b, 0, 0)]

    # the first rounds have only the first stages to do, the last ones only the last
    rounds = [turn(q, lambda k: k <= q) for q in range(depth - 1)] + [turn(depth - 1, lambda k: True)] + \
        [turn(depth - 1 + q, lambda k: k >= q) for q in range(1, depth)]
    if counter not in carried:
        raise ValueError("the counter is not carried")
    # the pass that always follows writes every other register before it reads it
    back = [f"ctx->gpr[{r}] = v_out(_mm_add_epi32(z{old[r][0]}, _mm_set1_epi32((int)((passes - {old[r][1]}u) * (uint32_t)({step(old[r][0])})))));"
            if old[r][0] in quiet else
            f"ctx->gpr[{r}] = v_out(v2_{1 - old[r][1] % 2}({pair(old[r][0], depth - 1 - old[r][1] // 2)}));" for r in carried]
    # The loop's own round, twice. In a round "newest" is copied to "the one before", mostly a load and a store
    # as there are far more values than host registers. The two names trade places instead, so no copy is left
    # for values kept one round, and after the second round every name is back where it was.
    def swapped(q, now):
        out, new = [], None
        for e in q:
            if not isinstance(e, str):
                new = e[0]
                for h in range(kept[new], 1, -1):
                    out.append(f"x{new}_{now.get((new, h), h)} = x{new}_{now.get((new, h - 1), h - 1)};")
                if kept[new]:
                    now[new, 0], now[new, 1] = now.get((new, 1), 1), now.get((new, 0), 0)
                continue
            if new is not None:
                if not e.startswith(f"x{new}_0 = ") or re.search(rf"\bx{new}_", e[4:]):
                    raise ValueError("a value is made from itself")
                new = None
            out.append(re.sub(r"\bx(\d+)_(\d+)\b", lambda m: f"x{m[1]}_{now.get((int(m[1]), int(m[2])), m[2])}", e))
        return out
    now = {}
    twice = [swapped(rounds[depth - 1], now), swapped(rounds[depth - 1], now)]
    if any(h != v for (_, h), v in now.items()):
        raise ValueError("the names do not come back after two rounds")
    rounds = [[l for e in q for l in ([e] if isinstance(e, str) else [t for h, t in e[1] if h <= kept[e[0]]])] for q in rounds]
    text = "\n".join([l for q in rounds for l in q] + checks + late)
    bases = sorted({int(b) for b in re.findall(r"\bb(\d+)\b", text)})
    fixed = sorted({int(r) for r in re.findall(r"\b[PQ](\d+)\b", text)})
    plainly = sorted({int(r) for r in re.findall(r"\b[gG](\d+)\b", text)} | set(fixed))
    holds = {}
    for r in carried:
        holds.setdefault(old[r], r)
    def first(j, h):
        """Pair -1 - h of statement j, from the registers as the loop finds them."""
        a, b = (f"v_in(ctx->gpr[{holds[j, n]}])" if (j, n) in holds else "_mm_setzero_si128()" for n in (2 * h + 1, 2 * h))
        return f"v2_two({a}, {b})"
    block = lambda ls: ["    {", *(f"        {l}" for l in ls), "    }"]
    return [f'static __attribute__((noinline, target("avx2,fma"))) void {name}_2(spu_context* ctx) {{',
            "    uint8_t* const ls = ctx->ls;",
            f"    uint32_t pairs = (ctx->gpr[{counter}]._u32[0] - 1) / 2;",
            *(f"    const __m128i g{r} = v_in(ctx->gpr[{r}]);" for r in plainly),
            *(f"    const __m256i G{r} = v2_all(g{r});" for r in plainly if re.search(rf"\bG{r}\b", text)),
            *(f"    const v_shuf P{r} = v_prep(g{r}); const v2_shuf Q{r} = v2_prep(P{r});" for r in fixed),
            *([f"    if (!({' & '.join(plain)})) return;"] if plain else []),
            *(["    const uint32_t passes = 2 * pairs;"] if quiet else []),
            *(f"    const __m128i z{i} = v_in(ctx->gpr[{st[i][0]}]);" for i in sorted(quiet)),
            *(f"    uint32_t b{b} = ctx->gpr[{st[b][0]}]._u32[0];" for b in bases),
            *(f"    __m128i t{n}[16];" for n in range(len(tabs))),
            f"    if (pairs < {depth}" + "".join(f"\n        || {c}" for c in checks) + ") return;",
            *(["    const uint32_t wrote = 32 * pairs;",
               *(f"    const uint32_t w{w} = V_AT({address(w, 0)}); uint8_t old{w}[{KEEP}];" for w in writes),
               f"    if (wrote > {KEEP}" + "".join(f" || w{w} + wrote > SPU_LS_SIZE" for w in writes) + ") return;",
               *(f"    memcpy(old{w}, ls + w{w}, wrote);" for w in writes),
               *(f"    __m256i m{j} = _mm256_setzero_si256();" for j in sorted(noted))] if late else []),
            *(f"    __m256i " + ", ".join(f"x{j}_{h} = {first(j, h)}" for h in range(kept[j] + 1)) + ";" for j in sorted(kept) if j not in quiet),
            *(l for q in rounds[:depth - 1] for l in block(q)),
            f"    pairs -= {depth - 1};", "    if (pairs & 1)", *block(rounds[depth - 1]),
            "    for (pairs /= 2; pairs; pairs--) {", *(l for q in twice for l in block(q)), "    }",
            *(l for q in rounds[depth:] for l in block(q)),
            *([f"    if ({' || '.join(late)}) {{", *(f"        memcpy(ls + w{w}, old{w}, wrote);" for w in writes),
               "        return;", "    }"] if late else []),
            *(f"    {l}" for l in back), "}",
            f"static void {name}_run(spu_context* ctx) {{",
            f"    const uint32_t n = ctx->gpr[{counter}]._u32[0];",
            f"    if (n >= {MIN_WIDE} && g_gt6_spu_vecloop >= 2) {{"
            + (f" {name}(ctx, n - {peel});" if peel else "") + f" {name}_2(ctx); }}",
            f"    if (ctx->gpr[{counter}]._u32[0] > 1) {name}(ctx, 1);", "}"]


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
                              f"        if ((int32_t)ctx->gpr[{counter}]._u32[0] >= {MIN_PASSES} && GT6_VL_ON()) {fn}_run(ctx); {MARK}",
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
