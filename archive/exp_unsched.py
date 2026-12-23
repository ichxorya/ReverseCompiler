"""Experiment (2026-12-21): what would an exact scheduler inverse buy the lift?

For matched functions without EH (scheduled): the true source is compiled with the stock compiler (= the game's
code) and with Schedule switched off (rccl patch nosched). The game's own instructions are put into the
unscheduled order, with the unscheduled listing's line numbers, and lifted (oracle unscheduling). The standard lift
of the game's bytes is the baseline. Both are compiled and compared with the game (stepper.compare rows).

  python rc/exp_unsched.py [N] [SEED]
"""
import collections
import copy
import json
import random
import sqlite3
import sys
from pathlib import Path

from rcpath import ROOT  # noqa: E402
import capstone  # noqa: E402
import rccl  # noqa: E402
import rcpe  # noqa: E402

MD = capstone.Cs(capstone.CS_ARCH_X86, capstone.CS_MODE_64)
MD.detail = True


def game_ins(va, size):
    return list(MD.disasm(rcpe.image().read(va, size), va))


class Overlay:
    """bytes-like view of the image data with one range replaced"""
    def __init__(self, data, off, repl):
        self.d, self.o, self.r = data, off, bytes(repl)

    def __len__(self):
        return len(self.d)

    def __getitem__(self, k):
        if isinstance(k, slice):
            a, b, _ = k.indices(len(self.d))
            out = bytearray(self.d[a:b])
            lo, hi = max(a, self.o), min(b, self.o + len(self.r))
            if lo < hi:
                out[lo - a:hi - a] = self.r[lo - self.o:hi - self.o]
            return bytes(out)
        if self.o <= k < self.o + len(self.r):
            return self.r[k - self.o]
        return self.d[k]


def permute(G, A, B):
    """G: game instructions (capstone), A: stock listing Ins, B: nosched listing Ins (same multiset as A).
    -> (order: for each position in B the index in A / G) or None."""
    if len(A) != len(B):
        return None
    pos = collections.defaultdict(list)
    for i, x in enumerate(A):
        pos[x.text].append(i)
    used = collections.Counter()
    order = []
    for y in B:
        lst = pos.get(y.text)
        k = used[y.text]
        if not lst or k >= len(lst):
            return None
        order.append(lst[k])
        used[y.text] += 1
    return order


def rebuild(G, order, va):
    """the game's instructions in the new order: bytes with rip-relative displacements and rel32 call / jmp targets
    fixed for the new position -> (bytes, new offset of each position)"""
    out = bytearray()
    offs = []
    for i in order:
        g, raw = G[i]
        b = bytearray(raw)
        new = va + len(out)
        delta = g.address - new
        if delta and g.size == len(raw):
            rip = any(o.type == capstone.x86.X86_OP_MEM and o.mem.base == capstone.x86.X86_REG_RIP for o in g.operands)
            if rip and g.disp_size == 4:
                o = g.disp_offset
                v = int.from_bytes(b[o:o + 4], "little", signed=True) + delta
                b[o:o + 4] = v.to_bytes(4, "little", signed=True)
            elif (g.group(capstone.x86.X86_GRP_CALL) or g.group(capstone.x86.X86_GRP_JUMP)) and g.operands and \
                    g.operands[0].type == capstone.x86.X86_OP_IMM:
                n = g.imm_size
                o = g.imm_offset
                v = int.from_bytes(b[o:o + n], "little", signed=True) + delta
                if not -(1 << (8 * n - 1)) <= v < (1 << (8 * n - 1)):
                    return None, None
                b[o:o + n] = v.to_bytes(n, "little", signed=True)
        offs.append(len(out))
        out += b
    return bytes(out), offs


def one(addr, say=print):
    import rcbase
    import steplift
    import stepper
    import pdbfull
    va = int(addr, 16)
    sk = pdbfull.get(addr) or {}
    size = sk.get("size")
    src = rcbase.true_source(addr)
    fl = rcbase.flags_for(addr)
    if not src or not fl or not size:
        return {"addr": addr, "skip": "no source / flags / size"}
    fl = [f for f in fl if f != "/w"]
    a = rccl.compile_text(src, fl)
    b = rccl.compile_text(src, fl, patch="nosched")
    if a["rc"] or b["rc"]:
        return {"addr": addr, "skip": "true source does not build here"}
    name = None
    for k, v in a["funcs"].items():
        ins = v["ins"]
        if ins and sum(len(x.raw) for x in ins) == size and k in b["funcs"]:
            name = k
            break
    if not name:
        return {"addr": addr, "skip": "no function of the game's size in the stock listing"}
    A, B = a["funcs"][name]["ins"], b["funcs"][name]["ins"]
    code = rcpe.image().read(va, size)
    G = []
    for x in A:                                    # the game's bytes cut at the listing's instruction offsets
        g = next(MD.disasm(code[x.off:x.off + len(x.raw)], va + x.off), None)
        if g is None or g.size > len(x.raw):
            return {"addr": addr, "skip": "game bytes do not decode at the listing's offsets"}
        G.append((g, code[x.off:x.off + len(x.raw)]))
    moved = sum(1 for x, y in zip(A, B) if x.text != y.text)
    order = permute(G, A, B)
    if order is None:
        return {"addr": addr, "skip": "listings do not pair"}
    nb, offs = rebuild(G, order, va)
    if nb is None or len(nb) != size:
        return {"addr": addr, "skip": "rebuild failed"}
    # line table of the unscheduled order (the nosched listing's own line numbers)
    lt = []
    last = None
    for j, y in enumerate(B):
        if y.line is not None and y.line != last:
            lt.append([offs[j], "u", y.line])
            last = y.line
    if not lt or lt[0][0] != 0:
        lt.insert(0, [0, "u", (B[0].line or 1)])
    res = {"addr": addr, "size": size, "n": len(G), "moved": moved}
    m, img = steplift._lifter()

    def run(tag, image, lines):
        old_img, old_lines = steplift._L["img"], steplift.sk_lines
        steplift._L["img"] = image
        if lines is not None:
            steplift.sk_lines = lambda _a, _lt=lines: _lt
        try:
            u, why = steplift.unit(addr)
        finally:
            steplift._L["img"], steplift.sk_lines = old_img, old_lines
        if not u:
            res[tag] = {"error": why[:80]}
            return
        best = None
        for cfg in ([], ["fold"], ["bindf", "fold"]):
            try:
                s2, p2 = liftraise.raise_unit(addr, u[0], u[1], cfg, sk) if cfg else (u[0], u[1])
                r = stepper.compare(addr, s2, fl + ["/w"], pmap=p2)
            except Exception as ex:                    # noqa: BLE001
                r = {"error": str(ex)[:60]}
            rows = None if r.get("error") else r["rows"]
            res.setdefault(tag, {})["+".join(cfg) or "plain"] = rows
            if rows is not None and (best is None or rows < best):
                best = rows
        res[tag]["best"] = best
    run("sched", img, None)
    img2 = copy.copy(img)
    fo = None
    for b0, vs, raw, rs in img.secs:
        if b0 <= va < b0 + max(vs, rs):
            fo = va - b0 + raw
    img2.data = Overlay(img.data, fo, nb)
    try:
        img2.pe = copy.copy(img.pe)
        img2.pe.__data__ = img2.data
    except Exception:                                  # noqa: BLE001
        pass
    run("unsched", img2, lt)
    return res


def main(argv):
    n = int(argv[0]) if argv else 10
    seed = int(argv[1]) if len(argv) > 1 else 7
    import pdbfull
    db = sqlite3.connect("file:%s?mode=ro" % (ROOT / "local" / "truth" / "ours.sqlite"), uri=True)
    addrs = [r[0] for r in db.execute("select addr from items where state='submitted' and source is not null")]
    random.Random(seed).shuffle(addrs)
    out = ROOT / "runs" / "exp_unsched.jsonl"
    done = 0
    for a in addrs:
        if done >= n:
            break
        sk = pdbfull.get(a) or {}
        if not 400 <= (sk.get("size") or 0) <= 2500:
            continue
        u = rcpe.image().unwind(int(a, 16))
        if not u or u["handler_rva"]:
            continue
        r = one(a)
        print(json.dumps(r), flush=True)
        with open(out, "a", encoding="utf-8") as f:
            f.write(json.dumps(r) + "\n")
        if "skip" not in r:
            done += 1


if __name__ == "__main__":
    main(sys.argv[1:])
