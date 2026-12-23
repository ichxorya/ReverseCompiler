#!/usr/bin/env python3
"""rcstage: two sources of one function compared INSIDE the compiler, pass boundary by pass boundary.

The reverse compiler is a chain of inverse passes (bytes -> machine tuples -> tuples before the scheduler -> before
the register allocator -> before lowering -> before the optimizer -> C++).  This tool says which link is wrong.
Both sources are compiled under the tracer (rctrace); at every pass boundary the function's own instruction list
(the compiler's tuples, read by rcil) is turned into a canonical form: opcode, condition code, type, operand kinds,
sizes and constants (the SHAPE) plus the symbols each operand names.  Per boundary the two lists are

    =     the same shapes in the same order, the symbols map one to one, and the map keeps the order of the symbol
          numbers inside every numbering class (nothing the next pass can see differs)
    o     the same shapes and a one-to-one symbol map, but the symbol NUMBERS are ordered differently or a symbol
          sits in another numbering class (hidden state: ties in later passes can fall the other way)
    ~     the same shapes, but the symbols do not map one to one (one variable here is two there)
    p     the same shapes in another order
    <n>   n tuples differ (difflib over the shapes)

For a matched function the first source is the TRUE one (the submitted match) and the second a candidate of the
bytes -> source reader (rcdec): the first boundary from which the two stay different names the pass whose inverse
the reader gets wrong, and the last boundary at which they are still '=' / 'o' / '~' bounds it from the other side.

    python rc/rcstage.py one ADDR [--cand FILE] [--opts JSON] [--show POINT] [--ctx N]
    python rc/rcstage.py run SAMPLE [--max-rows N] [--procs 2] [--only A,B] [--exact]
                                   reads runs/rcbench_SAMPLE.jsonl; --exact: the exact matches too (control group)
    python rc/rcstage.py report SAMPLE
Results: runs/stage_SAMPLE.jsonl; opcode names learnt on the way: data/opnames.json.
"""
import collections
import difflib
import json
import sqlite3
import sys
import time
import traceback
from pathlib import Path

from rcpath import ROOT  # noqa: E402
import rccl  # noqa: E402
import rccmp  # noqa: E402
import rccoff  # noqa: E402
import rcil  # noqa: E402
import rctrace  # noqa: E402

OUT = ROOT / "runs"
OPN = ROOT / "data" / "opnames.json"
# pass boundaries in pipeline order (docs/compiler/rc_passes.md section 1); a boundary a function does not pass
# (Schedule with exception handling, ...) is simply absent
POINTS = ["dop2_InitialOptsAndSetup:enter", "GlobalOptimize:enter", "GlobalOptimize:leave", "Lower:enter",
          "Lower:leave", "Peeps:leave", "NColor:enter", "NColor:leave", "MdmInsertEntryExit:leave",
          "LoFinalLower:leave", "LateGlobalOptimize:leave", "Schedule:enter", "Schedule:leave",
          "EncEmitFunc:enter"]
SHORT = {"dop2_InitialOptsAndSetup:enter": "read", "GlobalOptimize:enter": "opt<", "GlobalOptimize:leave": "opt>",
         "Lower:enter": "low<", "Lower:leave": "low>", "Peeps:leave": "peep", "NColor:enter": "reg<",
         "NColor:leave": "reg>", "MdmInsertEntryExit:leave": "frame", "LoFinalLower:leave": "flow",
         "LateGlobalOptimize:leave": "late", "Schedule:enter": "sch<", "Schedule:leave": "sch>",
         "EncEmitFunc:enter": "emit"}
POST = set(POINTS[POINTS.index("NColor:leave"):])      # physical registers are assigned from here on


# ------------------------------------------------------------------------------------------------ capture
class Cap:
    """snapshots of ONE function (decorated name) at the boundaries, resolved to plain data while the compiler
    is stopped"""

    def __init__(self, want, points=None, patch=None):
        self.want = want
        self.t = rctrace.Tracer(patch=patch)
        self.il = rcil.IL(self.t)
        self.snaps = {}                       # point -> [snapshot, ...] in hit order
        self.seen = collections.Counter()     # decorated names seen (diagnostics)
        self.final = None                     # (op, size) of the emitted tuples, for the opcode names
        by = collections.defaultdict(dict)
        for pt in points or POINTS:
            nm, when = pt.split(":")
            by[nm][when] = pt
        for nm, w in by.items():
            try:
                self.t.on(nm, enter=self._enter(w.get("enter"), "leave" in w),
                          leave=self._leave(w["leave"]) if "leave" in w else None)
            except Exception as ex:           # noqa: BLE001  a name the image does not have
                self.snaps.setdefault("!missing", []).append("%s: %s" % (nm, ex))
        self.t.on("EncEmitFunc", enter=lambda t, c: 1, leave=self._emitted)

    def _name(self):
        t = self.t
        try:
            f = self.il.func()
            return f, t.cstr(t.u32(t.u32(f) + 4), 400)
        except MemoryError:
            return 0, ""

    def _enter(self, pt, arm):
        def h(t, c):
            if pt:
                self._snap(pt)
            return 1 if arm else None
        return h

    def _leave(self, pt):
        def h(t, c, saved=None):
            self._snap(pt)
            return None
        return h

    def _emitted(self, t, c, saved=None):
        f, nm = self._name()
        if nm != self.want:
            return None
        try:
            self.il.reset()
            self.final = [(r["op"], r["sz"]) for r in self.il.read(f) if r["fl"] & 1 and r["sz"]]
        except MemoryError:
            pass
        return None

    def _snap(self, pt):
        f, nm = self._name()
        self.seen[nm] += 1
        if nm != self.want:
            return
        try:
            self.il.reset()
            self.snaps.setdefault(pt, []).append(self._resolve(self.il.read(f)))
        except MemoryError as ex:
            self.snaps.setdefault(pt, []).append({"rows": [], "syms": [], "err": str(ex)})

    def _resolve(self, rows):
        il = self.il
        syms, sidx = [], {}
        labels = {}
        for r in rows:
            if r["kind"] == 0x1a:
                labels[r["p"]] = len(labels)

        def sym(p):
            if p in sidx:
                return sidx[p]
            d = il.sym(p)
            b = il.sym(d["base"])["id"] if d.get("base") else -1
            sidx[p] = len(syms)
            syms.append([d["id"], d.get("fl", 0) & 0xff, d.get("name") or "", d.get("size", 0),
                         d.get("type", 0) & 0x1ffff, d.get("off", 0), b])
            return sidx[p]

        def leaf(o, by_p):
            k = o["k"]
            if k == 1:
                d = il.sym(o["sym"])
                if d["phys"]:
                    return ["R", o["size"], o["cls"], d["id"]]
                return ["r", o["size"], o["cls"], o.get("phys", 0), sym(o["sym"])]
            if k in (2, 3):
                return ["s" if k == 2 else "&", o["size"], o["cls"], sym(o["sym"])]
            if k == 4:
                if o["target"] in labels:
                    return ["@L", labels[o["target"]]]
                return ["@f", sym(o["target"]) if o["target"] else -1]
            if k in (5, 6):
                b = (by_p.get(o["base"]) or il.leaf(o["base"])) if o["base"] else None
                x = (by_p.get(o["index"]) or il.leaf(o["index"])) if o["index"] else None
                return ["ea" if k == 5 else "m", o["size"], o["cls"], o["disp"], o["scale"],
                        sym(o["msym"]) if o["msym"] else -1, leaf(b, by_p) if b else None,
                        leaf(x, by_p) if x else None]
            if k == 7:
                return ["#", o["val"]]
            if k == 8:
                return ["#f", o["fbytes"]]
            return ["k%x" % k]

        out = []
        for r in rows:
            if not r["fl"] & 1:
                if r["kind"] != 0x16:
                    out.append(["N", r["kind"], labels.get(r["p"], -1)])
                continue
            ops = r["src"] + r["dst"]
            by_p = {o["p"]: o for o in ops}
            inner = set()
            for o in ops:
                if o["k"] in (5, 6):
                    inner.add(o["base"])
                    inner.add(o["index"])
            d = [leaf(o, by_p) for o in r["dst"] if o["p"] not in inner and o["k"] not in (0xa, 0xb)]
            s = [leaf(o, by_p) for o in r["src"] if o["p"] not in inner and o["k"] not in (0xa, 0xb)]
            out.append(["I", r["op"], r["cc"], r["ty"] & 0x1ffff, r["kind"], r["line"], d, s])
        return {"rows": out, "syms": syms}

    def run(self, text, flags, timeout=300):
        r = self.t.run(text, list(flags), timeout=timeout, want_obj=True)
        r["snaps"] = self.snaps
        r["final"] = self.final
        return r


def pick(snaps, pt):
    """the snapshot of a boundary: the first hit of an :enter point, the last of a :leave point"""
    v = snaps.get(pt)
    if not v:
        return None
    return v[0] if pt.endswith(":enter") else v[-1]


# ------------------------------------------------------------------------------------------------ canonical form
FLAGS0 = 353                  # register numbers from here on are the condition-code pseudo registers


def shapes(snap, post, relax=False):
    """[(shape, (symbol index, ...))] per tuple.
    Always: integer constants are cut to the tuple's operand size, a branch keeps only its condition (the 0x20
    bit of the byte differs between sources that give the same bytes).
    relax: signed and unsigned integers are one class; condition-code pseudo registers are left out; of a call
    only the target counts after register allocation (before it: target and arguments, not the returned value).
    Everything relax drops was seen to differ between two sources with identical bytes (the control group of
    `run --exact`), so it cannot decide the encoding."""
    def cls(c):
        return 1 if relax and c == 2 else c

    def ty(w):
        return (w & 0xfff) | cls(w >> 12 & 0x1f) << 12

    out = []
    for row in snap["rows"]:
        if row[0] == "N":
            out.append((("N", row[1]), ()))
            continue
        _i, op, cc, tw, kind, _line, dst, src = row
        refs = []
        size = tw & 0xfff
        mask = (1 << (8 * size)) - 1 if size in (1, 2, 4) else (1 << 64) - 1

        def lf(o):
            t = o[0]
            if t == "R":
                if relax and o[3] >= FLAGS0:
                    return None
                return ("R", o[1], cls(o[2]), o[3])
            if t == "r":
                if post and o[3]:               # allocated: the lifetime's own symbol no longer matters
                    if relax and o[3] >= FLAGS0:
                        return None
                    return ("R", o[1], cls(o[2]), o[3])
                refs.append(o[4])
                return ("r", o[1], cls(o[2]), 0)
            if t in ("s", "&"):
                refs.append(o[3])
                return (t, o[1], cls(o[2]))
            if t == "@L":
                return ("@L", o[1])
            if t == "@f":
                if o[1] >= 0:
                    refs.append(o[1])
                return ("@f",)
            if t in ("m", "ea"):
                if o[5] >= 0:
                    refs.append(o[5])
                return (t, o[1], cls(o[2]), o[3], o[4], o[5] >= 0, lf(o[6]) if o[6] else None,
                        lf(o[7]) if o[7] else None)
            if t == "#":
                return ("#", o[1] & mask)
            return tuple(o)
        if kind == 0x11:
            cc &= 0xf
        if relax and kind == 0xe:
            dst, tw = [], 0
            if post:
                src = src[:1]
        d = tuple(x for x in (lf(o) for o in dst) if x is not None)
        sr = tuple(x for x in (lf(o) for o in src) if x is not None)
        out.append(((op, cc, ty(tw), kind, d, sr), tuple(refs)))
    return out


def compare(a, b, post):
    """two snapshots of one boundary -> {"st", "na", "nb", "diff", "first", "sig", "inv", "cls", "sign"}.
    Signed and unsigned integers count as one class here (a difference in signedness alone is "sign": it shows as
    another opcode or condition code after lowering whenever it matters)"""
    res = {"na": len(a["rows"]), "nb": len(b["rows"])}
    A, B = shapes(a, post, True), shapes(b, post, True)
    sa, sb = [x[0] for x in A], [x[0] for x in B]
    res["sign"] = [x[0] for x in shapes(a, post)] != [x[0] for x in shapes(b, post)]
    if sa != sb:
        sm = difflib.SequenceMatcher(None, sa, sb, autojunk=False)
        d, first, sig = 0, None, []
        for tag, i1, i2, j1, j2 in sm.get_opcodes():
            if tag != "equal":
                d += max(i2 - i1, j2 - j1)
                if first is None:
                    first = i1
                if len(sig) < 24:
                    sig.append([[_ok(x) for x in sa[i1:i2]][:8], [_ok(x) for x in sb[j1:j2]][:8]])
        res.update(diff=d, first=first, sig=sig)
        res["st"] = "p" if collections.Counter(sa) == collections.Counter(sb) else str(d)
        return res
    fw, bw, iso = {}, {}, True
    for (_s, ra), (_s2, rb) in zip(A, B):
        for x, y in zip(ra, rb):
            if fw.setdefault(x, y) != y or bw.setdefault(y, x) != x:
                iso = False
    res["diff"] = 0
    if not iso:
        res["st"] = "~"
        return res
    # the symbol numbers: same numbering class, and the same order inside each class
    by = collections.defaultdict(list)
    clsmis = 0
    for x, y in fw.items():
        ia, ca = a["syms"][x][0], a["syms"][x][1]
        ib, cb = b["syms"][y][0], b["syms"][y][1]
        if ca != cb:
            clsmis += 1
        by[ca].append((ia, ib, ca, cb))
    inv = 0
    for _c, v in by.items():
        v.sort()
        for k in range(len(v) - 1):
            if v[k + 1][1] < v[k][1]:
                inv += 1
    res.update(inv=inv, cls=clsmis)
    res["st"] = "=" if not inv and not clsmis else "o"
    return res


def _ok(sh):
    """short key of a shape for difference signatures: opcode (hex) with the condition code, or the row kind"""
    if sh[0] == "N":
        return "N%x" % sh[1]
    return "%03x" % sh[0] + (".%x" % sh[1] if sh[1] else "")


# ------------------------------------------------------------------------------------------------ one function
def truth_source(addr):
    db = sqlite3.connect("file:%s?mode=ro" % (ROOT / "local" / "truth" / "ours.sqlite").as_posix(), uri=True)
    r = db.execute("select source from items where addr=? and source is not null and state in "
                   "('submitted','taken')", (addr,)).fetchone()
    return r[0] if r else None


def flags_of(addr):
    import rcbase
    return rcbase.flags_for(addr)


def build(text, flags, va, size, hint):
    """plain compile: (decorated name of the function, rows against the game, error text)"""
    r = rccl.compile_text(text, [f for f in flags if f != "/w"] + ["/w"], want_obj=True)
    if r["rc"] or not r.get("obj"):
        return None, None, (r["out"] or "")[-400:]
    G = rccmp.game(va, size)
    nm = rccl.pick(r["funcs"], hint) if hint else None
    if not nm:
        import rcwhy
        nm = rcwhy.pick_target(r["funcs"], G, va)
    if not nm:
        return None, None, "function not in the listing"
    O = rccmp.ours(r["funcs"][nm], rccoff.Obj(r["obj"]), nm, va)
    return nm, rccmp.compare(G, O, rccoff.Obj(r["obj"]))["rows"], None


def learn(final, funcs, nm):
    """opcode number -> mnemonic from the emitted tuples, which are the listing's instructions one to one"""
    ins = (funcs.get(nm) or {}).get("ins") or []
    if not final or len(final) != len(ins):
        return
    try:
        tab = json.loads(OPN.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        tab = {}
    ch = False
    for (op, _sz), x in zip(final, ins):
        w = (x.text or "").split()
        if not w:
            continue
        mn = w[1] if w[0] in ("lock", "rep", "repne") and len(w) > 1 else w[0]
        if mn.startswith("j") and mn not in ("jmp",):
            mn = "jcc"
        k = "%03x" % op
        c = tab.setdefault(k, {})
        c[mn] = c.get(mn, 0) + 1
        ch = True
    if ch:
        OPN.write_text(json.dumps(tab, sort_keys=True), encoding="utf-8")


def staged(text, flags, name, points=None):
    c = Cap(name, points)
    r = c.run(text, flags)
    if r.get("funcs"):
        learn(r.get("final"), r["funcs"], name)
    return r


def vector(addr, cand, truth=None, flags=None, points=None, keep=False):
    """the truth and a candidate of one matched function, boundary by boundary"""
    import rcbase
    import pdbfull
    va = int(addr, 16)
    size = (pdbfull.get(addr) or {}).get("size")
    fl = flags or flags_of(addr)
    T = truth or truth_source(addr)
    row = {"addr": addr, "size": size}
    if not T:
        row["status"] = "no truth"
        return row
    tn, trows, err = build(T, fl, va, size, rcbase.target_name(addr, T))
    if err or tn is None:
        row.update(status="truth does not build", err=(err or "")[-200:])
        return row
    row["truth_rows"] = trows
    cn, crows, err = build(cand, fl, va, size, "FUN_%x" % va)
    if err or cn is None:
        row.update(status="candidate does not build", err=(err or "")[-200:])
        return row
    row["cand_rows"] = crows
    ta = staged(T, fl, tn, points)
    tb = staged(cand, fl, cn, points)
    if ta["rc"] or tb["rc"]:
        row.update(status="traced compile failed")
        return row
    vec = []
    for pt in points or POINTS:
        a, b = pick(ta["snaps"], pt), pick(tb["snaps"], pt)
        if a is None or b is None:
            continue
        c = compare(a, b, pt in POST)
        c["pt"] = pt
        vec.append(c)
    row.update(status="ok", vec=vec)
    row.update(verdict(vec))
    if keep:
        row["_a"], row["_b"] = ta["snaps"], tb["snaps"]
    return row


def verdict(vec):
    """where the two part for good: 'pass' = the pass after the last boundary with the same shapes"""
    same = [k for k, c in enumerate(vec) if c["st"] in "=o~"]
    if not vec:
        return {"verdict": "no boundary"}
    if not same:
        return {"verdict": "never the same", "at": SHORT.get(vec[0]["pt"]), "d_opt": _d(vec, "GlobalOptimize:leave"),
                "d_reg": _d(vec, "NColor:enter")}
    k = same[-1]
    if k == len(vec) - 1:
        return {"verdict": "same to the end", "state": vec[k]["st"]}
    return {"verdict": "parts after", "at": SHORT.get(vec[k]["pt"]), "next": SHORT.get(vec[k + 1]["pt"]),
            "state": vec[k]["st"], "inv": vec[k].get("inv"), "cls": vec[k].get("cls"),
            "d_next": vec[k + 1].get("diff")}


def _d(vec, pt):
    for c in vec:
        if c["pt"] == pt:
            return c.get("diff")
    return None


def line(row):
    if row.get("status") != "ok":
        return "%s %s %s" % (row["addr"], row.get("status"), (row.get("err") or "")[-90:].replace("\n", " "))
    v = " ".join("%s:%s" % (SHORT.get(c["pt"], c["pt"]), c["st"]) for c in row["vec"])
    return "%s truth %s cand %3s | %s | %s %s" % (row["addr"], row.get("truth_rows"), row.get("cand_rows"), v,
                                               row.get("verdict"), row.get("at") or "")


# ------------------------------------------------------------------------------------------------ text
def opnames():
    try:
        tab = json.loads(OPN.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return {int(k, 16): max(v.items(), key=lambda kv: kv[1])[0] for k, v in tab.items()}


CC = ["o", "no", "b", "ae", "e", "ne", "be", "a", "s", "ns", "p", "np", "l", "ge", "le", "g"]


def text(snap, post, names=None, srcnames=False):
    """readable lines of a snapshot; symbols by their order of first appearance (v1, v2, ...), so that two
    snapshots that differ only in names print the same (srcnames: the source's own names are added)"""
    names = names if names is not None else opnames()
    order = {}

    def sy(i):
        if i < 0:
            return "?"
        s = snap["syms"][i]
        n = order.setdefault(i, len(order) + 1)
        return "v%d" % n + ("'%s" % s[2][:14] if srcnames and s[2] else "")

    def lf(o):
        t = o[0]
        if t == "R":
            return rcil.regname(o[3])
        if t == "r":
            if post and o[3]:
                return rcil.regname(o[3])
            return sy(o[4]) + ":%d%s" % (o[1], "u" if o[2] == 2 else "")
        if t in ("s", "&"):
            return ("&" if t == "&" else "") + sy(o[3]) + ":%d%s" % (o[1], "u" if o[2] == 2 else "")
        if t == "@L":
            return "@L%d" % o[1]
        if t == "@f":
            return "@" + sy(o[1])
        if t in ("m", "ea"):
            p = []
            if o[5] >= 0:
                p.append(sy(o[5]))
            if o[6]:
                p.append(lf(o[6]))
            if o[7]:
                p.append(lf(o[7]) + "*%d" % (1 << o[4]))
            if o[3] or not p:
                p.append("%d" % o[3])
            return ("lea" if t == "ea" else "") + "[" + "+".join(p) + "]:%d%s" % (o[1], "u" if o[2] == 2 else "")
        if t == "#":
            return "#%d" % o[1]
        if t == "#f":
            return "#f" + o[1][:16]
        return t
    out = []
    for row in snap["rows"]:
        if row[0] == "N":
            k = row[1]
            out.append("L%d:" % row[2] if k == 0x1a else "  -- %s" % rcil.NONINSTR.get(k, "kind%x" % k))
            continue
        _i, op, cc, tw, kind, ln, dst, src = row
        nm = names.get(op, "op_%03x" % op)
        if kind == 0x11 and cc & 0xf and nm in ("jcc",):
            nm = "j" + CC[cc & 0xf]
        elif cc:
            nm += ".%x" % cc
        out.append("  %-9s %s%s%s" % (nm + (":%d%s" % (tw & 0xfff, "u" if tw >> 12 & 0x1f == 2 else "")),
                                     ", ".join(lf(o) for o in dst), " <- " if dst or src else "",
                                     ", ".join(lf(o) for o in src)))
    return out


def show(row, pt, ctx=2):
    a, b = pick(row["_a"], pt), pick(row["_b"], pt)
    if a is None or b is None:
        return "no snapshot at %s" % pt
    post = pt in POST
    ta, tb = text(a, post), text(b, post)
    out = []
    for l in difflib.unified_diff(ta, tb, "truth", "candidate", n=ctx, lineterm=""):
        out.append(l)
    return "\n".join(out) or "(the same text)"


# ------------------------------------------------------------------------------------------------ batch
def candidate(addr, opts):
    import rcdec
    o = dict(opts or {})
    if o.get("flip"):
        o["flip"] = [tuple(f) for f in o["flip"]]
    return rcdec.decompile(addr, o)[0]


def _job(a):
    addr, opts, brows = a
    t0 = time.time()
    try:
        row = vector(addr, candidate(addr, opts))
    except Exception as ex:                                # noqa: BLE001
        row = {"addr": addr, "status": "error", "err": "%s: %s" % (type(ex).__name__, str(ex)[:160]),
               "tb": traceback.format_exc()[-500:]}
    row["bench_rows"] = brows
    row["secs"] = round(time.time() - t0, 1)
    return row


def run(sample, max_rows=None, procs=2, only=None, exact=False):
    src = OUT / ("rcbench_%s.jsonl" % sample)
    jobs = []
    for l in src.read_text(encoding="utf-8").split("\n"):
        if not l.strip():
            continue
        r = json.loads(l)
        if r["status"] != "ok" or (only and r["addr"] not in only):
            continue
        if not only and ((r["best_rows"] == 0 and not exact) or
                         (max_rows is not None and r["best_rows"] > max_rows)):
            continue
        jobs.append((r["addr"], r.get("best_opts") or {}, r["best_rows"]))
    out = OUT / ("stage_%s.jsonl" % sample)
    done = {}
    if out.exists() and not only:
        for l in out.read_text(encoding="utf-8").split("\n"):
            if l.strip():
                d = json.loads(l)
                done[d["addr"]] = d
    todo = [j for j in jobs if j[0] not in done]
    print("%d functions, %d already done" % (len(jobs), len(jobs) - len(todo)), flush=True)
    t0 = time.time()
    if procs > 1 and len(todo) > 1:
        import concurrent.futures as cf
        with cf.ProcessPoolExecutor(procs) as ex:
            it = ex.map(_job, todo)
            for row in it:
                done[row["addr"]] = row
                print(line(row), "%.0fs" % row["secs"], flush=True)
                if not only:
                    with open(out, "a", encoding="utf-8") as f:
                        f.write(json.dumps(row) + "\n")
    else:
        for j in todo:
            row = _job(j)
            done[row["addr"]] = row
            print(line(row), "%.0fs" % row["secs"], flush=True)
            if not only:
                with open(out, "a", encoding="utf-8") as f:
                    f.write(json.dumps(row) + "\n")
    print("%.0f s" % (time.time() - t0))
    report(list(done.values()))


def report(rows):
    ok = [r for r in rows if r.get("status") == "ok"]
    print("functions %d, compared %d; not compared: %s" % (
        len(rows), len(ok), dict(collections.Counter(r.get("status") for r in rows if r.get("status") != "ok"))))
    bad = [r for r in ok if r.get("truth_rows")]
    if bad:
        print("truth does not reproduce the game here (left out): %d" % len(bad))
    ok = [r for r in ok if not r.get("truth_rows")]
    c = collections.Counter()
    for r in ok:
        if r["verdict"] == "parts after":
            c[("parts in the pass after %s (state %s)" % (r["at"], r["state"]))] += 1
        else:
            c[r["verdict"]] += 1
    for k, v in c.most_common():
        print("  %3d  %s" % (v, k))
    # per boundary: how many are still the same there
    tot = collections.Counter()
    for r in ok:
        for x in r["vec"]:
            tot[(x["pt"], "same" if x["st"] in "=o~" else "perm" if x["st"] == "p" else "diff")] += 1
    for pt in POINTS:
        n = sum(tot[(pt, k)] for k in ("same", "perm", "diff"))
        if n:
            print("  %-6s same %3d  order %3d  differ %3d" % (SHORT[pt], tot[(pt, "same")], tot[(pt, "perm")],
                                                           tot[(pt, "diff")]))


def main(argv):
    if not argv:
        print(__doc__)
        return 2
    cmd = argv[0]

    def opt(k, d=None):
        return argv[argv.index(k) + 1] if k in argv else d
    if cmd == "one":
        addr = argv[1]
        if opt("--cand"):
            cand = Path(opt("--cand")).read_text(encoding="utf-8")
        else:
            cand = candidate(addr, json.loads(opt("--opts", "{}")))
        row = vector(addr, cand, keep=True)
        print(line(row))
        if row.get("status") == "ok":
            for c in row["vec"]:
                print("  %-6s %-3s tuples %3d / %3d  differ %s  inversions %s  class changes %s%s" % (
                    SHORT[c["pt"]], c["st"], c["na"], c["nb"], c.get("diff"), c.get("inv"), c.get("cls"),
                    "  (signedness differs)" if c.get("sign") else ""))
            if opt("--show"):
                full = [p for p in POINTS if SHORT[p] == opt("--show") or p == opt("--show")]
                print(show(row, full[0] if full else opt("--show"), int(opt("--ctx", "2"))))
    elif cmd == "run":
        only = set(opt("--only").split(",")) if opt("--only") else None
        run(argv[1], int(opt("--max-rows")) if opt("--max-rows") else None, int(opt("--procs", "2")), only,
            "--exact" in argv)
    elif cmd == "report":
        p = OUT / ("stage_%s.jsonl" % argv[1])
        report([json.loads(l) for l in p.read_text(encoding="utf-8").split("\n") if l.strip()])
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
