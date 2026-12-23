#!/usr/bin/env python3
"""rcconst: corpus scan of the game for callee-saved xmm registers that hold nothing but a constant.

The allocator keeps a constant in a callee-saved register only when that pays (rc_passes.md section 12): one load
and fewer than 4 uses outside loops is given up, unless the candidate cannot be folded. This scan lists the game's
functions by (loads, uses, uses inside a loop) per constant register, so the rule can be checked against the whole
game and the exceptions can be read in their solved sources.

  python rc/rcconst.py scan [--target 0x142c48f30]      -> runs/const/scan.jsonl + summary
  python rc/rcconst.py show [--target 0xVA] [--loads 1] [--uses 2] [--solved] [--n 30]
"""
import collections
import json
import re
import sqlite3
import struct
import sys
from pathlib import Path

import rcpe

from capstone import Cs, CS_ARCH_X86, CS_MODE_64

from rcpath import ROOT  # noqa: E402
OUT = ROOT / "runs" / "const"

_LOAD = re.compile(rb"\xf3\x0f\x10[\x35\x3d]|\xf3\x44\x0f\x10[\x05\x0d\x15\x1d\x25\x2d\x35\x3d]")
_XMM = re.compile(r"xmm(\d+)")
_RIP = re.compile(r"\[rip ([+-]) (0x[0-9a-f]+)\]")
_MOVS = ("movss", "movsd", "movaps", "movups", "movdqa", "movdqu", "movapd", "movupd")


def _text(img):
    for name, rva, vsz, raw, rsz in img.secs:
        if name == ".text":
            return img.base + rva, img.b[raw:raw + rsz]
    raise SystemExit("no .text")


def _root(img, rf, memo):
    """the primary runtime-function record of the function a chunk belongs to (chained unwind info followed)"""
    path = []
    cur = rf
    while cur not in memo:
        path.append(cur)
        o = img.off(cur[2] & ~1)
        vf, _prolog, ncodes, _fr = struct.unpack_from("<BBBB", img.b, o)
        if not (vf >> 3) & 4:
            memo[cur] = cur
            break
        q = o + 4 + ((ncodes + 1) & ~1) * 2
        nxt = struct.unpack_from("<III", img.b, q)
        if nxt == cur or len(path) > 64:
            memo[cur] = cur
            break
        cur = nxt
    root = memo[cur]
    for c in path:
        memo[c] = root
    return root


def _functions(img):
    """{root record: [chunk records]} for the whole image"""
    memo = {}
    out = collections.defaultdict(list)
    for rf in img.rf:
        out[_root(img, rf, memo)].append(rf)
    return out


def _hits(img):
    tva, tb = _text(img)
    out = set()
    for m in _LOAD.finditer(tb):
        va = tva + m.start()
        rf = img.runtime_function(va)
        if rf:
            out.add(rf)
    return out


def _fn(img, md, chunks):
    ins = []
    for rf in sorted(chunks):
        b, e = img.base + rf[0], img.base + rf[1]
        for i in md.disasm(img.read(b, e - b), b):
            ins.append((i.address, i.size, i.mnemonic, i.op_str))
    begin, end = ins[0][0], ins[-1][0] + ins[-1][1]
    spans = [(img.base + rf[0], img.base + rf[1]) for rf in chunks]
    back = []
    for a, sz, mn, ops in ins:
        if mn.startswith("j") and ops.startswith("0x"):
            t = int(ops, 16)
            if t <= a and any(b <= t < e for b, e in spans):
                back.append((t, a))
    regs = {}
    for a, sz, mn, ops in ins:
        parts = [p.strip() for p in ops.split(",")]
        for k, p in enumerate(parts):
            for m in _XMM.finditer(p):
                n = int(m.group(1))
                if n < 6:
                    continue
                d = regs.setdefault(n, {"loads": [], "writes": 0, "uses": [], "saves": 0, "restores": 0})
                mem = "[" in p
                if k == 0 and not mem:
                    src = parts[1] if len(parts) > 1 else ""
                    r = _RIP.search(src)
                    if mn in _MOVS and r:
                        tgt = a + sz + (int(r.group(2), 16) if r.group(1) == "+" else -int(r.group(2), 16))
                        d["loads"].append((a, tgt))
                    elif mn in _MOVS and "[rsp" in src or mn in _MOVS and "[r11" in src or mn in _MOVS and "[rbp" in src:
                        d["restores"] += 1
                    else:
                        d["writes"] += 1
                        if mn not in _MOVS and not mn.startswith("cvt") and not mn.startswith("xor"):
                            d["uses"].append(a)                  # two-address form: the destination is read too
                elif k == 0 and mem:
                    pass
                else:
                    if len(parts) > 1 and "[" in parts[0] and mn in ("movaps", "movdqa") and ("rsp" in parts[0] or "rbp" in parts[0] or "r11" in parts[0] or "rax" in parts[0]):
                        d["saves"] += 1                          # callee-saved save: always the aligned 16-byte store
                    else:
                        d["uses"].append(a)
    return begin, end, back, regs


def scan(target=None):
    img = rcpe.image()
    md = Cs(CS_ARCH_X86, CS_MODE_64)
    fns = _functions(img)
    memo = {}
    roots = {_root(img, rf, memo) for rf in _hits(img)}
    OUT.mkdir(parents=True, exist_ok=True)
    rows = []
    for root in roots:
        chunks = fns[root]
        begin, end, back, regs = _fn(img, md, chunks)
        for n, d in regs.items():
            if not d["loads"] or d["writes"]:
                continue                                          # not a register that only ever holds constants
            tg = sorted({t for _a, t in d["loads"]})
            if target is not None and target not in tg:
                continue
            inloop = sum(1 for u in d["uses"] if any(t <= u <= a for t, a in back))
            rows.append({"fn": "0x%x" % (img.base + root[0]), "chunks": len(chunks), "reg": n,
                         "targets": ["0x%x" % t for t in tg], "sec": _sec(img, tg[0]),
                         "loads": len(d["loads"]), "uses": len(d["uses"]), "inloop": inloop, "back": len(back),
                         "load_at": ["0x%x" % a for a, _t in d["loads"]], "use_at": ["0x%x" % u for u in d["uses"]]})
    p = OUT / ("scan_%x.jsonl" % target if target else "scan.jsonl")
    with open(p, "w", encoding="utf-8") as f:
        for r in rows:
            f.write(json.dumps(r) + "\n")
    return p, rows


def _sec(img, va):
    rva = va - img.base
    for name, r, vsz, _raw, rsz in img.secs:
        if r <= rva < r + max(vsz, rsz):
            return name
    return "?"


def _solved():
    c = sqlite3.connect(str(ROOT / "local" / "truth" / "ours.sqlite"))
    return {r[0].lower(): r[1] for r in c.execute("select addr, state from items where state in ('submitted','taken')")}


def summary(rows):
    c = collections.Counter()
    for r in rows:
        if len(r["targets"]) != 1 or r.get("sec") != ".rdata":
            continue
        kind = "loops" if r["back"] else "noloop"
        c[(kind, min(r["loads"], 3), min(r["uses"], 6), "inloop" if r["inloop"] else "flat")] += 1
    print("registers holding one constant: %d" % sum(c.values()))
    print("%-7s %-5s %-5s %-7s %s" % ("fn", "loads", "uses", "where", "count"))
    for k in sorted(c):
        print("%-7s %-5s %-5s %-7s %d" % (k[0], str(k[1]) + ("+" if k[1] == 3 else ""), str(k[2]) + ("+" if k[2] == 6 else ""), k[3], c[k]))


def main(argv):
    if not argv:
        print(__doc__)
        return 1
    tgt = int(argv[argv.index("--target") + 1], 16) if "--target" in argv else None
    if argv[0] == "scan":
        p, rows = scan(tgt)
        print("wrote", p, len(rows), "rows")
        summary(rows)
        return 0
    if argv[0] == "show":
        p = OUT / ("scan_%x.jsonl" % tgt if tgt else "scan.jsonl")
        rows = [json.loads(l) for l in open(p, encoding="utf-8")]
        loads = int(argv[argv.index("--loads") + 1]) if "--loads" in argv else None
        uses = int(argv[argv.index("--uses") + 1]) if "--uses" in argv else None
        n = int(argv[argv.index("--n") + 1]) if "--n" in argv else 30
        sv = _solved()
        k = 0
        for r in rows:
            if loads is not None and r["loads"] != loads:
                continue
            if uses is not None and r["uses"] != uses:
                continue
            if "--flat" in argv and r["inloop"]:
                continue
            if "--loops" in argv and not r["back"]:
                continue
            st = sv.get(r["fn"])
            if "--solved" in argv and not st:
                continue
            print("%s xmm%-2d loads %d uses %d inloop %d back %d %s %s load %s use %s" % (
                r["fn"], r["reg"], r["loads"], r["uses"], r["inloop"], r["back"], st or "-", ",".join(r["targets"]),
                ",".join(r["load_at"][:2]), ",".join(r["use_at"][:4])))
            k += 1
            if k >= n:
                break
        return 0
    print(__doc__)
    return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
