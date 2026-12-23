#!/usr/bin/env python3
"""rcwrap: where the compiler saves callee-saved registers LATE (shrink wrapping), recorded inside the real compiler.

The rule, read from the compiler (MscShrinkWrap and its helpers; text in docs/compiler/rc_passes.md section 11):
  1. candidates: callee-saved registers the function uses (only with loops, optimise for speed);
  2. a block "needs" a register when one of its instructions names it; the need is copied up the immediate-dominator
     chain for as long as the using block post-dominates the ancestor (saving there costs no path anything);
  3. the register's region = blocks that lie after some needing block AND before some needing block;
  4. the save goes to the region's entry block; several entries, or an entry on an edge, add the register to the
     nearest common dominator and the whole computation repeats.

This tool records every step for one function compiled under the tracer (rctrace) and says, per register, where the
save went and what stopped it from going higher.

    python rc/rcwrap.py ADDR [--src FILE] [--flags "..."] [--reg xmm14,xmm13] [--json FILE]
    python rc/rcwrap.py ADDR [--src FILE] --blocks 28-36      the blocks as the pass saw them
"""
import struct
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
import rccl  # noqa: E402
import rccmp  # noqa: E402
import rccoff  # noqa: E402
import rcil  # noqa: E402
import rcwhy  # noqa: E402

REGIDS = list(range(1, 17)) + list(range(0x90, 0xa0))


def bitname(b):
    return rcil.R64[b] if b < 16 else "xmm%d" % (b - 16)


def idname(rid):
    return rcil.R64[rid - 1] if rid <= 16 else "xmm%d" % (rid - 0x90)


def bits(m):
    return [b for b in range(32) if m >> b & 1]


class Wrap(rcwhy.Why):
    def __init__(self, target, **kw):
        super().__init__(target, **kw)
        self.wr = None
        self._ws = {}
        t = self.t
        t.on("MscShrinkWrap", enter=self._sw_in, leave=self._sw_out)
        t.on("MscBuildIDomTree", enter=lambda t, c: 1, leave=self._idom)
        t.on("MdmAddToGenSet", enter=self._gen_in, leave=self._gen_out)
        t.on("MscSWGatherLiveness", enter=self._gather_in, leave=self._gathered)
        t.on("MscSWSaveRestoreLoc", enter=self._loc_in, leave=self._loc_out)
        t.on("MscExpandSaveLoc", enter=self._exp_in, leave=self._exp_out)
        t.on("MdmGenRegSave", enter=self._gensave)

    # ---- reading the flow graph
    def _blocks(self, func):
        t = self.t
        b = t.u32(t.u32(func + 8))
        out, seen = [], set()
        while b and b not in seen:
            seen.add(b)
            raw = t.mem(b, 0xbc)
            u = lambda o: struct.unpack_from("<I", raw, o)[0]          # noqa: E731
            d = {"p": b, "num": u(0xb8), "first": u(0x1c), "last": u(0x20), "mask": u(0x24), "rin": u(0x28),
                 "rout": u(0x2c), "dom": u(0x9c), "pdom": u(0xa0), "preds": [], "succs": []}
            a = u(8)
            while a and len(d["preds"]) < 4096:
                d["preds"].append(t.u32(a + 8))
                a = t.u32(a + 4)
            a = u(0xc)
            while a and len(d["succs"]) < 4096:
                d["succs"].append(t.u32(a + 0xc))
                a = t.u32(a)
            out.append(d)
            b = u(0)
        return out

    def _bitset(self, bv, n):
        if not bv:
            return None
        try:
            raw = self.t.mem(self.t.u32(bv), ((n >> 6) + 1) * 8)
        except MemoryError:
            return None
        return [i for i in range(n + 1) if raw[i >> 3] >> (i & 7) & 1]

    def _instrs(self, d):
        """instruction tuples of a block: from its first tuple up to (not including) its last"""
        t, out, p, n = self.t, [], d["first"], 0
        while p and p != d["last"] and n < 50000:
            b = t.mem(p, 0x10)
            if b[0xd] & 1:
                out.append(p)
            p = struct.unpack_from("<I", b, 4)[0]
            n += 1
        return out

    def _masks(self, func):
        t = self.t
        b = t.u32(t.u32(func + 8))
        out, n = {}, 0
        while b and n < 100000:
            raw = t.mem(b, 0xbc)
            out[struct.unpack_from("<I", raw, 0xb8)[0]] = struct.unpack_from("<I", raw, 0x24)[0]
            b = struct.unpack_from("<I", raw, 0)[0]
            n += 1
        return out

    def _lists(self, base):
        t = self.t
        raw = t.mem(base, 0xa0 * 4)
        out = {}
        for rid in REGIDS:
            p = struct.unpack_from("<I", raw, rid * 4)[0]
            lst = []
            while p and len(lst) < 64:
                nxt, blk, _x, arc = struct.unpack("<IIII", t.mem(p, 0x10))
                e = {"blk": self._num.get(blk) if blk else None}
                if arc:
                    e["arc"] = (self._num.get(t.u32(arc + 8)), self._num.get(t.u32(arc + 0xc)))
                lst.append(e)
                p = nxt
            if lst:
                out[rid] = lst
        return out

    # ---- hooks
    def _mine(self, t, func=None):
        st = self._ws.get(t.tid)
        if st is None or (func is not None and st["func"] != func):
            return None
        return st

    def _sw_in(self, t, c):
        if self.rec is None or c.ecx != self.rec.get("func") or self.wr is not None:
            return None
        self._ws[t.tid] = {"func": c.ecx, "idom": 0, "gather": False}
        self.wr = {"cand": 0, "gen": [], "blocks": None, "iters": [], "expand": [], "saves": [], "done": False}
        return 1

    def _sw_out(self, t, c, saved):
        if saved and self._mine(t):
            self.wr["done"] = True
            del self._ws[t.tid]

    def _idom(self, t, c, saved):
        st = self._mine(t)
        if st is not None:
            st["idom"] = c.eax

    def _gather_in(self, t, c):
        st = self._mine(t, c.ecx)
        if st is None:
            return None
        st["gather"] = True
        self.wr["cand"] = t.arg(c, 0)
        return c.ecx

    def _gen_in(self, t, c):
        st = self._mine(t)
        if st is None or not st["gather"]:
            return None
        return (c.ecx, c.edx, t.u32(c.edx + 0x24))

    def _gen_out(self, t, c, saved):
        if saved is None or self.wr is None:
            return
        tup, blk, before = saved
        added = t.u32(blk + 0x24) & ~before
        if added:
            self.wr["gen"].append((tup, blk, added))

    def _gathered(self, t, c, func):
        st = self._mine(t)
        if st is None or func is None:
            return
        st["gather"] = False
        bl = self._blocks(func)
        self._num = {d["p"]: d["num"] for d in bl}
        mx = max((d["num"] for d in bl), default=0)
        try:
            ar = struct.unpack("<%dI" % (mx + 1), t.mem(st["idom"], 4 * (mx + 1))) if st["idom"] else None
        except MemoryError:
            ar = None
        for d in bl:
            d["idom"] = self._num.get(ar[d["num"]]) if ar else None
            d["pdoms"] = self._bitset(d["pdom"], mx)
            d["doms"] = self._bitset(d["dom"], mx)
            d["ins"] = self._instrs(d)
            d["preds"] = [self._num.get(x) for x in d["preds"]]
            d["succs"] = [self._num.get(x) for x in d["succs"]]
        self.wr["blocks"] = bl
        self.wr["gen"] = [(tp, self._num.get(b), m) for tp, b, m in self.wr["gen"]]
        il = self.il                                          # the instructions as they stand at this point
        il.reset()
        txt = {}
        try:
            for r in il.read(func):
                if r["fl"] & 1:
                    txt[r["p"]] = il.text([r])[0].strip()
        except MemoryError:
            pass
        self.wr["il"] = txt

    def _loc_in(self, t, c):
        st = self._mine(t, c.ecx)
        if st is None:
            return None
        return (c.ecx, c.edx, t.arg(c, 0))

    def _loc_out(self, t, c, saved):
        if saved is None or self.wr is None:
            return
        func, sv, rs = saved
        self.wr["iters"].append({"mask": self._masks(func), "save": self._lists(sv), "restore": self._lists(rs)})

    def _exp_in(self, t, c):
        st = self._mine(t, c.ecx)
        if st is None:
            return None
        a = [t.arg(c, i) for i in range(3)]
        reg = a[2] if a[2] in REGIDS else a[1]
        return (a[0], reg)

    def _exp_out(self, t, c, saved):
        if saved is None or self.wr is None:
            return
        lists, reg = saved
        try:
            blk = self._num.get(t.u32(t.u32(lists + 4 * reg) + 4))
        except MemoryError:
            blk = None
        self.wr["expand"].append({"iter": len(self.wr["iters"]) - 1, "reg": reg, "blk": blk, "ret": c.eax})

    def _gensave(self, t, c):
        st = self._mine(t)
        if st is not None:
            self.wr["saves"].append((c.edx, t.arg(c, 0)))


# ---------------------------------------------------------------------------------------------------------------
def record(src, flags, va, size, target=None):
    """one traced compile -> {"ok", "wr": the shrink-wrap record, "fin", "O", "rows", "res"}"""
    G = rccmp.game(va, size)
    fl = [f for f in flags if f != "/w"] + ["/w"]
    if not target:
        r0 = rccl.compile_text(src, fl)
        if r0["rc"]:
            return {"ok": False, "err": (r0["out"] or "")[-600:]}
        target = rcwhy.pick_target(r0["funcs"], G, va)
        if not target:
            return {"ok": False, "err": "target function not found in the listing"}
    w = Wrap(target)
    r = w.t.run(src, fl, want_obj=True)
    if r["rc"] or not r.get("obj") or target not in r["funcs"]:
        return {"ok": False, "err": (r.get("out") or "")[-600:]}
    obj = rccoff.Obj(r["obj"])
    O = rccmp.ours(r["funcs"][target], obj, target, va)
    res = rccmp.compare(G, O, obj)
    return {"ok": True, "target": target, "wr": w.wr, "fin": (w.rec or {}).get("fin"), "O": O, "G": G,
            "rows": res["rows"], "res": res}


def report(R, va, only=None):
    wr, fin, O = R["wr"], R["fin"] or [], R["O"]
    if not wr or not wr.get("blocks"):
        return "no shrink wrapping in this function (no candidate register, or the pass is off for it)"
    off = {f["p"]: f["off"] for f in fin}
    otext = {o.addr - va: "%s %s" % (o.mn, o.ops or "") for o in O}
    B = {d["num"]: d for d in wr["blocks"]}

    def where(n):
        d = B.get(n)
        if d is None:
            return "B%s" % n
        os_ = sorted(off[p] for p in d["ins"] if p in off)
        return "B%d@%x" % (n, va + os_[0]) if os_ else "B%d" % n

    def first_text(n):
        d = B.get(n)
        os_ = sorted(off[p] for p in (d["ins"] if d else []) if p in off)
        return otext.get(os_[0], "") if os_ else ""

    def escape(src_b, avoid):
        """a path from block src_b to a block without successors that does not pass through `avoid`"""
        prev, todo = {src_b: None}, [src_b]
        while todo:
            x = todo.pop(0)
            d = B.get(x)
            if d is None:
                continue
            if not d["succs"] and x != src_b:
                path = []
                while x is not None:
                    path.append(x)
                    x = prev[x]
                return path[::-1]
            for s in d["succs"]:
                if s is not None and s != avoid and s not in prev:
                    prev[s] = x
                    todo.append(s)
        return None

    out = ["candidates: %s   blocks %d   iterations %d" % (
        " ".join(bitname(b) for b in bits(wr["cand"])), len(B), len(wr["iters"]))]
    tblk = {p: d["num"] for d in wr["blocks"] for p in d["ins"]}
    for b in bits(wr["cand"]):
        nm = bitname(b)
        if only and nm not in only:
            continue
        rid = (b + 1) if b < 16 else (0x90 + b - 16)
        direct = sorted({n for tp, n, m in wr["gen"] if m >> b & 1 and tblk.get(tp) == n})
        hoist = sorted({n for tp, n, m in wr["gen"] if m >> b & 1 and tblk.get(tp) != n})
        out.append("")
        out.append("%s  named in %s" % (nm, ", ".join(where(n) for n in direct) or "-"))
        if hoist:
            out.append("    copied up to dominators: %s" % ", ".join(where(n) for n in hoist))
        for n in direct:
            x, chain = n, []
            while True:
                dn = B[x]["idom"] if x in B else None
                if dn is None or dn == 0 or dn not in B or dn == x:
                    break
                okp = n in (B[dn]["pdoms"] or [])
                chain.append((dn, okp))
                if not okp:
                    break
                x = dn
            if chain and not chain[-1][1]:
                dn = chain[-1][0]
                p = escape(dn, n)
                out.append("    use in %s: stops below %s (%s): a path from there ends without passing the use: %s" % (
                    where(n), where(dn), first_text(dn)[:40], " -> ".join(where(q) for q in (p or [])[:8]) or "?"))
            elif chain:
                out.append("    use in %s: copied up to %s (the top)" % (where(n), where(chain[-1][0])))
        for k, it in enumerate(wr["iters"]):
            reg_blocks = sorted(n for n, m in it["mask"].items() if m >> b & 1)
            sv = it["save"].get(rid) or []
            rs = it["restore"].get(rid) or []
            ex = [e for e in wr["expand"] if e["iter"] == k and e["reg"] == rid]
            out.append("    pass %d: region %d blocks (first %s); save at %s; restore at %s%s" % (
                k + 1, len(reg_blocks), where(reg_blocks[0]) if reg_blocks else "-",
                ", ".join(where(e["blk"]) if e["blk"] is not None else "edge %s>%s" % tuple(where(q) for q in e["arc"])
                          for e in sv) or "-",
                ", ".join(where(e["blk"]) if e["blk"] is not None else "edge %s>%s" % tuple(where(q) for q in e["arc"])
                          for e in rs[:4]) or "-",
                "".join("; widened to %s" % where(e["blk"]) for e in ex)))
        fs = [tp for r_, tp in wr["saves"] if r_ == rid]
        for tp in fs:
            out.append("    save emitted next to tuple at %s (block %s)" % (
                ("%x" % (va + off[tp])) if tp in off else "?", where(tblk[tp]) if tp in tblk else "?"))
    return "\n".join(out)


def blocks_text(R, va, lo, hi):
    """the blocks lo..hi as the shrink-wrap pass saw them: flow, each instruction, where it ended up"""
    wr, fin, O = R["wr"], R["fin"] or [], R["O"]
    off = {f["p"]: f["off"] for f in fin}
    otext = {o.addr - va: "%s %s" % (o.mn, o.ops or "") for o in O}
    out = []
    for d in wr["blocks"]:
        if not lo <= d["num"] <= hi:
            continue
        out.append("B%d  idom B%s  from %s  to %s  mask %s" % (
            d["num"], d["idom"], ",".join("B%s" % x for x in d["preds"]), ",".join("B%s" % x for x in d["succs"]),
            " ".join(bitname(b) for b in bits(d["mask"] & wr["cand"]))))
        for p in d["ins"]:
            o = off.get(p)
            out.append("    %-9s %-62s | %s" % (("%x" % (va + o)) if o is not None else "(gone)",
                                               (wr.get("il") or {}).get(p, "?")[:62],
                                               otext.get(o, "") if o is not None else ""))
    return "\n".join(out)


def main(argv):
    if not argv:
        print(__doc__)
        return 2
    addr = "0x%x" % int(argv[0], 16)
    src = fl = only = None
    i = 1
    while i < len(argv):
        if argv[i] == "--src":
            src = Path(argv[i + 1]).read_text(encoding="utf-8")
            i += 1
        elif argv[i] == "--flags":
            fl = argv[i + 1].split()
            i += 1
        elif argv[i] == "--reg":
            only = set(argv[i + 1].split(","))
            i += 1
        i += 1
    import rcbase
    import rctruth
    size = rctruth.size_of(addr)
    if not src:
        src, fl0 = rcwhy.draft_of(addr)
        fl = fl or fl0
    if not src or not size:
        print("no source or size for", addr)
        return 1
    fl = fl or rcbase.flags_for(addr)
    R = record(src, fl, int(addr, 16), size)
    if not R["ok"]:
        print("FAILED", R.get("err"))
        return 1
    print("%s: %d rows differ" % (R["target"], R["rows"]))
    if "--blocks" in argv:
        lo, hi = (int(x) for x in argv[argv.index("--blocks") + 1].split("-"))
        print(blocks_text(R, int(addr, 16), lo, hi))
        return 0
    print(report(R, int(addr, 16), only))
    if "--json" in argv:
        import json
        wr = R["wr"] or {}
        Path(argv[argv.index("--json") + 1]).write_text(json.dumps(
            {"cand": wr.get("cand"), "gen": wr.get("gen"), "iters": wr.get("iters"), "expand": wr.get("expand"),
             "saves": wr.get("saves"),
             "blocks": [{k: v for k, v in d.items() if k not in ("p", "dom", "pdom")} for d in wr.get("blocks") or []]}),
            encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
