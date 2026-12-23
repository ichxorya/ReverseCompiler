"""rcil0: the compiler's instruction list as the optimizer receives it (IL0), captured with its symbols.

IL0 = the tuple list of a function at GlobalOptimize:enter: the front end's statements in order, inline expansion
already done (rc_passes section 21), nothing optimized yet.  Two sources with the same IL0 compile to the same code, and
text <-> IL0 is close to syntax-directed, so IL0 is the level at which a reader's candidate and a true source can be
compared like for like, and the level a printer (rcprint.py) turns back into text.

  capture(text, flags, point="GlobalOptimize:enter") -> {decorated name: FN}
      FN = {"name", "rows": [row], "syms": {ptr: sym}, "formals": [leaf], "labels": {tuple ptr: n}}
      row  = rcil row (i, p, kind, fl, op, cc, line, ty, src, dst) with every leaf extended by
             "def" (the tuple that defines the leaf's value, 0 when none: tree edge of an expression),
             "lfl" (leaf flags at +0x1c) and, for code addresses, "label" (n) or "callee" (name)
      sym  = {"p", "id", "name", "size", "type", "cls", "kind", "base", "off", "f9", "f31", "fl"}
             kind: the symbol's storage kind byte (+8): 5 = formal, 4 = local (others as the compiler set them)
  CLI: rcil0.py FILE.cpp [--flags "..."] [--name SUBSTR] [--raw]     list the IL0 of the functions of a file
       --raw adds opcode numbers, condition codes and the size / class of every leaf (for the opcode dictionary)
       --stmts prints the statements (tuples folded back into expression trees) instead of the tuples
       rcil0.py diff ADDR --bench B          true source against the reader's candidate, statement by statement
       rcil0.py census SAMPLE --bench B [--limit N]   the same for every non-exact function with a true source
       rcil0.py table --bench B              hunk classes by number of functions (ranks what to read next)
"""
import json
import re
import struct
import sys
from pathlib import Path

import rcil  # noqa: E402
import rctrace  # noqa: E402

DEFAULT_FLAGS = ["/O2", "/GS-", "/MD", "/EHsc", "/GR"]
from rcpath import ROOT  # noqa: E402


def flow(t, f):
    """flow graph of a function: one [original number, successors, predecessors] per block in layout order; the arcs in
    the order of the compiler's lists (FgAddArc puts a new one at the head of both), blocks as layout indices.
    Block: +0 next, +8 predecessor arcs, +0xc successor arcs, +0xb8 number; arc: +0 next of the source's list,
    +4 next of the sink's list, +8 source, +0xc sink."""
    B, b = [], t.u32(t.u32(f + 8))
    try:
        while b and len(B) < 20000:
            B.append(b)
            b = t.u32(b)
        at = {b: i for i, b in enumerate(B)}
        G = []
        for b in B:
            su, a = [], t.u32(b + 0xc)
            while a and len(su) < 5000:
                su.append(at.get(t.u32(a + 0xc), -1))
                a = t.u32(a)
            pr, a = [], t.u32(b + 8)
            while a and len(pr) < 5000:
                pr.append(at.get(t.u32(a + 8), -1))
                a = t.u32(a + 4)
            G.append([t.u32(b + 0xb8), su, pr])
        return G
    except MemoryError:
        return None


def capture(text, flags=None, point="GlobalOptimize:enter", timeout=300, seq=None, span=None, only=None):
    """instruction lists at a point of the compiler; seq = [points]: every call of every point in time order,
    result["seq"] = [(point, function, F)], up to the function's first GlobalOptimize; with span = (first routine,
    last routine, function name) from the entry of the one to the return of the other, for that function;
    only = test of a decorated name: the other functions of the file are not read; point = a tuple of points: the
    functions are keyed (name, point)"""
    order, closed, live = [], set(), {}
    t = rctrace.Tracer()
    il = rcil.IL(t)
    out, last = {}, {}

    def symrec(s):
        d = dict(il.sym(s))
        try:
            b = t.mem(s, 0x64)
            d["hex"] = b.hex()
            d["kind"] = b[8]
            d["f9"] = b[9]
            d["f31"] = b[0x31]
            d["deflink"] = struct.unpack_from("<I", b, 0x18)[0]
            d["cls"] = d["type"] >> 12 & 0x1f
            d["tsize"] = d["type"] & 0xfff
        except MemoryError:
            d.update(kind=-1, f9=0, f31=0, deflink=0, cls=0, tsize=0)
        return d

    scoped = {}                                             # per thread: scopes of the function, read just before they go

    def scopes(t, c):
        """the front end's scope markers (0x598 begin with its list of locals, 0x599 end) at ItfRemoveScopes"""
        try:
            f = il.func()
            p, st, L, n, k = t.u32(t.u32(t.u32(f + 8)) + 0x1c), [], [], 0, 0
            while p and n < 200000:
                n += 1
                b = t.mem(p, 0x2c)
                op = struct.unpack_from("<I", b, 8)[0] & 0xffff
                if b[0xc] == 0x16 and op == 0x598:
                    fe, q = [], struct.unpack_from("<I", b, 0x28)[0]
                    while q and len(fe) < 4000:
                        fe.append(t.u32(q + 4))
                        q = t.u32(q)
                    L.append({"up": st[-1] if st else None, "fe": fe, "rows": [], "lo": k})
                    st.append(len(L) - 1)
                elif b[0xc] == 0x16 and op == 0x599:
                    if st:
                        L[st.pop()]["hi"] = k
                elif b[0xd] & 1 and b[0xc] not in (0x17, 0x18):
                    k += 1
                    if st:
                        L[st[-1]]["rows"].append(p)
                p = struct.unpack_from("<I", b, 4)[0]
            for x in L:                                     # the function's own scope holds every instruction
                x["whole"] = x["up"] is None and x["lo"] == 0 and x.get("hi", k) == k
            scoped[t.tid] = (f, L)
        except MemoryError:
            pass

    def hook(t, c, saved=None, where=point):
        try:
            f = il.func()
            nm = t.cstr(t.u32(t.u32(f) + 4), 400)
        except MemoryError:
            return None
        if only and not only(nm):
            return None
        if span:
            if nm != span[2]:
                return None
            if where == span[0] + ":enter":
                live[nm] = 1
            if live.get(nm) != 1:
                return None
            if where == span[1] + ":leave":
                live[nm] = 2
        if last.get(t.tid) != (f, nm):
            last[t.tid] = (f, nm)
            il.reset()
        try:
            rows = il.read(f)
        except MemoryError:
            return None
        labels, syms, formals = {}, {}, []
        for r in rows:
            if r["kind"] == 0x1a:
                n = len({v for v in labels.values()}) + 1
                labels[r["p"]] = n
                try:
                    labels[t.u32(r["p"] + 0x2c)] = n       # the label record a branch's code-address leaf holds
                except MemoryError:
                    pass
        need = set()

        def ext(o):
            try:
                b = t.mem(o["p"], 0x40)
                o["hex"] = b.hex()
                o["def"] = struct.unpack_from("<I", b, 0x18)[0]
                o["lfl"] = struct.unpack_from("<I", b, 0x1c)[0]
                if o["k"] == 6:                             # alias class of a memory operand
                    o["al"] = struct.unpack_from("<I", b, 0x28)[0]
            except MemoryError:
                o["def"], o["lfl"] = 0, 0
            if o["k"] in (1, 2, 3) and o.get("sym"):
                need.add(o["sym"])
            if o["k"] in (5, 6) and o.get("msym"):
                need.add(o["msym"])
            if o["k"] == 4:
                if o["target"] in labels:
                    o["label"] = labels[o["target"]]
                else:
                    try:                                    # a function: the front end's record, name at +4
                        nm2 = t.cstr(t.u32(o["target"] + 4), 400)
                        o["callee"] = nm2 if nm2 and all(32 < ord(ch) < 127 for ch in nm2) else "?%x" % o["target"]
                    except MemoryError:
                        o["callee"] = "?%x" % o["target"]

        for r in rows:
            try:
                r["hex"] = t.mem(r["p"], 0x40).hex()
                if r["kind"] == 0x1a:                       # the label record a branch points at
                    r["lrec"] = t.mem(t.u32(r["p"] + 0x2c), 0x60).hex()
            except MemoryError:
                r.setdefault("hex", "")
            for o in r.get("src", []) + r.get("dst", []):
                ext(o)
            if r["kind"] == 0x17 and not formals:
                try:
                    formals = il.leaves(t.u32(r["p"] + 0x2c))
                    for o in formals:
                        ext(o)
                except MemoryError:
                    formals = []
        for r in rows:
            if not r["fl"] & 1:
                continue
            try:
                if r["kind"] == 0x12:                       # intrinsic: its number
                    r["intr"] = t.u32(r["p"] + 0x48)
                elif r["kind"] == 0x13:                     # switch: default label, (low, high, label) per case range
                    d = t.u32(r["p"] + 0x3c)
                    r["default"] = labels.get(d)
                    r["table"] = t.u8(r["p"] + 0x50) & 1
                    q, cs = t.u32(r["p"] + 0x40), []
                    while q and len(cs) < 4000:
                        cs.append((t.i32(q + 0x10), t.i32(q + 0x14), labels.get(t.u32(q + 0x18))))
                        q = t.u32(q + 4)
                    r["cases"] = cs
            except MemoryError:
                pass
        for s in sorted(need):
            try:
                syms[s] = symrec(s)
                b = syms[s].get("base")
                if b and b != s and b not in syms:          # the object a member symbol belongs to
                    syms[b] = symrec(b)
            except MemoryError:
                pass
        fe, S = {}, []
        for s, d in syms.items():
            if d.get("base") in (s, 0, None):
                try:
                    fe[t.u32(s + 4)] = s
                except MemoryError:
                    pass
        if scoped.get(t.tid, (0,))[0] == f:
            S = [{"up": x["up"], "syms": [fe[y] for y in x["fe"] if y and y in fe], "n": len(x["fe"]), "rows": x["rows"],
                  "whole": x["whole"], "lo": x["lo"], "hi": x.get("hi")}
                 for x in scoped[t.tid][1]]
        out[(nm, where) if isinstance(point, tuple) else nm] = {"name": nm, "rows": rows, "syms": syms, "formals": formals, "labels": labels, "scopes": S,
                   "cfg": flow(t, f)}
        if seq and nm not in closed:
            order.append((where, nm, out[(nm, where) if isinstance(point, tuple) else nm]))
            if where == "GlobalOptimize:enter" and not span:
                closed.add(nm)
        return None

    want = {}
    for pt in list(seq) + ([span[0] + ":enter", span[1] + ":leave"] if span else ["GlobalOptimize:enter"]) if seq else list(point) if isinstance(point, tuple) else [point]:
        name, when = pt.split(":")
        want.setdefault(name, {})[when] = pt

    def on(name, d):
        name = int(name[1:], 16) if name[0] == "@" else name  # "@10065b40": a routine by address (overloaded names)
        e = (lambda t, c: hook(t, c, None, d["enter"]) or 1) if "enter" in d else (lambda t, c: 1)
        if "leave" in d:
            t.on(name, enter=e, leave=lambda t, c, sv: hook(t, c, sv, d["leave"]))
        else:
            t.on(name, enter=lambda t, c: hook(t, c, None, d["enter"]))
    if "ItfRemoveScopes" not in want:
        t.on("ItfRemoveScopes", enter=scopes)
    for name, d in want.items():
        on(name, d)
    r = t.run(text, list(flags or DEFAULT_FLAGS), timeout=timeout)
    return {"rc": r["rc"], "out": r.get("out", ""), "funcs": out, "seq": order}


def leaftext(F, o, raw=False):
    k = o["k"]
    ty = ":%d/%d" % (o["size"], o["cls"]) if raw else ""
    if k in (1, 2, 3):
        s = F["syms"].get(o.get("sym"), {})
        nm = s.get("name") or "t%d" % s.get("id", -1)
        if k == 1:
            return nm + ty + ("'" if o.get("def") else "")
        return ("&" if k == 3 else "") + nm + "." + str(o["size"]) + (ty if raw else "") + \
            ("{k%d}" % s.get("kind", -1) if raw else "")
    if k == 4:
        return "@L%d" % o["label"] if "label" in o else "@" + str(o.get("callee"))
    if k in (5, 6):
        by_p = F.get("_by_p", {})
        parts = []
        if o.get("msym"):
            s = F["syms"].get(o["msym"], {})
            parts.append(s.get("name") or "t%d" % s.get("id", -1))
        for key, mul in (("base", ""), ("index", "*%d" % (1 << o["scale"]))):
            if o.get(key):
                q = by_p.get(o[key])
                parts.append((leaftext(F, q, raw) if q else "?%x" % o[key]) + mul)
        if o["disp"] or not parts:
            parts.append("%d" % o["disp"])
        return ("lea" if k == 5 else "") + "[" + "+".join(parts) + "]" + (ty if raw else "." + str(o["size"]))
    if k == 7:
        return "#%d" % o["val"] + ty
    if k == 8:
        return "#f" + o["fbytes"][:16] + ty
    return "k%x" % k


def lines(F, raw=False):
    out = []
    if F["formals"]:
        F["_by_p"] = {}
        out.append("  formals: " + ", ".join(leaftext(F, o, raw) for o in F["formals"]))
    for r in F["rows"]:
        if not r["fl"] & 1:
            if r["kind"] == 0x1a:
                out.append("L%d:" % F["labels"][r["p"]] + ("    ; " + " ".join(
                    r["hex"][i:i + 8] for i in range(16, 112, 8)) if raw and r.get("hex") else ""))
            elif raw and r["kind"] == 0x16:
                out.append("  -- pragma %03x" % r["op"])
            continue
        ops = r["src"] + r["dst"]
        F["_by_p"] = {o["p"]: o for o in ops}
        inner = set()
        for o in ops:
            if o["k"] in (5, 6):
                inner.add(o["base"])
                inner.add(o["index"])
        d = [leaftext(F, o, raw) for o in r["dst"] if o["p"] not in inner and o["k"] not in (0xa, 0xb)]
        s = [leaftext(F, o, raw) for o in r["src"] if o["p"] not in inner and o["k"] not in (0xa, 0xb)]
        head = "op_%03x" % r["op"]
        if raw:
            head += " cc%d k%x ty%d/%d" % (r["cc"], r["kind"], r["ty"] & 0xfff, r["ty"] >> 12 & 0x1f)
        out.append("  %-10s %s%s%s    ; line %d" % (head, ", ".join(d), " <- " if d or s else "", ", ".join(s),
                                                     r["line"]))
    return out


# ---- statements: the tuple list folded back into expression trees
BINOP = {0x52c: "+", 0x52d: "-", 0x52e: "*", 0x530: "<<", 0x531: "&", 0x532: "|", 0x533: "^", 0x534: "/",
         0x535: "%", 0x537: ">>"}
UNOP = {0x515: "~", 0x516: "-"}
REL = {1: "==", 2: "!=", 3: "<", 4: ">", 5: "<=", 6: ">="}
CLS = {1: "s", 2: "u", 5: "f", 8: "v", 9: "c"}


def tname(size, cls):
    return "%s%d" % (CLS.get(cls, "k%d" % cls), size)


class Stmts:
    """the statements of one function's IL0.  .out = [(kind, text, row)], kind in
    asg store tmp call if goto ret switch label other;  text is canonical: formals P0.., locals L1.., compiler
    temporaries with storage T1.., globals G1.. (name kept in .gname), callees by name; anon=True drops the numbers"""

    def __init__(self, F, anon=False):
        self.F, self.anon = F, anon
        self.syms = F["syms"]
        self.names, self.gname = {}, {}
        self.cnt = {"L": 0, "T": 0, "G": 0, "X": 0}
        for i, o in enumerate(F["formals"]):
            self.names[self.key(o.get("sym"))] = "P%d" % i if not anon else "P"
        self.analyse()
        self.out = []
        self.build()

    def analyse(self):
        """which tuple defines each expression temporary, and how often it is used"""
        self.defs, self.uses = {}, {}
        rows = [r for r in self.F["rows"] if r["fl"] & 1]
        for r in rows:
            ops = r["src"] + r["dst"]
            inner = self.inner(ops)
            for o in r["dst"]:
                if o["k"] == 1 and o["p"] not in inner and self.istemp(o):
                    self.defs[self.key(o["sym"])] = r
            for o in ops:
                if o["k"] == 1 and self.istemp(o) and (o in r["src"] or o["p"] in inner):
                    k = self.key(o["sym"])
                    self.uses[k] = self.uses.get(k, 0) + 1

    def inner(self, ops):
        s = set()
        for o in ops:
            if o["k"] in (5, 6):
                s.add(o.get("base"))
                s.add(o.get("index"))
        s.discard(0)
        return s

    def key(self, s):
        d = self.syms.get(s)
        return (d.get("base") or s) if d else s

    def istemp(self, o):
        d = self.syms.get(o.get("sym"))
        return bool(d) and not d.get("phys") and not d.get("name")

    def symname(self, o):
        s = o.get("sym")
        d = self.syms.get(s, {})
        k = self.key(s)
        if k not in self.names:
            kind = d.get("kind")
            c = "L" if kind == 4 else "T" if kind == 3 else "P" if kind == 5 else "G" if d.get("name") else "X"
            if c in self.cnt:
                self.cnt[c] += 1
            self.names[k] = c if self.anon or c == "P" else "%s%d" % (c, self.cnt[c])
            if c == "G":
                self.gname[self.names[k]] = d.get("name")
        nm = self.names[k]
        off = d.get("off", 0) if (d.get("base") or s) != s else 0
        return nm + ("+%d" % off if off else "")

    def leaf(self, o, by_p, depth=0):
        k = o["k"]
        ty = tname(o["size"], o["cls"])
        if k == 1:
            if not self.istemp(o):
                return "reg"
            key = self.key(o["sym"])
            r = self.defs.get(key)
            if r is None:
                return "t?:" + ty
            if self.uses.get(key, 0) == 1 and depth < 60:
                e = self.expr(r, depth + 1)
            else:
                e = self.tmpname(key)
            d = [x for x in r["dst"] if x["k"] == 1]
            if d and (d[0]["size"] != o["size"] or d[0].get("sym") != o.get("sym")) and o["size"] < d[0]["size"]:
                return "(%s)%s" % (ty, e)                   # a narrower part of the value: truncation
            return e
        if k == 2:
            return "%s:%s" % (self.symname(o), ty)
        if k == 3:
            return "&%s" % self.symname(o)
        if k == 4:
            if "label" in o:
                return "L" if self.anon else "L%d" % o["label"]
            return "@fn" if self.anon else "@" + str(o.get("callee")).split("@")[0].lstrip("?")
        if k in (5, 6):
            parts = []
            if o.get("msym"):
                parts.append(self.symname({"sym": o["msym"]}))
            for kk, mul in (("base", ""), ("index", "*%d" % (1 << o["scale"]))):
                if o.get(kk):
                    q = by_p.get(o[kk])
                    parts.append((self.leaf(q, by_p, depth + 1) if q else "?") + mul)
            if o["disp"] or not parts:
                parts.append("%d" % o["disp"])
            a = "+".join(parts)
            return ("&[%s]" if k == 5 else "[%s]:" + ty) % a
        if k == 7:
            return "#%d" % o["val"]
        if k == 8:
            return "#f%s" % o["fbytes"][:16]                 # kept as an 8-byte double for both sizes
        return "k%x" % k

    def tmpname(self, key):
        if key not in self.names:
            self.cnt["X"] += 1
            self.names[key] = "t" if self.anon else "t%d" % self.cnt["X"]
        return self.names[key]

    def tops(self, r):
        ops = r["src"] + r["dst"]
        inner = self.inner(ops)
        by_p = {o["p"]: o for o in ops}
        src = [o for o in r["src"] if o["p"] not in inner and o["k"] not in (0xa, 0xb)]
        dst = [o for o in r["dst"] if o["p"] not in inner and o["k"] not in (0xa, 0xb)]
        return src, dst, by_p

    def relcode(self, r):
        try:
            return int.from_bytes(bytes.fromhex(r["hex"])[0x3c:0x40], "little")
        except (ValueError, KeyError):
            return 0

    def expr(self, r, depth=0):
        """the value a tuple computes, as text"""
        src, dst, by_p = self.tops(r)
        a = [self.leaf(o, by_p, depth) for o in src]
        op = r["op"]
        ty = tname(r["ty"] & 0xfff, r["ty"] >> 12 & 0x1f)
        if op in (0x510, 0x50d) and len(a) == 1:
            return a[0]
        if op == 0x514 and len(a) == 1:
            return "(%s)%s" % (ty, a[0])
        if op in UNOP and len(a) == 1:
            return "%s%s" % (UNOP[op], a[0])
        if op in BINOP and len(a) == 2:
            return "(%s %s %s)" % (a[0], BINOP[op] + ("" if ty in ("s4", "s8") else ty), a[1])
        if op == 0x53d and len(a) == 2:
            return "cmp%s(%s, %s)" % (ty[0], a[0], a[1])
        if op == 0x552 and len(a) == 3:
            return "(%s %s ? %s : %s)" % (a[0], REL.get(self.relcode(r), "r%d" % self.relcode(r)), a[1], a[2])
        if op == 0x545:
            return "%s(%s)" % (a[0] if a else "?", ", ".join(a[1:]))
        return "op_%03x(%s)" % (op, ", ".join(a))

    def build(self):
        F = self.F
        for r in F["rows"]:
            if not r["fl"] & 1:
                if r["kind"] == 0x1a:
                    self.out.append(("label", "L%d:" % F["labels"][r["p"]] if not self.anon else "L:", r))
                continue
            src, dst, by_p = self.tops(r)
            op = r["op"]
            if dst and dst[0]["k"] == 1 and self.istemp(dst[0]):
                key = self.key(dst[0]["sym"])
                n = self.uses.get(key, 0)
                if n == 1:
                    continue                                 # folded into its one use
                if n == 0 and op == 0x545:
                    self.out.append(("call", self.expr(r), r))
                else:
                    self.out.append(("tmp", "%s = %s" % (self.tmpname(key), self.expr(r)), r))
                continue
            if op == 0x545:
                self.out.append(("call", self.expr(r), r))
            elif op == 0x546:
                a = [self.leaf(o, by_p) for o in src]
                rel = REL.get(r["cc"] & 0x1f, "r%d" % (r["cc"] & 0x1f))
                self.out.append(("if", "if%s (%s %s) goto %s" % ("" if r["cc"] & 0x20 else "N", a[-1] if a else "?",
                                                                rel, a[0] if a else "?"), r))
            elif op in (0x547, 0x103):
                a = [self.leaf(o, by_p) for o in src]
                self.out.append(("goto", "goto %s" % (a[0] if a else "?") + ("" if op == 0x547 else " (jmp)"), r))
            elif op == 0x528:
                a = [self.leaf(o, by_p) for o in src]
                self.out.append(("ret", "ret %s" % ", ".join(a), r))
            elif op == 0x550:
                a = [self.leaf(o, by_p) for o in src]
                self.out.append(("switch", "switch %s" % ", ".join(a), r))
            elif dst:
                d = dst[0]
                kind = "store" if d["k"] == 6 else "asg"
                self.out.append((kind, "%s = %s" % (self.leaf(d, by_p), self.expr(r)), r))
            else:
                self.out.append(("other", self.expr(r), r))

    def text(self):
        return [t for _k, t, _r in self.out]


# ---- like for like at IL0: a true source against the reader's candidate (a RANKING instrument: it says which kind
# ---- of compiler input the reader gets wrong, so that the routine deciding it is read next; never a source of rules)
TYPE_RE = re.compile(r":[sufkcv]\d+|\([sufkcv]\d+\)|cmp[sufkcv]|(?<=[-+*/%&|^<>])[sufkcv]\d+(?= )")
CONST_RE = re.compile(r"#f?-?[0-9a-f]+")


def target(funcs, va=None, name=None):
    if name is not None and name in funcs:
        return funcs[name]
    if va is not None:
        k = [n for n in funcs if ("fun_%x" % va) in n.lower()]
        if k:
            return funcs[k[0]]
    return max(funcs.values(), key=lambda F: len(F["rows"])) if funcs else None


def pair_class(a, b):
    """how two aligned statements of the same kind differ: type / const / type+const / shape"""
    if TYPE_RE.sub("", a) == TYPE_RE.sub("", b):
        return "type"
    ca, cb = CONST_RE.sub("#", a), CONST_RE.sub("#", b)
    if ca == cb:
        return "const"
    if TYPE_RE.sub("", ca) == TYPE_RE.sub("", cb):
        return "type+const"
    return "shape"


def il0diff(addr, bench):
    """statement lists of the true source and of the reader's best candidate, aligned"""
    import difflib
    import rcprov
    import rctruth
    v = rctruth.verified(addr)
    if not v:
        return {"addr": addr, "err": "no verified text"}
    cand = rcprov.candidate(addr, bench)
    if cand is None:
        return {"addr": addr, "err": "no candidate"}
    rt = capture(v["text"], [x for x in v["flags"] if x != "/w"] + ["/w"])
    Ft = target(rt["funcs"], name=v["name"]) if v["name"] in rt["funcs"] else None
    if Ft is None:
        return {"addr": addr, "err": "truth: target not captured (rc %s)" % rt["rc"]}
    rc_ = capture(cand[0], [x for x in cand[1] if x != "/w"] + ["/w"])
    Fc = target(rc_["funcs"], va=int(addr, 16))
    if Fc is None:
        return {"addr": addr, "err": "candidate: nothing captured (rc %s)" % rc_["rc"]}
    St, Sc, At, Ac = Stmts(Ft), Stmts(Fc), Stmts(Ft, anon=True), Stmts(Fc, anon=True)
    a, b = At.text(), Ac.text()
    out = {"addr": addr, "rows": cand[2], "nT": len(a), "nC": len(b), "same": 0, "hunks": [],
           "tlocals": St.cnt["L"], "clocals": Sc.cnt["L"], "ttmp": St.cnt["X"], "ctmp": Sc.cnt["X"]}
    for tag, i1, i2, j1, j2 in difflib.SequenceMatcher(None, a, b, autojunk=False).get_opcodes():
        if tag == "equal":
            out["same"] += i2 - i1
            continue
        tk, ck = [St.out[i][0] for i in range(i1, i2)], [Sc.out[j][0] for j in range(j1, j2)]
        if tk == ck:
            cls = "sub " + ",".join(sorted({"%s:%s" % (k, pair_class(x, y))
                                            for k, x, y in zip(tk, a[i1:i2], b[j1:j2])}))
        else:
            cls = "T[%s] C[%s]" % (",".join(tk), ",".join(ck))
        out["hunks"].append({"cls": cls, "t": St.text()[i1:i2], "c": Sc.text()[j1:j2]})
    return out


def il0census(sample, bench, limit=None, part=None):
    """il0diff of every non-exact function of a sample that has a true source: runs/il0diff/<addr>_<bench>.json"""
    import time
    import rcbench
    out = ROOT / "runs" / "il0diff"
    out.mkdir(exist_ok=True)
    rows = {}
    for ln in (ROOT / "runs" / ("rcbench_%s.jsonl" % bench)).read_text(encoding="utf-8").splitlines():
        if ln.strip():
            r = json.loads(ln)
            rows[r["addr"]] = r
    addrs = rcbench.sample(sample)
    if part:
        addrs = addrs[part[0]::part[1]]
    done = 0
    for adr in addrs:
        r = rows.get(adr)
        if r is None or r.get("status") != "ok" or r.get("best_rows") == 0:
            continue
        f = out / ("%s_%s.json" % (adr, bench))
        if f.exists():
            continue
        if limit is not None and done >= limit:
            break
        t0 = time.time()
        try:
            d = il0diff(adr, bench)
        except Exception as e:                                 # noqa: BLE001
            d = {"addr": adr, "err": "exception " + str(e)[:160]}
        f.write_text(json.dumps(d), encoding="utf-8")
        done += 1
        print(adr, d.get("err") or "rows %s  T %d C %d same %d hunks %d" % (
            d["rows"], d["nT"], d["nC"], d["same"], len(d["hunks"])), "%.1f s" % (time.time() - t0), flush=True)
    return done


def il0table(bench, top=40):
    """the census table: hunk classes by the number of functions that have them"""
    import collections
    fn, hk, n, err, ident = collections.Counter(), collections.Counter(), 0, 0, 0
    ex = {}
    for f in sorted((ROOT / "runs" / "il0diff").glob("*_%s.json" % bench)):
        d = json.loads(f.read_text(encoding="utf-8"))
        if d.get("err"):
            err += 1
            continue
        n += 1
        if not d["hunks"]:
            ident += 1
        for c in {h["cls"] for h in d["hunks"]}:
            fn[c] += 1
            ex.setdefault(c, d["addr"])
        for h in d["hunks"]:
            hk[h["cls"]] += 1
    print("functions %d (errors %d); identical statement lists %d" % (n, err, ident))
    for c, k in fn.most_common(top):
        print("%4d fns %5d hunks  %-60s e.g. %s" % (k, hk[c], c[:60], ex[c]))


def main(argv):
    if not argv:
        print(__doc__)
        return 2
    if argv[0] in ("diff", "census", "table"):
        bench = argv[argv.index("--bench") + 1]
        if argv[0] == "diff":
            d = il0diff(argv[1], bench)
            if d.get("err"):
                print(d["err"])
                return 1
            print("rows %s  T %d C %d same %d  locals T %d C %d" % (d["rows"], d["nT"], d["nC"], d["same"],
                                                                  d["tlocals"], d["clocals"]))
            for h in d["hunks"]:
                print("@@ " + h["cls"])
                for t in h["t"]:
                    print("  T " + t)
                for t in h["c"]:
                    print("  C " + t)
            return 0
        if argv[0] == "census":
            lim = int(argv[argv.index("--limit") + 1]) if "--limit" in argv else None
            print("done", il0census(argv[1], bench, lim))
            return 0
        il0table(bench)
        return 0
    flags, name, raw = list(DEFAULT_FLAGS), None, False
    i = 1
    while i < len(argv):
        if argv[i] == "--flags":
            flags = argv[i + 1].split()
            i += 1
        elif argv[i] == "--name":
            name = argv[i + 1]
            i += 1
        elif argv[i] == "--raw":
            raw = True
        i += 1
    r = capture(Path(argv[0]).read_text(encoding="utf-8"), flags)
    print("rc", r["rc"], "functions", len(r["funcs"]))
    if r["rc"]:
        print(r["out"][:600])
    for nm, F in r["funcs"].items():
        if name is not None and name not in nm:
            continue
        print("== %s" % nm)
        for ln in (Stmts(F).text() if "--stmts" in argv else lines(F, raw)):
            print(("  " if "--stmts" in argv else "") + ln)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
