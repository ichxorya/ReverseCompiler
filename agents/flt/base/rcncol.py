#!/usr/bin/env python3
"""rcncol: what the real register allocator (NColor) saw and decided, read out of the running compiler.

Built on rctrace (own tracer).  Record offsets are the ones read in the decompile (docs/compiler/rc_passes.md 6):
  thread data: +0xf640 lifetime array (0x5c each), +0xf650 block number by tuple number, +0xf654 tuple by number,
               +0xf674 loop depth by tuple number
  tuple:       +4 next, +8 opcode, +0xc kind, +0xd flags (bit 0: instruction), +0x20 line (16 bit),
               +0x30 source operands, +0x34 destination operands; operand: +4 next, +0xc kind (1 register,
               2 symbol/memory), +0x24 symbol, +0x28 physical register once assigned
  symbol:      +0 type word, +0xc base symbol, +0x20 id (register number for a physical register), +0x24 size,
               +0x28 offset, +0x38 lifetime index
  lifetime:    +4 symbol, +0x10 ranges (next, prev, start, end), +0x14 definitions (next, tuple number),
               +0x18 uses, +0x38 partner register, +0x40 start, +0x44 end, +0x48 priority, +0x4c flags

    trace(text, flags) -> {"rc", "funcs", "ncol": [one record per function, in compile order]}
    record: {"n": tuple count, "tuples": [...], "order": [lifetime records in processing order, each with the
             registers offered first ("pref"), the register taken ("reg"), "full" coverage flag]}

CLI:  rcncol.py FILE.cpp [--flags "/O2 ..."] [--tuples] [--raw]
"""
import struct
import sys
from pathlib import Path

import rctrace  # noqa: E402

REG = {0: "-", 1: "rax", 2: "rcx", 3: "rdx", 4: "rbx", 5: "rsp", 6: "rbp", 7: "rsi", 8: "rdi", 9: "r8", 10: "r9",
       11: "r10", 12: "r11", 13: "r12", 14: "r13", 15: "r14", 16: "r15"}


def regname(i):
    return REG.get(i, "reg%d" % i)


class NCol:
    def __init__(self, patch=None, raw=False):
        self.t = rctrace.Tracer(patch=patch)
        self._st = {}
        self.raw = raw
        self.funcs = []
        self.cur = None
        t = self.t
        t.on("NColDoLiveness", enter=self._liveness)
        t.on("NColPrioritizeCandidates", enter=self._prio)
        t.on("NColProcessCandidate", enter=self._cand, leave=self._cand_done)
        t.on("NColDeterminePhysregAvail", enter=self._avail_in, leave=self._avail_out)
        t.on("NColBestCoverage", enter=self._best)
        t.on("NColor", leave=self._done)

    # ---- per-thread state: c2 compiles functions on several threads at once
    def _S(self):
        return self._st.setdefault(getattr(self.t, "tid", 0), {"cur": None, "syms": {}, "pb": 0})

    cur = property(lambda self: self._S()["cur"], lambda self, v: self._S().__setitem__("cur", v))
    _syms = property(lambda self: self._S()["syms"], lambda self, v: self._S().__setitem__("syms", v))
    _pb = property(lambda self: self._S()["pb"], lambda self, v: self._S().__setitem__("pb", v))

    # ---- readers
    def sym(self, s):
        """symbol record (100 bytes).  A physical register lives in the table at thread data +0x113f4 (0x16c
        entries, indexed by register number); a user variable has a front-end record at +4 holding its name."""
        if not s:
            return None
        if s in self._syms:
            return self._syms[s]
        t = self.t
        b = t.mem(s, 0x48)
        w0, fe, fl, base, sid, size, off, lt = (struct.unpack_from("<I", b, o)[0]
                                                for o in (0, 4, 8, 0xc, 0x20, 0x24, 0x28, 0x38))
        d = {"p": s, "id": sid, "type": w0, "fl": fl, "base": base, "size": size, "off": off, "lt": lt,
             "phys": self._pb <= s < self._pb + 0x16c * 100, "name": None}
        if fe and not d["phys"]:
            try:
                nm = t.cstr(t.u32(fe + 4), 80)
                if nm and all(32 < ord(ch) < 127 for ch in nm):
                    d["name"] = nm
            except MemoryError:
                pass
        if self.raw:
            d["raw"] = b.hex()
        self._syms[s] = d
        return d

    def oprs(self, p):
        t, out = self.t, []
        guard = 0
        while p and guard < 64:
            b = t.mem(p, 0x30)
            kind = b[0xc]
            nxt, s, phys = (struct.unpack_from("<I", b, o)[0] for o in (4, 0x24, 0x28))
            o = {"k": kind}
            if kind in (1, 2) and s:
                sy = self.sym(s)
                o["sym"] = sy["id"]
                o["symp"] = s
                o["size"] = sy["size"]
                o["isphys"] = sy["phys"]
                o["name"] = sy["name"]
                if kind == 1 and phys:
                    try:
                        o["phys"] = t.u32(phys + 0x20)
                    except MemoryError:
                        pass
            if self.raw:
                o["raw"] = b.hex()
            out.append(o)
            p = nxt
            guard += 1
        return out

    def tuples(self):
        t, tls, out = self.t, self.t.tls(), []
        n = self.cur["n"]
        if not n:
            return out
        tp = struct.unpack("<%dI" % (n + 1), t.mem(t.u32(tls + 0xf654), 4 * (n + 1)))
        bl = struct.unpack("<%dI" % (n + 1), t.mem(t.u32(tls + 0xf650), 4 * (n + 1)))
        dp = struct.unpack("<%dI" % (n + 1), t.mem(t.u32(tls + 0xf674), 4 * (n + 1)))
        for i in range(1, n + 1):
            b = t.mem(tp[i], 0x38)
            kind, fl = b[0xc], b[0xd]
            op = struct.unpack_from("<I", b, 8)[0]
            line = struct.unpack_from("<H", b, 0x20)[0]
            r = {"i": i, "p": tp[i], "blk": bl[i], "depth": dp[i], "kind": kind, "fl": fl, "op": op & 0xffff,
                 "line": line}
            if fl & 1:
                src, dst = struct.unpack_from("<II", b, 0x30)
                r["src"] = self.oprs(src)
                r["dst"] = self.oprs(dst)
            out.append(r)
        return out

    def lifetime(self, lt):
        t, tls = self.t, self.t.tls()
        b = t.mem(lt, 0x5c)
        g = lambda o: struct.unpack_from("<I", b, o)[0]
        d = {"p": lt, "idx": (lt - t.u32(tls + 0xf640)) // 0x5c, "sym": self.sym(g(4)), "start": g(0x40),
             "end": g(0x44), "prio": struct.unpack_from("<i", b, 0x48)[0], "flags": g(0x4c), "ranges": [],
             "defs": [], "uses": [], "apps": [], "tclass": (t.u32(g(4)) >> 12) & 0x1f if g(4) else 0}
        p = g(0x10)
        while p:
            nx, _pv, a, e = struct.unpack("<IIII", t.mem(p, 16))
            d["ranges"].append((a, e))
            p = nx
        for key, o in (("defs", 0x14), ("uses", 0x18), ("apps", 0x1c)):
            p = g(o)
            while p:
                nx, n = struct.unpack("<II", t.mem(p, 8))
                d[key].append(n)
                p = nx
        if g(0x38):
            d["partner"] = t.u32(g(0x38) + 0x20)
        if self.raw:
            d["raw"] = b.hex()
        return d

    # ---- hooks
    def _liveness(self, t, c):
        self._syms = {}
        self._pb = t.u32(t.tls() + 0x113f4)
        self.cur = {"n": t.arg(c, 0), "tuples": None, "order": [], "after": None}
        self.funcs.append(self.cur)

    def _prio(self, t, c):
        """block data the priority computation reads: pressure per block (thread data +0xf69c), loop depth per block
        (block info +0xf648, 0x34 bytes each, depth at +0x2c), C = highest pressure + 4, K = one-block base"""
        if self.cur is None:
            return None
        tls = t.tls()
        if self.cur["tuples"] is None:
            self.cur["tuples"] = self.tuples()
        nb = max((r["blk"] for r in self.cur["tuples"]), default=0)
        cost = list(struct.unpack("<%dI" % (nb + 1), t.mem(t.u32(tls + 0xf69c), 4 * (nb + 1))))
        info = t.u32(tls + 0xf648)
        raw = t.mem(info, 0x34 * (nb + 1))
        depth = [struct.unpack_from("<I", raw, b * 0x34 + 0x2c)[0] for b in range(nb + 1)]
        self.cur["blocks"] = {"C": t.i32(tls + 0xf698) + 4, "loops": t.u32(tls + 0xdd08), "cost": cost,
                              "depth": depth, "K": c.edx, "count": c.ecx, "speed": t.u32(tls + 0xdcf4)}
        return None

    def _cand(self, t, c):
        if self.cur is None:
            return None
        if self.cur["tuples"] is None:
            self.cur["tuples"] = self.tuples()
        d = self.lifetime(c.ecx)
        d["tries"] = []
        self.cur["order"].append(d)
        return d

    def _cand_done(self, t, c, d):
        if d is not None:
            d["flags_after"] = t.u32(d["p"] + 0x4c)

    def _avail_in(self, t, c):
        if self.cur is None or not self.cur["order"]:
            return None
        pref, p, guard = [], t.arg(c, 3), 0
        while p and guard < 40:
            pref.append(t.u32(p + 0x20))
            p = t.u32(p + 0x34)
            guard += 1
        return {"start": t.arg(c, 1), "end": t.arg(c, 2), "pref": pref, "p7": t.arg(c, 4), "p8": t.arg(c, 5)}

    def _avail_out(self, t, c, s):
        if s is None:
            return
        s["reg"] = t.u32(c.eax + 0x20) if c.eax else 0
        s["full"] = t.u32(s.pop("p7"))
        s["cov"] = t.i32(s.pop("p8"))
        self.cur["order"][-1]["tries"].append(s)

    def _best(self, t, c):
        if self.cur is not None and self.cur["order"]:
            self.cur["order"][-1]["best"] = self.cur["order"][-1].get("best", 0) + 1

    def _done(self, t, c, s):
        if self.cur is not None:
            try:
                self.cur["after"] = self.tuples()
            except MemoryError:
                self.cur["after"] = None
        self.cur = None

    def trace(self, text, flags):
        self.funcs = []
        r = self.t.run(text, flags)
        r["ncol"] = self.funcs
        return r


def prio_model(rec, d, apps=None, ranges=None):
    """the priority NColPrioritizeCandidates gives lifetime record d (rc_passes.md 6.3), from the recorded block data.
    apps / ranges may be replaced for a what-if.  -> (priority, one_block)"""
    B = rec["blocks"]
    tb = rec.get("_tb")
    if tb is None:
        tb = rec["_tb"] = {r["i"]: r["blk"] for r in rec["tuples"]}
    apps = d["apps"] if apps is None else apps
    ranges = d["ranges"] if ranges is None else ranges
    start = min(a for a, _e in ranges) if ranges else d["start"]
    end = max(e for _a, e in ranges) if ranges else d["end"]
    if tb[start] == tb[end]:
        return start - end + B["K"], True
    k, total = 0, 0
    for a, e in ranges:
        b, last = tb[a], tb[e]
        while True:
            sh = ((2 * B["depth"][b]) & 0x1f) if B["loops"] else 0
            if k < len(apps) and tb[apps[k]] == b:
                n = 0
                while k < len(apps) and tb[apps[k]] == b:
                    n += 1
                    k += 1
                total += ((B["C"] - B["cost"][b]) * n * 8) << sh
            else:
                total -= B["cost"][b] << sh
            if b == last:
                break
            b += 1
    return total, False


def prio_terms(rec, d):
    """per block of the lifetime's ranges: (block, loop depth, pressure, appearances, term)"""
    B = rec["blocks"]
    tb = rec.get("_tb") or {r["i"]: r["blk"] for r in rec["tuples"]}
    out, k, apps = [], 0, d["apps"]
    for a, e in d["ranges"]:
        b, last = tb[a], tb[e]
        while True:
            sh = ((2 * B["depth"][b]) & 0x1f) if B["loops"] else 0
            n = 0
            while k < len(apps) and tb[apps[k]] == b:
                n += 1
                k += 1
            term = (((B["C"] - B["cost"][b]) * n * 8) << sh) if n else -(B["cost"][b] << sh)
            out.append((b, B["depth"][b], B["cost"][b], n, term))
            if b == last:
                break
            b += 1
    return out


def trace(text, flags=("/O2",), patch=None, raw=False):
    return NCol(patch=patch, raw=raw).trace(text, list(flags))


def symname(sid, isphys, name):
    if isphys:
        return regname(sid)
    return name or "t%d" % sid


def fmt_opr(o):
    if o["k"] in (1, 2) and "sym" in o:
        s = symname(o["sym"], o.get("isphys"), o.get("name"))
        if o["k"] == 2:
            return "[" + s + "]"
        if o.get("phys") and not o.get("isphys"):
            s += "=" + regname(o["phys"])
        return s
    return "k%d" % o["k"]


def fmt_tuple(r):
    if not r["fl"] & 1:
        return "%4d b%-2d   (kind %#x)" % (r["i"], r["blk"], r["kind"])
    return "%4d b%-2d op %#05x line %-4d %s <- %s" % (
        r["i"], r["blk"], r["op"], r["line"], ", ".join(fmt_opr(o) for o in r["dst"]) or "-",
        ", ".join(fmt_opr(o) for o in r["src"]) or "-")


def main(argv):
    if not argv:
        print(__doc__)
        return 2
    flags, show_t, raw = ["/O2"], False, False
    i = 1
    while i < len(argv):
        if argv[i] == "--flags":
            flags = argv[i + 1].split()
            i += 1
        elif argv[i] == "--tuples":
            show_t = True
        elif argv[i] == "--raw":
            raw = True
        i += 1
    r = trace(Path(argv[0]).read_text(encoding="utf-8"), flags, raw=raw)
    print("rc", r["rc"], "functions traced", len(r["ncol"]))
    if r["rc"]:
        print(r["out"][:500])
    for k, f in enumerate(r["ncol"]):
        print("== function %d: %d tuples, %d lifetimes processed" % (k, f["n"], len(f["order"])))
        if show_t and f["tuples"]:
            for tr in f["tuples"]:
                print("  " + fmt_tuple(tr))
        for j, d in enumerate(f["order"]):
            s = d["sym"]
            tr = d["tries"]
            print("  #%-2d lt%-3d %-10s size %d type %#x  [%d..%d] prio %d flags %#x->%#x defs %s uses %s%s" % (
                j, d["idx"], symname(s["id"], s["phys"], s["name"]), s["size"], s["type"], d["start"], d["end"],
                d["prio"], d["flags"],
                d.get("flags_after", 0), d["defs"], d["uses"],
                " partner " + regname(d["partner"]) if "partner" in d else ""))
            for x in tr:
                print("        avail [%d..%d] offered first %s -> %s%s cov %d" % (
                    x["start"], x["end"], [regname(p) for p in x["pref"]], regname(x["reg"]),
                    "" if x["full"] else " (partial)", x["cov"]))
            if raw:
                print("        sym", s.get("raw"))
        if show_t and f["after"]:
            print("  -- after NColor")
            for tr in f["after"]:
                print("  " + fmt_tuple(tr))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
