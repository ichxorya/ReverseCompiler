#!/usr/bin/env python3
"""rcil: the compiler's own instruction list (tuples) of the function being compiled, read at pass boundaries.

Built on rctrace (own tracer).  Layout as read in the decompile (Tuple::CmpLeafs, CmpMemRefFields, FindSrcSym,
FindDstSym, NColInitializeSyms):
  current function   thread data +0xdccc; first tuple = *(*(*(func + 8)) + 0x1c); next tuple +4
  tuple              +8 opcode, +0xc kind, +0xd flags (bit 0: instruction), +0x10 type word (size & 0xfff, class
                     >> 12 & 0x1f), +0x20 line (16 bit), +0x30 source operands, +0x34 destination operands
  non-instructions   kind 0x16 pragma, 0x17 entry, 0x18 exit, 0x19 block, 0x1a label
  operand (leaf)     +4 next, +0xc kind, +0x10 type word
     1 register      +0x24 symbol (virtual or physical register), +0x28 physical register once assigned
     2, 3 symbol     +0x24 symbol
     4 code address  +0x24 label / function
     5, 6 memory     +0x38 displacement, +0x1c bits 10..12 scale, +0x2c symbol, +0x30 base leaf, +0x34 index leaf
     7 integer       +0x28 (64 bit)
     8 float         +0x24..
     0xa symbol set, 0xb id
  symbol (100 bytes) +0 type word, +4 front-end record (its +4: name), +8 flags, +0xc base symbol, +0x20 id
                     (register number for a physical register), +0x24 size, +0x28 offset; physical registers
                     are the table at thread data +0x113f4 (0x16c entries)

    il = IL(tracer)                       # inside a hook:
    rows = il.read()                      # [{"i", "p", "op", "kind", "fl", "line", "dst": [...], "src": [...]}]
    text = il.text(rows)                  # one line per tuple, canonical names (diffable between two builds)

    stages(text, flags, points) -> {"rc", "funcs", "stages": [(point, function ordinal, [lines])]}
CLI:  rcil.py FILE.cpp [--flags "/O2 .."] [--at NAME:enter|leave ...] [--fn N] [--name SUBSTR] [--brief]
      [--defs]   (--defs: ' after a symbol that has a definition link; --brief: no block / entry / exit lines)
      default points: the pass boundaries from the IL as read in to the emitter.
"""
import struct
import sys
from pathlib import Path

import rctrace  # noqa: E402

R64 = ["rax", "rcx", "rdx", "rbx", "rsp", "rbp", "rsi", "rdi", "r8", "r9", "r10", "r11", "r12", "r13", "r14",
       "r15"]
R32 = ["eax", "ecx", "edx", "ebx", "esp", "ebp", "esi", "edi"] + ["r%dd" % i for i in range(8, 16)]
R16 = ["ax", "cx", "dx", "bx", "sp", "bp", "si", "di"] + ["r%dw" % i for i in range(8, 16)]
R8 = ["al", "cl", "dl", "bl", "spl", "bpl", "sil", "dil"] + ["r%db" % i for i in range(8, 16)]
REGNAME = {}
for _i in range(16):
    REGNAME[1 + _i] = R64[_i]
    REGNAME[17 + _i] = R32[_i]
    REGNAME[33 + _i] = R16[_i]
    REGNAME[49 + _i] = R8[_i]
NONINSTR = {0x16: "pragma", 0x17: "entry", 0x18: "exit", 0x19: "block", 0x1a: "label"}
# opcode names learnt from probes (machine level after Lower unless noted); unknown ones print as op_xxx
OPNAME = {}

SHOWDEF = False
DEFAULT_POINTS = ["GlobalOptimize:enter", "GlobalOptimize:leave", "Lower:enter", "Lower:leave", "Peeps:leave",
                  "NColor:enter", "NColor:leave", "Schedule:enter", "Schedule:leave", "EncEmitFunc:enter"]


def regname(i):
    return REGNAME.get(i, "reg%d" % i)


class IL:
    def __init__(self, t):
        self.t = t
        self._st = {}

    def _S(self):                         # per thread: c2 compiles functions on several threads at once
        return self._st.setdefault(getattr(self.t, "tid", 0), {"syms": {}, "pb": None})

    _syms = property(lambda self: self._S()["syms"])
    _pb = property(lambda self: self._S()["pb"], lambda self, v: self._S().__setitem__("pb", v))

    def reset(self):
        self._st.pop(getattr(self.t, "tid", 0), None)

    def func(self):
        return self.t.u32(self.t.tls() + 0xdccc)

    def sym(self, s):
        if s in self._syms:
            return self._syms[s]
        t = self.t
        if self._pb is None:
            self._pb = t.u32(t.tls() + 0x113f4)
        try:
            b = t.mem(s, 0x48)
        except MemoryError:
            d = {"p": s, "id": -1, "phys": False, "name": "?%x" % s, "size": 0, "fl": 0, "type": 0, "lt": 0}
            self._syms[s] = d
            return d
        w0, fe, fl, base, sid, size, off, lt = (struct.unpack_from("<I", b, o)[0]
                                                for o in (0, 4, 8, 0xc, 0x20, 0x24, 0x28, 0x38))
        phys = self._pb <= s < self._pb + 0x16c * 100
        d = {"p": s, "id": sid, "type": w0, "fl": fl, "base": base, "size": size, "off": off, "lt": lt,
             "phys": phys, "name": None}
        if fe and not phys:
            try:
                nm = t.cstr(t.u32(fe + 4), 120)
                if nm and all(32 < ord(ch) < 127 for ch in nm):
                    d["name"] = nm
            except MemoryError:
                pass
        self._syms[s] = d
        return d

    def symtext(self, s):
        d = self.sym(s)
        if d["phys"]:
            return regname(d["id"])
        return d["name"] or "t%d" % d["id"]

    def leaf(self, p, depth=0):
        t = self.t
        b = t.mem(p, 0x40)
        kind = b[0xc]
        g = lambda o: struct.unpack_from("<I", b, o)[0]
        ty = g(0x10)
        o = {"p": p, "k": kind, "next": g(4), "size": ty & 0xfff, "cls": ty >> 12 & 0x1f}
        if kind == 1:
            o["sym"] = g(0x24)
            ph = g(0x28)
            if ph:
                try:
                    o["phys"] = t.u32(ph + 0x20)
                except MemoryError:
                    pass
        elif kind in (2, 3):
            o["sym"] = g(0x24)
        elif kind == 4:
            o["target"] = g(0x24)
        elif kind in (5, 6):
            o["disp"] = struct.unpack_from("<i", b, 0x38)[0]
            o["scale"] = g(0x1c) >> 10 & 7
            o["msym"] = g(0x2c)
            o["base"] = g(0x30)
            o["index"] = g(0x34)
        elif kind == 7:
            o["val"] = struct.unpack_from("<q", b, 0x28)[0]
        elif kind == 8:
            o["fbytes"] = b[0x24:0x34].hex()
        elif kind == 0xb:
            o["val"] = g(0x24)
        return o

    def leaves(self, p):
        out, guard = [], 0
        while p and guard < 200:
            o = self.leaf(p)
            out.append(o)
            p = o["next"]
            guard += 1
        return out

    def read(self, func=None):
        """every tuple of the current function, in list order"""
        t = self.t
        func = func or self.func()
        p = t.u32(t.u32(t.u32(func + 8)) + 0x1c)
        rows, i = [], 0
        while p and i < 200000:
            i += 1
            b = t.mem(p, 0x38)
            kind, fl = b[0xc], b[0xd]
            r = {"i": i, "p": p, "kind": kind, "fl": fl, "op": struct.unpack_from("<I", b, 8)[0] & 0xffff,
                 "line": struct.unpack_from("<H", b, 0x20)[0], "ty": struct.unpack_from("<I", b, 0x10)[0],
                 "cc": b[0xf], "e": b[0xe],               # +0xf: condition code of a branch / setcc / cmov
                 "sz": struct.unpack_from("<I", b, 0x24)[0]}      # +0x24: encoded size once EncEmitFunc ran
            if fl & 1:
                src, dst = struct.unpack_from("<II", b, 0x30)
                r["src"] = self.leaves(src)
                r["dst"] = self.leaves(dst)
            elif kind == 0x1a:
                r["label"] = struct.unpack_from("<I", b, 0x28)[0]
            rows.append(r)
            p = struct.unpack_from("<I", b, 4)[0]
        return rows

    # ---- text
    def _defmark(self, s):
        """' after a symbol that has a definition link (symbol +0x18: the one tuple that defines it; the address
        builder and the copy passes follow it).  Read fresh: the link changes from pass to pass.  Only with
        SHOWDEF (CLI --defs), so stored snapshots keep their old text."""
        if not SHOWDEF or self.sym(s)["phys"]:
            return ""
        try:
            return "'" if self.t.u32(s + 0x18) else ""
        except MemoryError:
            return ""

    def leaftext(self, o, by_p, names):
        k = o["k"]
        if k == 1:
            s = self.symtext(o["sym"]) + self._defmark(o["sym"])
            if "phys" in o and not self.sym(o["sym"])["phys"]:
                s += "=" + regname(o["phys"])
            return s
        if k in (2, 3):
            return ("&" if k == 3 else "") + self.symtext(o["sym"]) + self._defmark(o["sym"]) + "." + str(o["size"])
        if k == 4:
            return "@" + names.get(o["target"], "%x" % o["target"])
        if k in (5, 6):
            parts = []
            if o["msym"]:
                parts.append(self.symtext(o["msym"]))
            if o["base"]:
                parts.append(self.leaftext(by_p.get(o["base"]) or self.leaf(o["base"]), by_p, names))
            if o["index"]:
                parts.append(self.leaftext(by_p.get(o["index"]) or self.leaf(o["index"]), by_p, names) +
                             "*%d" % (1 << o["scale"]))
            if o["disp"] or not parts:
                parts.append("%d" % o["disp"])
            return ("lea" if k == 5 else "") + "[" + "+".join(parts) + "]." + str(o["size"])
        if k == 7:
            return "#%d" % o["val"]
        if k == 8:
            return "#f" + o["fbytes"][:16]
        if k == 0xa:
            return "{set}"
        return "k%d" % k

    def text(self, rows, addr=False):
        """canonical lines: tuple pointers replaced by ordinals, so two builds can be diffed"""
        names = {}
        for r in rows:
            if r["kind"] == 0x1a:
                names[r["p"]] = "L%d" % (len(names) + 1)
        out = []
        for r in rows:
            if not r["fl"] & 1:
                k = NONINSTR.get(r["kind"], "kind%#x" % r["kind"])
                if r["kind"] == 0x1a:
                    out.append("%s:" % names[r["p"]])
                elif r["kind"] in (0x17, 0x18):
                    out.append("  -- %s" % k)
                elif r["kind"] == 0x19:
                    out.append("  -- block")
                continue
            by_p = {o["p"]: o for o in r["src"] + r["dst"]}
            inner = set()
            for o in r["src"] + r["dst"]:
                if o["k"] in (5, 6):
                    inner.add(o["base"])
                    inner.add(o["index"])
            d = [self.leaftext(o, by_p, names) for o in r["dst"] if o["p"] not in inner and o["k"] != 0xa]
            s = [self.leaftext(o, by_p, names) for o in r["src"] if o["p"] not in inner and o["k"] != 0xa]
            op = OPNAME.get(r["op"], "op_%03x" % r["op"])
            out.append("  %-8s %s%s%s    ; line %d" % (op, ", ".join(d), " <- " if d or s else "", ", ".join(s),
                                                       r["line"]))
        return out


def stages(text, flags, points=None, patch=None):
    t = rctrace.Tracer(patch=patch)
    il = IL(t)
    got = []
    seen, last, fnames = {}, {}, {}       # (function record, name) -> ordinal; thread -> function last shown

    def snap(point):
        def h(t, c, saved=None):
            try:
                f = il.func()
            except MemoryError:
                return None
            try:
                nm = t.cstr(t.u32(t.u32(f) + 4), 400)      # decorated name: a function record is reused, its
            except MemoryError:                             # address alone does not identify the function
                nm = ""
            state = {"fn": seen.setdefault((f, nm), len(seen))}
            fnames[state["fn"]] = nm
            if last.get(t.tid) != (f, nm):
                last[t.tid] = (f, nm)
                il.reset()
            try:
                rows = il.read(f)
                got.append((point, state["fn"], il.text(rows), rows))
            except MemoryError as e:
                got.append((point, state["fn"], ["  !! %s" % e], []))
            return None
        return h

    for pt in points or DEFAULT_POINTS:
        name, when = pt.split(":")
        if name.startswith("0x"):
            name = int(name, 16)              # an address, for names that are not unique
        if when == "enter":
            t.on(name, enter=snap(pt))
        else:
            t.on(name, enter=lambda t, c: 1, leave=snap(pt))
    r = t.run(text, list(flags))
    r["stages"] = got
    r["fnames"] = fnames
    return r


def main(argv):
    if not argv:
        print(__doc__)
        return 2
    flags, points, fn, name, brief = ["/O2"], [], None, None, False
    i = 1
    while i < len(argv):
        if argv[i] == "--flags":
            flags = argv[i + 1].split()
            i += 1
        elif argv[i] == "--at":
            points.append(argv[i + 1])
            i += 1
        elif argv[i] == "--fn":
            fn = int(argv[i + 1])
            i += 1
        elif argv[i] == "--defs":
            globals()["SHOWDEF"] = True
        elif argv[i] == "--name":
            name = argv[i + 1]
            i += 1
        elif argv[i] == "--brief":
            brief = True
        i += 1
    r = stages(Path(argv[0]).read_text(encoding="utf-8"), flags, points or None)
    print("rc", r["rc"], "snapshots", len(r["stages"]))
    if r["rc"]:
        print(r["out"][:500])
    prev = {}
    for pt, k, lines, _rows in r["stages"]:
        nm = r["fnames"].get(k, "")
        if fn is not None and k != fn:
            continue
        if name is not None and name not in nm:
            continue
        if brief:
            lines = [ln for ln in lines if not ln.startswith("  -- ")]
        if lines == prev.get(k):
            print("== %s (%d %s): unchanged" % (pt, k, nm))
            continue
        print("== %s (%d %s): %d lines" % (pt, k, nm, len(lines)))
        for ln in lines:
            print(ln)
        prev[k] = lines
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
