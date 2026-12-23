"""Decision census (2026-12-21): which machine-code differences remain when a matched function is rebuilt from its
bytes alone, counted by a fine signature (the game's instruction shape against ours), so that the next compiler
decision to invert is chosen by weight, not by guess.

  python rc/census.py run N [SEED] [MAXSIZE]     lift N matched functions, compile, align, record
  python rc/census.py top [K]                    the heaviest signatures with examples

Shapes: registers by class (r8/r16/r32/r64/x), memory by kind (K = read-only data in the image, G = other
rip-relative data, S = stack, M = through a register), immediates as I. An aligned row counts when the shapes or the
registers differ; unaligned runs are recorded as replace groups (game shapes | our shapes).
"""
import bisect
import collections
import difflib
import json
import random
import re
import sqlite3
import sys
from pathlib import Path

from rcpath import ROOT  # noqa: E402
import capstone  # noqa: E402
import rccl  # noqa: E402
import rcpe  # noqa: E402

OUT = ROOT / "runs" / "census.jsonl"
MD = capstone.Cs(capstone.CS_ARCH_X86, capstone.CS_MODE_64)
MD.detail = True
_R = {}
for _n in "rax rcx rdx rbx rsp rbp rsi rdi r8 r9 r10 r11 r12 r13 r14 r15".split():
    _R[_n] = "r64"
for _n in "eax ecx edx ebx esp ebp esi edi r8d r9d r10d r11d r12d r13d r14d r15d".split():
    _R[_n] = "r32"
for _n in "ax cx dx bx sp bp si di r8w r9w r10w r11w r12w r13w r14w r15w".split():
    _R[_n] = "r16"
for _n in "al cl dl bl spl bpl sil dil r8b r9b r10b r11b r12b r13b r14b r15b ah ch dh bh".split():
    _R[_n] = "r8"
_TOK = re.compile(r"[A-Za-z_$?@][\w$?@.]*|\[|\]|-?\d+|\S")


def ro_ranges():
    im = rcpe.image()
    return [(r, r + max(v, s)) for n, r, v, raw, s in im.secs if n == ".rdata"]


def game_shape(g, va0):
    """(mnemonic, [operand shapes], [registers]) of a capstone instruction of the game"""
    ops, regs = [], []
    for o in g.operands:
        if o.type == capstone.x86.X86_OP_REG:
            n = g.reg_name(o.reg)
            ops.append("x" if n.startswith(("xmm", "ymm")) else _R.get(n, n))
            regs.append(n)
        elif o.type == capstone.x86.X86_OP_IMM:
            ops.append("L" if (g.group(capstone.x86.X86_GRP_JUMP) or g.group(capstone.x86.X86_GRP_CALL)) else "I")
        elif o.type == capstone.x86.X86_OP_MEM:
            b = g.reg_name(o.mem.base) if o.mem.base else None
            if b == "rip":
                t = g.address + g.size + o.mem.disp - rcpe.image().base
                ops.append("K" if any(a <= t < e for a, e in ro_ranges()) else "G")
            elif b in ("rsp", "rbp"):
                ops.append("S")
                regs.append(b)
            else:
                ops.append("M")
                regs += [x for x in (b, g.reg_name(o.mem.index) if o.mem.index else None) if x]
    return g.mnemonic, ops, regs


def our_shape(text):
    """the same from a listing line (MASM syntax)"""
    t = text.strip()
    mn = t.split(" ", 1)[0]
    rest = t[len(mn):].strip()
    ops, regs = [], []
    depth, cur, parts = 0, "", []
    for ch in rest:
        if ch == "[":
            depth += 1
        elif ch == "]":
            depth -= 1
        if ch == "," and depth == 0:
            parts.append(cur)
            cur = ""
        else:
            cur += ch
    if cur.strip():
        parts.append(cur)
    for p in parts:
        p = p.strip()
        pl = p.lower()
        if "[" in p or " ptr " in pl or pl.startswith(("offset ", "flat:")) or "$[" in p:
            inner = p[p.find("[") + 1:p.rfind("]")] if "[" in p else ""
            rs = [x for x in re.findall(r"[a-z0-9]+", inner.lower()) if x in _R or x.startswith("xmm")]
            if "$[" in p or (rs and rs[0] in ("rsp", "rbp")):
                ops.append("S")
                regs += rs[:1]
            elif rs:
                ops.append("M")
                regs += rs
            elif "__real@" in p or "__xmm@" in p or "__mask@" in p or "??_C@" in p or "__ymm@" in p:
                ops.append("K")
            else:
                ops.append("G")
        elif pl in _R:
            ops.append(_R[pl])
            regs.append(pl)
        elif pl.startswith(("xmm", "ymm")):
            ops.append("x")
            regs.append(pl)
        elif re.match(r"^-?\d+$|^[0-9a-f]+h$", pl):
            ops.append("I")
        elif pl.startswith(("$ln", "short ")) or mn.startswith("j") or mn == "call":
            ops.append("L")
        elif pl.startswith("offset") or pl.startswith("flat"):
            ops.append("G")
        else:
            ops.append("G" if mn in ("lea",) else "L" if mn in ("jmp", "call") else "G")
    if mn in ("lea",) and len(ops) == 2 and ops[1] == "G" and "OFFSET" in text:
        ops[1] = "G"
    return mn, ops, regs


_ALIAS = {"je": "je", "jz": "je", "jne": "jne", "jnz": "jne", "ret": "ret", "retn": "ret", "npad": "nop"}


def sig(mn, ops):
    return "%s %s" % (_ALIAS.get(mn, mn), ",".join(ops))


def one(addr, configs=(("bindf", "fold"), ())):
    import rcbase
    import pdbfull
    import steplift
    va = int(addr, 16)
    sk = pdbfull.get(addr) or {}
    size = sk.get("size")
    fl = rcbase.flags_for(addr)
    if not size or not fl:
        return {"addr": addr, "skip": "no size / flags"}
    u, why = steplift.unit(addr)
    if not u:
        return {"addr": addr, "skip": "nolift " + why[:40]}
    G = list(MD.disasm(rcpe.image().read(va, size), va))
    gs = [game_shape(g, va) for g in G]
    best = None
    for cfg in configs:
        try:
            s2, _p = liftraise.raise_unit(addr, u[0], u[1], list(cfg), sk) if cfg else (u[0], u[1])
        except Exception:                              # noqa: BLE001
            continue
        r = rccl.compile_text(s2, [f for f in fl if f != "/w"] + ["/w"])
        if r["rc"]:
            continue
        nm = rccl.pick(r["funcs"], "FUN_%x" % va) or rccl.pick(r["funcs"], addr[2:])
        if not nm:
            continue
        O = r["funcs"][nm]["ins"]
        os_ = [our_shape(x.text) for x in O]
        a = [sig(m, o) for m, o, _ in gs]
        b = [sig(m, o) for m, o, _ in os_]
        sm = difflib.SequenceMatcher(None, a, b, autojunk=False)
        rows, recs = 0, []
        for tag, i1, i2, j1, j2 in sm.get_opcodes():
            if tag == "equal":
                for k in range(i2 - i1):
                    if gs[i1 + k][2] != os_[j1 + k][2]:
                        rows += 1
                        recs.append(("reg", a[i1 + k], "%s -> %s" % (" ".join(gs[i1 + k][2]), " ".join(os_[j1 + k][2]))))
            else:
                rows += max(i2 - i1, j2 - j1)
                recs.append(("shape", " ; ".join(a[i1:i2]), " ; ".join(b[j1:j2])))
        if best is None or rows < best["rows"]:
            best = {"addr": addr, "size": size, "n": len(G), "rows": rows, "cfg": "+".join(cfg) or "plain", "recs": recs,
                    "eh": rcpe.has_cxx_eh(va)}
    return best or {"addr": addr, "skip": "nobuild"}


def run(n, seed=11, maxsize=900):
    import pdbfull
    db = sqlite3.connect("file:%s?mode=ro" % (ROOT / "local" / "truth" / "ours.sqlite"), uri=True)
    addrs = [r[0] for r in db.execute("select addr from items where state='submitted' and source is not null")]
    random.Random(seed).shuffle(addrs)
    done = 0
    for a in addrs:
        if done >= n:
            break
        sk = pdbfull.get(a) or {}
        if not 120 <= (sk.get("size") or 0) <= maxsize:
            continue
        try:
            r = one(a)
        except Exception as ex:                        # noqa: BLE001
            r = {"addr": a, "skip": "error %s" % str(ex)[:60]}
        with open(OUT, "a", encoding="utf-8") as f:
            f.write(json.dumps(r) + "\n")
        if "skip" not in r:
            done += 1
            print("%s %5d B %4d ins rows %4d %s%s" % (a, r["size"], r["n"], r["rows"], r["cfg"], " EH" if r["eh"] else ""),
                  flush=True)


def top(k=40):
    rs = [json.loads(l) for l in open(OUT, encoding="utf-8")]
    ok = [r for r in rs if "skip" not in r]
    print("%d functions, %d skipped; matches from the lift alone: %d; rows total %d; instructions %d" % (
        len(ok), len(rs) - len(ok), sum(1 for r in ok if r["rows"] == 0), sum(r["rows"] for r in ok),
        sum(r["n"] for r in ok)))
    c, fn, ex = collections.Counter(), collections.defaultdict(set), {}
    for r in ok:
        for kind, g, o in r["recs"]:
            key = (kind, g, o) if kind == "shape" else (kind, g, "")
            w = max(g.count(";") + 1, o.count(";") + 1) if kind == "shape" else 1
            c[key] += w
            fn[key].add(r["addr"])
            ex.setdefault(key, (r["addr"], o))
    for (kind, g, o), w in c.most_common(k):
        print("%5d rows %3d fns  %-5s game: %-60s ours: %s   e.g. %s" % (w, len(fn[(kind, g, o)]), kind, g[:60],
                                                                         (o or ex[(kind, g, o)][1])[:60], ex[(kind, g, o)][0]))


if __name__ == "__main__":
    if sys.argv[1] == "run":
        run(int(sys.argv[2]), int(sys.argv[3]) if len(sys.argv) > 3 else 11, int(sys.argv[4]) if len(sys.argv) > 4 else 900)
    else:
        top(int(sys.argv[2]) if len(sys.argv) > 2 else 40)
