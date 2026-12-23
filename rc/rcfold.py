#!/usr/bin/env python3
"""rcfold: register or memory operand?  The allocator's fold decision for every candidate, recorded inside the real
compiler (own tracer).

The rule as read from the compiler (NColProcessCandidate, NColProcessCandidateRegion, NColBenefitOfUsesInRange,
MdmDefCost; text in docs/compiler/rc_passes.md section 12):
  * a candidate whose FIRST definition is a foldable load (NColMdIsFoldableDef) that can be recomputed
    (NColCanRecalc) gets a benefit per use (NColMdNoFoldBenefit: what the use gains from reading a register instead
    of repeating the definition's source as its own operand; 0x7fffffff = this use cannot take it);
  * if every use in the region can take it:  benefit = sum of use benefits, each << 2 x loop depth of the use;
    cost = MdmDefCost(def) << 2 x loop depth of the def, x number of definitions in the region
    (MdmDefCost is 1 in a function with loops);
    cost < benefit: the candidate gets a register, otherwise NColFoldAwayRegion: the load disappears and every use
    reads the source directly (a constant becomes a memory operand);
  * a candidate with more than one definition gets flag 0x40.

    python rc/rcfold.py ADDR [--src FILE] [--flags "..."] [--name PATTERN[,PATTERN]] [--all]
"""
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
import rccl  # noqa: E402
import rccmp  # noqa: E402
import rcncol  # noqa: E402
import rcwhy  # noqa: E402

NOFOLD = 0x7fffffff


class Fold(rcwhy.Why):
    def __init__(self, target, **kw):
        super().__init__(target, **kw)
        t = self.t
        t.on("NColMdIsFoldableDef", enter=lambda t, c: c.ecx, leave=self._foldable)
        t.on("NColCanRecalc", enter=lambda t, c: (c.ecx, c.edx), leave=self._recalc)
        t.on("NColMdNoFoldBenefit", enter=lambda t, c: (c.ecx, c.edx), leave=self._usebenefit)
        t.on("NColCheckCanUseLoadedMemOpr", enter=self._note("loaded-mem-operand check"))
        t.on("NColRecalcUsesExtraReg", enter=lambda t, c: 1, leave=self._extra)
        t.on("NColBenefitOfUsesInRange", enter=lambda t, c: (c.edx, t.arg(c, 0), t.arg(c, 1)), leave=self._benefit)
        t.on("MdmDefCost", enter=lambda t, c: 1, leave=self._cost)
        t.on("NColFoldAwayRegion", enter=self._note("FOLDED AWAY"))
        t.on("NColProcessCandidateRegion", enter=lambda t, c: c.edx, leave=self._region)
        for nm in ("NColTryFoldUses", "NColDoReplaceWithMem", "NColDoLoadFold", "NColHandleFolds", "NColFoldRecalcs",
                   "NColTryToImproveAllocation", "NColMakePhysregAvail"):
            t.on(nm, enter=self._note(nm))
        t.on("NColPostspill", enter=self._postspill)
        t.on("NColSpillAllocatedReg", enter=self._giveup, leave=self._giveup_out)
        t.on("NColUpdatePhysregAvail", enter=self._avail)
        t.on("NColAddComponentUses", enter=self._component)
        self._gu = None

    def _avail(self, t, c):
        """every time a region is given a register its net benefit is added to that register's total (a region
        that cannot fold makes the total 'cannot fold' for good); recorded in call order"""
        cur = self.cur
        if cur is None:
            return None
        try:
            rid = mainreg(t.u32(c.ecx + 0x20))
            net = t.i32(c.edx + 0x34)
            lt = t.arg(c, 0)
            sy = self.sym(t.u32(lt + 4))
            rg = t.u32(c.edx + 0x10)
            lo = t.u32(rg + 8) if rg else None
            hi = None
            k = 0
            while rg and k < 256:
                hi = t.u32(rg + 0xc)
                rg = t.u32(rg)
                k += 1
            cur.setdefault("avail", []).append(
                (rid, rcncol.symname(sy["id"], sy["phys"], sy["name"]) if sy else "?", net, lo, hi))
        except MemoryError:
            pass
        return None

    def _component(self, t, c):
        """NColAddComponentUses(lifetime, load, def tuple): the value of this lifetime is RECOMPUTED at a later
        point (its defining instruction is run again) instead of being kept; the inputs of that instruction get
        a 'component' mark, which is what stops the give-up scan"""
        cur = self.cur
        if cur is None:
            return None
        try:
            sy = self.sym(t.u32(c.ecx + 4))
            cur.setdefault("recalc", []).append(
                (rcncol.symname(sy["id"], sy["phys"], sy["name"]) if sy else "?", t.arg(c, 0)))
        except MemoryError:
            pass
        return None

    def _postspill(self, t, c):
        """the give-up pass: per callee-saved register the benefit total of everything allocated to it; a total
        below the threshold (3 in a function with loops, else 10 integer / 12 xmm) frees the register again"""
        cur = self.cur
        if cur is None:
            return None
        tls = t.tls()
        attr = t.va(0x10001a40)
        tab = t.u32(tls + 0x113f4)
        tot = t.u32(tls + 0xf6d0)
        loops = t.u32(tls + 0xdd08)
        rows = []
        for i in range(1, 364):
            try:
                if not t.u8(attr + 4 * i) & 1:
                    continue
                v = t.i32(tot + 4 * i)
                if not v:
                    continue
                rid = t.u32(tab + 100 * i + 0x20)
            except MemoryError:
                break
            rows.append((i, rid, v))
        cur["postspill"] = {"loops": loops, "totals": rows, "given_up": []}
        return None

    def _giveup(self, t, c):
        """NColSpillAllocatedReg(register): walks the lifetimes in index order and folds away every region that
        sits in this register; it STOPS for good at the first lifetime whose field +0x24 is set, and at the first
        use that cannot take the definition's source as its own operand.  So "below the threshold" is only an
        attempt: what it reached is recorded here."""
        cur = self.cur
        if cur is None or "postspill" not in cur:
            return None
        g = {"reg": None, "scan": [], "events": [], "stop": None}
        try:
            g["reg"] = t.u32(c.ecx + 0x20)
            tls = t.tls()
            n = t.u32(tls + 0xf6b8)
            base = t.u32(tls + 0xf640)
            for i in range(1, n + 1):
                lt = base + 0x5c * i
                v24 = t.u32(lt + 0x24)
                if v24:
                    sy = self.sym(t.u32(lt + 4))
                    g["stop"] = (i, rcncol.symname(sy["id"], sy["phys"], sy["name"]) if sy else "?", v24)
                    break
                r = t.u32(lt + 8)
                k = 0
                while r and k < 64:
                    rs = t.u32(r + 0x1c)
                    if rs and mainreg(t.u32(rs + 0x20)) == mainreg(g["reg"]):
                        sy = self.sym(t.u32(lt + 4))
                        g["scan"].append((i, rcncol.symname(sy["id"], sy["phys"], sy["name"]) if sy else "?"))
                    r = t.u32(r)
                    k += 1
        except MemoryError:
            pass
        cur["postspill"]["given_up"].append(g)
        self._gu = g
        return 1

    def _giveup_out(self, t, c, a):
        self._gu = None

    def _d(self):
        cur = self.cur
        if cur is None or not cur["order"]:
            return None
        d = cur["order"][-1]
        if d.get("flags_after") is not None:
            return None                                  # between candidates
        return d.setdefault("fold", [])

    def _tnum(self, p):
        cur = self.cur
        m = cur.get("_tnum")
        if m is None:
            m = cur["_tnum"] = {r["p"]: r["i"] for r in (cur["tuples"] or [])}
        return m.get(p)

    def _note(self, text):
        def hook(t, c):
            if self._gu is not None:
                self._gu["events"].append((text,))
                return None
            f = self._d()
            if f is not None:
                f.append((text,))
            return None
        return hook

    def _foldable(self, t, c, tup):
        f = self._d()
        if f is not None:
            f.append(("foldable def", self._tnum(tup), c.eax))

    def _recalc(self, t, c, a):
        f = self._d()
        if f is not None:
            f.append(("can recalc", a[1], c.eax))

    def _usebenefit(self, t, c, a):
        if self._gu is not None:
            self._gu["events"].append(("use", self._tnum(a[0]), c.eax))
            return
        f = self._d()
        if f is not None:
            f.append(("use", self._tnum(a[0]), c.eax))

    def _extra(self, t, c, a):
        f = self._d()
        if f is not None:
            f.append(("recalc needs an extra register", c.eax))

    def _benefit(self, t, c, a):
        f = self._d()
        if f is not None:
            f.append(("benefit", a[0], a[1], c.eax, t.u32(a[2]) if a[2] else None))

    def _cost(self, t, c, a):
        f = self._d()
        if f is not None:
            f.append(("def cost", c.eax))

    def _region(self, t, c, reg):
        f = self._d()
        if f is not None and reg:
            try:
                f.append(("region net", t.i32(reg + 0x34)))
            except MemoryError:
                pass


def mainreg(r):
    """scalar-float aliases 336..351 are the same registers as 144..159 (xmm0..xmm15)"""
    return r - 192 if 336 <= r <= 351 else r


def kept_reason(rec, rid):
    """why a callee-saved register that holds only foldable constants keeps them -> (kind, text)"""
    rid = mainreg(rid)
    ps = rec.get("postspill")
    if not ps:
        return ("?", "no give-up record")
    hist = [a for a in rec.get("avail") or [] if a[0] == rid]
    tot = None
    for _i, r, v in ps["totals"]:
        if mainreg(r) == rid:
            tot = v
    thr = 3 if ps["loops"] else (12 if rid >= 0x70 else 10)
    if tot is None:
        return ("unused", "register has no total (never allocated)")
    if tot == NOFOLD:
        first = next((a for a in hist if a[2] == NOFOLD), None)
        return ("sticky", "total is 'cannot fold'" + (": first set by %s (%s..%s)" % (first[1], first[3], first[4])
                                                     if first else ": preset before allocation"))
    if tot >= thr:
        return ("total", "total %d >= threshold %d: %s" % (tot, thr, ", ".join("%s %+d" % (a[1], a[2]) for a in hist)))
    g = next((x for x in ps["given_up"] if mainreg(x["reg"]) == rid), None)
    if not g:
        return ("?", "total %d below %d but no attempt recorded" % (tot, thr))
    if g["stop"]:
        rc = [x for x in rec.get("recalc") or []]
        return ("component", "attempt stopped at lifetime #%d %s; recomputed values: %s" % (
            g["stop"][0], g["stop"][1], ", ".join("%s (def %s)" % x for x in rc[:6]) or "none recorded"))
    ev = [e[0] for e in g["events"]]
    if "FOLDED AWAY" in ev:
        return ("folded", "total %d below %d: folded away" % (tot, thr))
    if any(e[0] == "use" and e[2] == NOFOLD for e in g["events"]):
        return ("use", "attempt ended at a use that cannot take the memory operand")
    return ("?", "attempt made, nothing folded: %s" % ev[:6])


def record(src, flags, va, size, target=None):
    G = rccmp.game(va, size)
    fl = [f for f in flags if f != "/w"] + ["/w"]
    if not target:
        r0 = rccl.compile_text(src, fl)
        if r0["rc"]:
            return {"ok": False, "err": (r0["out"] or "")[-600:]}
        target = rcwhy.pick_target(r0["funcs"], G, va)
        if not target:
            return {"ok": False, "err": "target function not found in the listing"}
    w = Fold(target)
    r = w.t.run(src, fl, want_obj=True)
    if r["rc"] or w.rec is None:
        return {"ok": False, "err": (r.get("out") or "")[-600:]}
    return {"ok": True, "target": target, "rec": w.rec}


def verdict(d):
    ev = d.get("fold") or []
    kinds = [e[0] for e in ev]
    if "FOLDED AWAY" in kinds:
        return "folded"
    if "NColDoReplaceWithMem" in kinds:
        return "memory"
    return "register" if any(x.get("reg") for x in d.get("tries") or []) else "none"


def show(rec, pats=None, every=False):
    depth = {r["i"]: r["depth"] for r in rec["tuples"] or []}
    out = []
    for j, d in enumerate(rec["order"]):
        s = d["sym"]
        nm = rcncol.symname(s["id"], s["phys"], s["name"])
        ev = d.get("fold") or []
        uses = [e for e in ev if e[0] == "use"]
        if pats:
            if not any(p in nm for p in pats):
                continue
        elif not every and not uses:
            continue
        out.append("#%d %s  defs %s uses %s  flags %#x -> %#x  %s" % (
            j, nm, ["%d@d%d" % (n, depth.get(n, 0)) for n in d["defs"]],
            ["%d@d%d" % (n, depth.get(n, 0)) for n in d["uses"]], d["flags"], d.get("flags_after") or 0, verdict(d).upper()))
        for e in ev:
            if e[0] == "use":
                out.append("      use %s: benefit %s" % (e[1], "cannot fold" if e[2] == NOFOLD else e[2]))
            elif e[0] == "benefit":
                out.append("      benefit of uses in %s..%s = %s  (all can fold: %s)" % (e[1], e[2], e[3], e[4]))
            elif e[0] in ("foldable def", "can recalc"):
                out.append("      %s (%s): %s" % (e[0], e[1], e[2]))
            elif len(e) == 2:
                out.append("      %s: %s" % (e[0], e[1]))
            else:
                out.append("      %s" % e[0])
    ps = rec.get("postspill")
    if ps:
        out.append("give-up pass: function has loops = %s, threshold %s" % (
            bool(ps["loops"]), "3" if ps["loops"] else "10 integer / 12 xmm"))
        gu = {g["reg"]: g for g in ps["given_up"]}
        for i, rid, v in ps["totals"]:
            if v == NOFOLD and rid not in gu and not every:
                continue
            out.append("      %-6s total %s%s" % (rcncol.regname(rid), "cannot fold" if v == NOFOLD else v,
                                                "   below the threshold: fold attempt" if rid in gu else ""))
            hist = [a for a in rec.get("avail") or [] if a[0] == mainreg(rid)]
            if hist and (v != NOFOLD or every):
                out.append("          given to this register, in order: %s" % ", ".join(
                    "%s %s (%s..%s)" % (a[1], "cannot-fold" if a[2] == NOFOLD else "%+d" % a[2], a[3], a[4])
                    for a in hist[:12]))
            g = gu.get(rid)
            if not g:
                continue
            out.append("          lifetimes in this register, in scan order: %s" % (
                ", ".join("#%d %s" % x for x in g["scan"]) or "none reached"))
            if g["stop"]:
                out.append("          scan stops at lifetime #%d %s (field +0x24 = %#x)" % g["stop"])
            for e in g["events"]:
                if e[0] == "use":
                    out.append("          use %s: %s" % (e[1], "cannot fold -> attempt ends" if e[2] == NOFOLD else "benefit %s" % e[2]))
                else:
                    out.append("          %s" % e[0])
    rc = rec.get("recalc") or []
    if rc:
        out.append("recomputed values (definition run again at a later point): %s" % ", ".join(
            "%s (def %s)" % x for x in rc[:20]))
    return "\n".join(out)


def main(argv):
    if not argv:
        print(__doc__)
        return 2
    addr = "0x%x" % int(argv[0], 16)
    src = fl = pats = None
    i = 1
    while i < len(argv):
        if argv[i] == "--src":
            src = Path(argv[i + 1]).read_text(encoding="utf-8")
            i += 1
        elif argv[i] == "--flags":
            fl = argv[i + 1].split()
            i += 1
        elif argv[i] == "--name":
            pats = argv[i + 1].split(",")
            i += 1
        i += 1
    import rcbase
    import pdbfull
    size = (pdbfull.get(addr) or {}).get("size")
    if not src:
        src, fl0 = rcwhy.draft_of(addr)
        fl = fl or fl0
    elif not fl:
        try:
            fl = rcwhy.draft_of(addr)[1]
        except Exception:                                   # noqa: BLE001
            fl = None
    if not src or not size:
        print("no source or size for", addr)
        return 1
    fl = fl or rcbase.flags_for(addr)
    R = record(src, fl, int(addr, 16), size)
    if not R["ok"]:
        print("FAILED", R.get("err"))
        return 1
    print(show(R["rec"], pats, "--all" in argv))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
