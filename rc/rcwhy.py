#!/usr/bin/env python3
"""rcwhy: a draft against the game's code, allocator decision by allocator decision, inside the real compiler.

No simulator.  The draft is compiled under the tracer (rctrace); the register allocator's own records give every
decision in processing order (rcncol); the final tuple list with encoded sizes (EncEmitFunc leave) ties each
lifetime to the emitted instructions; the game's instructions aligned by SHAPE (registers blanked) give the
register the game has for that lifetime.  The first decision that differs is forced to the game's register in the
real compiler (return value of NColDeterminePhysregAvail) and the compile repeated: rows that vanish are explained
by that one decision.

    explain(src, flags, va, size, name=None, max_force=12) -> {"rows0", "steps": [...], "rows", "forced": [...]}
CLI:  rcwhy.py ADDR [--src FILE] [--max K] [--show]      (source default: best pool draft; flags: the function's own)
"""
import difflib
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
import rccl  # noqa: E402
import rccmp  # noqa: E402
import rccoff  # noqa: E402
import rcil  # noqa: E402
import rcncol  # noqa: E402

NAME2 = {}
for _i in range(16):
    for _c, _tab in (("q", rcil.R64), ("d", rcil.R32), ("w", rcil.R16), ("b", rcil.R8)):
        NAME2[_tab[_i]] = (_i + 1, _c)
for _n, _b in (("ah", 1), ("ch", 2), ("dh", 3), ("bh", 4)):
    NAME2[_n] = (_b, "h")
REG_RE = re.compile(r"\b(r(?:1[0-5]|[89])[dwb]?|[re]?(?:ax|bx|cx|dx|si|di|bp|sp)|[abcd][lh]|sil|dil|bpl|spl|"
                    r"[xy]mm\d+)\b")
ORDER = [1, 2, 3, 9, 10, 11, 12, 4, 8, 7, 6, 15, 16, 13, 14]        # fixed order without "used callee-saved first"


def base_of(rid):
    """compiler register number -> 64-bit base number (1..16), None for non-integer registers"""
    return ((rid - 1) % 16) + 1 if 1 <= rid <= 64 else None


def regs(ops):
    """register names of an operand string in textual order -> [(base or name, class)], rsp left out"""
    out = []
    for m in REG_RE.finditer(ops):
        n = m.group(1)
        if n[1:3] == "mm":
            out.append((n, "x"))
        elif NAME2[n][0] != 5:
            out.append(NAME2[n])
    return out


def shape(g):
    def f(m):
        n = m.group(1)
        if n[1:3] == "mm":
            return "X"
        b, c = NAME2[n]
        return n if b == 5 else "R" + c
    s = REG_RE.sub(f, g.key)
    s = re.sub(r"\[rsp \+ (?:0x[0-9a-f]+|\d+)\]", "[rsp + D]", s)
    if g.mn in ("sub", "add") and g.ops.startswith("rsp,"):
        s = g.mn + " rsp, I"
    return s


class Why(rcncol.NCol):
    def __init__(self, target, force=None, patch=None, order=None, prio=True, fix=None):
        self.target, self.force = target, dict(force or {})
        self.order = order                      # [[pre-schedule instruction indices in the wanted order], ...]
        self.fix = fix                          # {pre-schedule index: [("src"|"dst", n, displacement)]}
        super().__init__(patch=patch)
        self.il = rcil.IL(self.t)
        self.rec = None
        self.sched_tid = None
        self.applied = 0
        self.t.on("EncEmitFunc", enter=lambda t, c: 1, leave=self._emitted)
        # the list is read (and an order injected) once the scheduler has moved its prologue / epilogue markers
        self.t.on("SchmdAdjustProEpi", enter=lambda t, c: c.ecx, leave=self._sched_in)
        self.t.on("Schedule", enter=lambda t, c: 1, leave=self._sched_out)
        self.t.on("DagBuildGraph", enter=self._unit)
        self.t.on("SchmdBreakDep", enter=self._broke)
        if prio:
            self.t.on("SchAddToReadyList", enter=self._ready)

    # ---- the scheduler: the tuple list it is given, its units, each node's priority; optional injected order
    def _sched_in(self, t, c, func):
        rec = self.rec
        if rec is None or func != rec.get("func") or rec.get("pre") is not None:
            return
        il = self.il
        il.reset()
        rows = il.read(func)
        ins = [k for k, r in enumerate(rows) if r["fl"] & 1]
        rec["pre"] = [{"p": rows[k]["p"], "op": rows[k]["op"], "line": rows[k]["line"], "kind": rows[k]["kind"],
                       "pos": k} for k in ins]
        rec["prepos"] = {r["p"]: k for k, r in enumerate(rows)}
        rec["premem"] = [self._mem(rows[k]) for k in ins]
        for e, lst in (self.fix or {}).items():
            for which, n, disp in lst:
                lf = rows[ins[e]][which]
                if n < len(lf) and lf[n]["k"] in (5, 6) and lf[n]["disp"] != disp:
                    t.poke32(lf[n]["p"] + 0x38, disp & 0xffffffff)
        rec["units"], rec["sch"], rec["breaks"] = [], {}, []
        self.sched_tid = t.tid
        if not self.order:
            return
        seq = [r["p"] for r in rows]
        lo, hi = len(seq), -1
        for grp in self.order:
            slots = sorted(ins[e] for e in grp)
            for n, pos in enumerate(slots):
                seq[pos] = rows[ins[grp[n]]]["p"]
            lo, hi = min(lo, slots[0]), max(hi, slots[-1])
        if hi < 0 or lo < 1 or hi + 1 >= len(seq):
            return
        for k in range(lo - 1, hi + 1):
            t.poke32(seq[k] + 4, seq[k + 1])
            t.poke32(seq[k + 1] + 0x18, seq[k])
        self.applied = len(self.order)

    @staticmethod
    def _mem(row):
        """memory operands of a tuple -> [(list, ordinal, displacement, base leaf, index leaf)]"""
        return [(w, n, o["disp"], o.get("base"), o.get("index")) for w in ("src", "dst")
                for n, o in enumerate(row.get(w) or []) if o["k"] in (5, 6)]

    @staticmethod
    def disp_fix(rec):
        """displacements the scheduler rewrote (a broken dependency): {pre index: [(list, ordinal, final disp)]}"""
        fm = {ft["p"]: ft.get("mem") or [] for ft in rec.get("fin") or []}
        out = {}
        for e, pr in enumerate(rec["pre"]):
            a, b = rec["premem"][e], fm.get(pr["p"])
            if b is None or len(a) != len(b):
                continue
            ch = [(y[0], y[1], y[2]) for x, y in zip(a, b) if x[:2] == y[:2] and x[2] != y[2]]
            if ch:
                out[e] = ch
        return out

    def _sched_out(self, t, c, saved):
        if self.sched_tid == t.tid:
            self.sched_tid = None

    def _unit(self, t, c):
        if self.sched_tid == t.tid and self.rec is not None:
            tl = t.tls()                                 # the driver keeps the unit's first and last tuple here
            self.rec["units"].append((t.u32(tl + 0x11414), t.u32(tl + 0x11418)))

    def _broke(self, t, c):
        if self.sched_tid == t.tid and self.rec is not None:
            e = c.ecx
            self.rec["breaks"].append((t.u32(t.u32(e + 8) + 0x1c), t.u32(t.u32(e + 0xc) + 0x1c),
                                       t.u8(e + 0x16) & 0x1f))

    def unit_groups(self=None, rec=None):
        """per scheduling unit, the pre-schedule instruction indices in the order the scheduler emitted them"""
        pre, pos = rec["pre"], rec["prepos"]
        fin_at = {ft["p"]: n for n, ft in enumerate(rec.get("fin") or [])}
        out = []
        for a, b in rec["units"]:
            if a not in pos or b not in pos:
                continue
            es = [e for e, pr in enumerate(pre) if pos[a] <= pr["pos"] <= pos[b] and pr["p"] in fin_at]
            out.append(sorted(es, key=lambda e: fin_at[pre[e]["p"]]))
        return out

    def _ready(self, t, c):
        if self.sched_tid == t.tid and self.rec is not None:
            n = c.ecx
            tp = t.u32(n + 0x1c)
            if tp not in self.rec["sch"]:
                self.rec["sch"][tp] = (t.u32(n + 0x30), t.u16(n + 0x3a))

    def _fname(self):
        t = self.t
        try:
            f = t.u32(t.tls() + 0xdccc)
            return f, t.cstr(t.u32(t.u32(f) + 4), 400)
        except MemoryError:
            return 0, ""

    def _liveness(self, t, c):
        f, nm = self._fname()
        if nm != self.target:
            self.cur = None
            return
        super()._liveness(t, c)
        self.cur["func"], self.cur["name"] = f, nm
        self.rec = self.cur

    def _avail_out(self, t, c, s):
        if s is None:
            return
        super()._avail_out(t, c, s)
        d = self.cur["order"][-1]
        s["key"] = (d["idx"], s["start"], s["end"])
        w = self.force.get(s["key"])
        nat = s["reg"]
        if w and nat and nat <= 64:
            new = w + ((nat - 1) // 16) * 16
            if new != nat:
                c.set("eax", self._pb + new * 100)
                s["forced"] = new

    def _emitted(self, t, c, saved):
        rec = self.rec
        if rec is None or rec.get("fin") is not None:
            return
        f, nm = self._fname()
        if f != rec["func"]:
            return
        il = self.il
        il.reset()
        fin, off = [], 0
        for r in il.read(f):
            if not r["fl"] & 1 or not r["sz"]:
                continue
            seen, rg = set(), []
            for o in r["src"] + r["dst"]:
                for q in ([o] if o["k"] == 1 else
                          [il.leaf(x) for x in (o.get("base"), o.get("index")) if x] if o["k"] in (5, 6) else []):
                    if q["k"] == 1 and q["p"] not in seen:
                        seen.add(q["p"])
                        sy = il.sym(q["sym"])
                        rid = sy["id"] if sy["phys"] else q.get("phys", 0)
                        rg.append((q["sym"], rid, sy["phys"]))
            fin.append({"p": r["p"], "off": off, "sz": r["sz"], "op": r["op"], "regs": rg, "mem": self._mem(r)})
            off += r["sz"]
        rec["fin"] = fin


def pick_target(funcs, G, va):
    """decorated name of the draft's function for the game's instruction list G"""
    nm = rccl.pick(funcs, "FUN_%x" % va)
    if nm:
        return nm
    gm = [g.mn for g in G]
    best = (0, None)
    for k, f in funcs.items():
        om = [(x.text or "").split()[0] if (x.text or "").split() else "" for x in f["ins"]]
        if abs(len(om) - len(gm)) > max(8, len(gm) // 3):
            continue
        q = difflib.SequenceMatcher(None, gm, om, autojunk=False).ratio()
        if q > best[0]:
            best = (q, k)
    return best[1]


def segments(I):
    """straight-line runs of an instruction list -> [(a, b)]: a new run starts at every branch target and after
    every jump or return (the scheduler never moves an instruction out of such a run)"""
    idx = {x.addr: k for k, x in enumerate(I)}
    lead = {0}
    for k, x in enumerate(I):
        if x.mn.startswith("j") or x.mn in ("ret", "int3"):
            lead.add(k + 1)
            if x.kind == "jin" and x.target in idx:
                lead.add(idx[x.target])
    ls = sorted(l for l in lead if l < len(I))
    return [(a, (ls[n + 1] if n + 1 < len(ls) else len(I))) for n, a in enumerate(ls)]


def sched_diff(G, O, rec, p2j):
    """runs whose instructions are the game's in another order -> [{"ja","jb","ia","want","group","first"}]
    want = our instruction indices in the game's order; group = the same as pre-schedule tuple indices (the order
    to inject at Schedule entry); first = the first position where the orders part, with both nodes' priority,
    pre-schedule position and source line."""
    pre = rec.get("pre")
    if not pre:
        return None
    j2e = {}
    for e, pr in enumerate(pre):
        j = p2j.get(pr["p"])
        if j is not None:
            j2e[j] = e
    sm = difflib.SequenceMatcher(None, [g.key for g in G], [o.key for o in O], autojunk=False)
    o2g = {}
    for tag, i1, i2, j1, j2 in sm.get_opcodes():
        if tag == "equal":
            for k in range(i2 - i1):
                o2g[j1 + k] = i1 + k
    gseg = segments(G)
    gs_of = {}
    for n, (a, b) in enumerate(gseg):
        for i in range(a, b):
            gs_of[i] = n
    out, sch = [], rec.get("sch") or {}
    stat = {"runs": 0, "same": 0, "order": 0, "other": 0, "order_rows": 0, "shape_order": 0}
    for ja, jb in segments(O):
        stat["runs"] += 1
        cnt = {}
        for j in range(ja, jb):
            if j in o2g:
                cnt[gs_of[o2g[j]]] = cnt.get(gs_of[o2g[j]], 0) + 1
        if not cnt:
            stat["other"] += 1
            continue
        ia, ib = gseg[max(cnt, key=cnt.get)]
        ok, gk = [O[j].key for j in range(ja, jb)], [G[i].key for i in range(ia, ib)]
        if ok == gk:
            stat["same"] += 1
            continue
        if sorted(ok) != sorted(gk):
            stat["other"] += 1
            if sorted(shape(O[j]) for j in range(ja, jb)) == sorted(shape(G[i]) for i in range(ia, ib)):
                stat["shape_order"] += 1
            continue
        byk = {}
        for j in range(ja, jb):
            byk.setdefault(O[j].key, []).append(j)
        want = [byk[k].pop(0) for k in gk]
        stat["order"] += 1
        stat["order_rows"] += sum(1 for n, j in enumerate(want) if j != ja + n)
        d = {"ja": ja, "jb": jb, "ia": ia, "want": want,
             "group": [j2e[j] for j in want] if all(j in j2e for j in want) else None}
        n = next(n for n, j in enumerate(want) if j != ja + n)
        e2p = {e: pr["p"] for e, pr in enumerate(pre)}
        f = {"k": n, "have": ja + n, "want": want[n]}
        for nm, j in (("have", ja + n), ("want", want[n])):
            e = j2e.get(j)
            pr_, ps_ = sch.get(e2p.get(e), (None, None))
            f[nm + "_pre"], f[nm + "_prio"], f[nm + "_pos"] = e, pr_, ps_
            f[nm + "_line"] = pre[e]["line"] if e is not None else None
            f[nm + "_text"] = "%s %s" % (O[j].mn, O[j].ops)
        d["first"] = f
        out.append(d)
    return {"runs": out, "stat": stat}


def once(src, flags, va, size, target, G, force, order=None, fix=None):
    """one traced compile -> rows vs the game, the decisions, the game's register per decision"""
    w = Why(target, force, order=order, fix=fix)
    r = w.t.run(src, [f for f in flags if f != "/w"] + ["/w"], want_obj=True)
    if r["rc"] or not r.get("obj") or target not in r["funcs"]:
        return {"ok": False, "err": (r.get("out") or "")[-600:]}
    obj = rccoff.Obj(r["obj"])
    O = rccmp.ours(r["funcs"][target], obj, target, va)
    res = rccmp.compare(G, O, obj)
    rec = w.rec
    out = {"ok": True, "rows": res["rows"], "ng": len(G), "no": len(O), "res": res, "rec": rec, "O": O}
    if rec is None or not rec.get("fin"):
        out["note"] = "no allocator record for the target"
        return out
    # final tuple -> our instruction (by offset), our instruction -> game instruction (by shape)
    by_off = {o.addr - va: j for j, o in enumerate(O)}
    sm = difflib.SequenceMatcher(None, [shape(g) for g in G], [shape(o) for o in O], autojunk=False)
    o2g = {}
    for tag, i1, i2, j1, j2 in sm.get_opcodes():
        if tag == "equal":
            for k in range(i2 - i1):
                o2g[j1 + k] = i1 + k
    out["aligned"] = len(o2g)
    tnum = {r_["p"]: r_["i"] for r_ in (rec["tuples"] or [])}           # tuple pointer -> allocator tuple number
    votes = {}                                                           # symbol pointer -> [(n, ours, game)]
    miss = 0
    for ft in rec["fin"]:
        j = by_off.get(ft["off"])
        if j is None or len(O[j].raw) != ft["sz"]:
            miss += 1
            continue
        i = o2g.get(j)
        if i is None:
            continue
        ro, rg = regs(O[j].ops), regs(G[i].ops)
        if len(ro) != len(rg):
            continue
        for symp, rid, isphys in ft["regs"]:
            b = base_of(rid) if rid else None
            if isphys or b is None or b == 5:
                continue
            got = {rg[k][0] for k in range(len(ro)) if ro[k][0] == b}
            if len(got) == 1:
                votes.setdefault(symp, []).append((tnum.get(ft["p"]), b, got.pop()))
    out["unmapped"] = miss
    out["applied"] = w.applied
    p2j = {ft["p"]: by_off[ft["off"]] for ft in rec["fin"] if ft["off"] in by_off}
    out["p2j"] = p2j
    out["sched"] = sched_diff(G, O, rec, p2j)
    dec = []
    for n, d in enumerate(rec["order"]):
        for s in d["tries"]:
            nat = s.get("forced") or s["reg"]
            v = [x for x in votes.get(d["sym"]["p"], []) if x[0] is None or s["start"] <= x[0] <= s["end"]]
            cnt = {}
            for _n, _b, gme in v:
                cnt[gme] = cnt.get(gme, 0) + 1
            want = max(cnt, key=cnt.get) if cnt else None
            dec.append({"n": n, "key": s["key"], "name": rcncol.symname(d["sym"]["id"], False, d["sym"]["name"]),
                        "start": s["start"], "end": s["end"], "prio": d["prio"], "pref": s["pref"],
                        "took": base_of(nat) if nat else None, "raw": s["reg"], "forced": s.get("forced"),
                        "want": want, "votes": cnt, "partner": d.get("partner"), "ranges": d["ranges"],
                        "full": s.get("full"), "best": d.get("best", 0)})
    out["dec"] = dec
    return out


def first_div(dec, skip):
    for x in dec:
        if x["key"] in skip or x["took"] is None or not isinstance(x["want"], int):
            continue
        if x["took"] != x["want"] and x["votes"].get(x["want"], 0) * 2 > sum(x["votes"].values()):
            return x
    return None


def cause(x, dec):
    """facts about a diverging decision, read from the allocator's own records"""
    w, tk = x["want"], x["took"]
    hold = [y for y in dec if y["n"] < x["n"] and y["took"] == w and
            any(a <= x["end"] and x["start"] <= e for a, e in (y["ranges"] or [(y["start"], y["end"])]))]
    oi = {r: k for k, r in enumerate(ORDER)}
    f = {"lifetime": x["name"], "range": (x["start"], x["end"]), "prio": x["prio"], "order_pos": x["n"],
         "took": rcil.R64[tk - 1], "game": rcil.R64[w - 1],
         "offered_first": [rcil.regname(p) for p in x["pref"]],
         "game_reg_held_by": [(y["name"], y["start"], y["end"], y["n"]) for y in hold],
         "fixed_order": "game's register %s ours" % ("before" if oi.get(w, 99) < oi.get(tk, 99) else "after")}
    return f


def explain(src, flags, va, size, name=None, max_force=12, log=None):
    G = rccmp.game(va, size)
    r0 = rccl.compile_text(src, [f for f in flags if f != "/w"] + ["/w"], want_obj=False)
    if r0["rc"]:
        return {"ok": False, "err": (r0["out"] or "")[-600:]}
    target = name or pick_target(r0["funcs"], G, va)
    if not target:
        return {"ok": False, "err": "target function not found in the listing"}
    force, steps, tried = {}, [], set()
    cur = once(src, flags, va, size, target, G, force)
    if not cur["ok"]:
        return cur
    out = {"ok": True, "target": target, "rows0": cur["rows"], "ng": cur["ng"], "no": cur["no"],
           "aligned": cur.get("aligned"), "unmapped": cur.get("unmapped"), "note": cur.get("note"),
           "ndec": len(cur.get("dec") or []), "steps": steps}
    while cur.get("dec") and cur["rows"] and len(force) < max_force:
        x = first_div(cur["dec"], tried)
        if x is None:
            break
        tried.add(x["key"])
        f2 = dict(force)
        f2[x["key"]] = x["want"]
        nxt = once(src, flags, va, size, target, G, f2)
        st = {"cause": cause(x, cur["dec"]), "rows_before": cur["rows"],
              "rows_after": nxt["rows"] if nxt["ok"] else None}
        steps.append(st)
        if log:
            log(st)
        if nxt["ok"] and nxt["rows"] <= cur["rows"]:
            force, cur = f2, nxt
        # a force that makes it worse is not kept; the next diverging decision is tried on the old state
    out["rows"] = cur["rows"]
    out["forced"] = len(force)
    out["final"] = cur
    return out


def structural(src, flags, va, size, name=None, rounds=3):
    """rows left when every allocator decision with a known game register is forced to it at once (repeated while
    it improves).  -> {"ok", "rows0", "rows", "forced", "voted", "ndec", "final"}: rows0 - rows are register rows
    the allocator alone explains; `rows` are differences of the instruction stream itself or of the schedule."""
    G = rccmp.game(va, size)
    target = name
    if not target:
        r0 = rccl.compile_text(src, [f for f in flags if f != "/w"] + ["/w"])
        if r0["rc"]:
            return {"ok": False, "err": (r0["out"] or "")[-600:]}
        target = pick_target(r0["funcs"], G, va)
        if not target:
            return {"ok": False, "err": "target function not found in the listing"}
    cur = once(src, flags, va, size, target, G, {})
    if not cur["ok"]:
        return cur
    out = {"ok": True, "target": target, "rows0": cur["rows"], "ndec": len(cur.get("dec") or []), "forced": 0,
           "voted": sum(1 for x in cur.get("dec") or [] if isinstance(x["want"], int))}
    force = {}
    for _ in range(rounds):
        f2 = dict(force)
        for x in cur.get("dec") or []:
            if isinstance(x["want"], int) and x["took"] is not None and x["took"] != x["want"] and \
                    x["votes"].get(x["want"], 0) * 2 > sum(x["votes"].values()):
                f2[x["key"]] = x["want"]
        if f2 == force:
            break
        nxt = once(src, flags, va, size, target, G, f2)
        if not nxt["ok"] or nxt["rows"] >= cur["rows"]:
            out["stopped"] = "worse" if nxt["ok"] else "compile failed under forcing"
            break
        force, cur = f2, nxt
    out["rows"], out["forced"], out["final"] = cur["rows"], len(force), cur
    return out


def alloc_requirements(dec):
    """the allocator mismatches of one compile as requirements, roots only.
    A lifetime L that took T where the game has W:
      order      - W was free; in the game T is held over L's range by a lifetime M that our compile processes
                   AFTER L.  The game's allocator met M first: M must be processed before L (class, then priority
                   descending, then first appearance).
      preference - W was free and nothing of the game holds T there: the game's walk skipped T (a preference
                   window, the free-gap rule) or was offered W first (a partner copy).
      overlap    - W is held in our compile by an earlier lifetime the game also has in W (or whose game register
                   is unknown): the two do not overlap in the game, so the lifetimes themselves differ.
    Mismatches that follow from an earlier one (their register was taken by a lifetime that is itself wrong) are
    listed under that root as "follows"."""
    def bad(x):
        return isinstance(x["want"], int) and x["took"] is not None and x["took"] != x["want"] and \
            x["votes"].get(x["want"], 0) * 2 > sum(x["votes"].values())

    def over(x, y):
        return x["start"] <= y["end"] and y["start"] <= x["end"]

    def brief(x):
        return {"name": x["name"], "n": x["n"], "prio": x["prio"], "range": [x["start"], x["end"]],
                "took": rcil.R64[x["took"] - 1] if x["took"] else None,
                "game": rcil.R64[x["want"] - 1] if isinstance(x["want"], int) else None, "key": list(x["key"])}
    roots, by_key = [], {}
    for x in dec:
        if not bad(x):
            continue
        T, W = x["took"], x["want"]
        holders = [y for y in dec if y["n"] < x["n"] and y["took"] == W and over(x, y)]
        up = next((y for y in holders if bad(y) and tuple(y["key"]) in by_key), None)
        if up is not None:
            by_key[tuple(up["key"])]["follows"].append(brief(x))
            by_key[tuple(x["key"])] = by_key[tuple(up["key"])]
            continue
        r = brief(x)
        r["follows"] = []
        if holders:
            r["kind"], r["other"] = "overlap", brief(holders[0])
        else:
            m = [y for y in dec if y is not x and y["want"] == T and over(x, y)]
            later = [y for y in m if y["n"] > x["n"]]
            earlier = [y for y in m if y["n"] < x["n"] and bad(y) and tuple(y["key"]) in by_key]
            if earlier:
                by_key[tuple(earlier[0]["key"])]["follows"].append(brief(x))
                by_key[tuple(x["key"])] = by_key[tuple(earlier[0]["key"])]
                continue
            if later:
                y = later[0]
                r["kind"], r["other"] = "order", brief(y)
                r["why"] = ("equal priority %d: first appearance decides" % x["prio"]) if y["prio"] == x["prio"] \
                    else "priority %d against %d" % (y["prio"], x["prio"])
            else:
                r["kind"] = "preference"
                r["offered"] = [rcil.regname(q) for q in x["pref"]]
        roots.append(r)
        by_key[tuple(x["key"])] = r
    return roots


def layers(src, flags, va, size, name=None, rounds=3):
    """rows left when the compiler is made to take the game's decisions, pass by pass:
    natural -> every allocator decision with a known game register forced -> every straight-line run that holds the
    game's instructions in another order given to the scheduler in the game's order.
    -> {"ok", "rows0", "rows_alloc", "rows_sched", "forced", "runs", "hist", "final"}"""
    G = rccmp.game(va, size)
    target = name
    if not target:
        r0 = rccl.compile_text(src, [f for f in flags if f != "/w"] + ["/w"])
        if r0["rc"]:
            return {"ok": False, "err": (r0["out"] or "")[-600:]}
        target = pick_target(r0["funcs"], G, va)
        if not target:
            return {"ok": False, "err": "target function not found in the listing"}
    cur = once(src, flags, va, size, target, G, {})
    if not cur["ok"]:
        return cur
    out = {"ok": True, "target": target, "rows0": cur["rows"], "ng": cur["ng"], "no": cur["no"],
           "ndec": len(cur.get("dec") or []), "hist": [("natural", cur["rows"])],
           "req": alloc_requirements(cur.get("dec") or []),
           "voted": sum(1 for x in cur.get("dec") or [] if isinstance(x["want"], int))}

    def alloc(cur, force, order):
        for _ in range(rounds):
            f2 = dict(force)
            for x in cur.get("dec") or []:
                if isinstance(x["want"], int) and x["took"] is not None and x["took"] != x["want"] and \
                        x["votes"].get(x["want"], 0) * 2 > sum(x["votes"].values()):
                    f2[x["key"]] = x["want"]
            if f2 == force:
                break
            nxt = once(src, flags, va, size, target, G, f2, order=order)
            if not nxt["ok"] or nxt["rows"] >= cur["rows"]:
                break
            force, cur = f2, nxt
        return cur, force

    cur, force = alloc(cur, {}, None)
    out["rows_alloc"], out["forced"] = cur["rows"], len(force)
    out["hist"].append(("allocator", cur["rows"]))
    out["sched0"] = (cur.get("sched") or {}).get("stat")
    out["first"] = [d["first"] for d in (cur.get("sched") or {}).get("runs", [])]
    order, npre = [], len((cur.get("rec") or {}).get("pre") or [])
    for _ in range(rounds):
        sd = cur.get("sched")
        new = [d["group"] for d in (sd or {}).get("runs", []) if d.get("group")]
        if not new:
            break
        used = set(e for g in new for e in g)
        o2 = [g for g in order if not used & set(g)] + new
        nxt = once(src, flags, va, size, target, G, force, order=o2)
        if not nxt["ok"] or nxt["rows"] >= cur["rows"]:
            break
        order, cur = o2, nxt
    out["rows_sched"], out["runs"] = cur["rows"], len(order)
    out["hist"].append(("scheduler", cur["rows"]))
    if order and len((cur.get("rec") or {}).get("pre") or []) == npre:
        c2, f2 = alloc(cur, force, order)
        if c2["rows"] < cur["rows"] and len((c2.get("rec") or {}).get("pre") or []) == npre:
            cur, force = c2, f2
            out["hist"].append(("allocator 2", cur["rows"]))
    out["rows"], out["forced"], out["final"], out["force"], out["order"] = cur["rows"], len(force), cur, force, order
    out["sched"] = (cur.get("sched") or {}).get("stat")
    out["breaks"] = len((cur.get("rec") or {}).get("breaks") or [])
    return out


_FLAGS = {}


def draft_of(addr):
    """(source, flags) of the known source of a function (rctruth)"""
    import rcprint
    d = rcprint.truth_cap(addr)
    if not d or not d.get("text"):
        raise SystemExit("no known source for %s: name a source file" % addr)
    return d["text"], list(d["flags"])


def batch(argv):
    """rcwhy.py batch [--procs N] [--cap SECONDS] [--out FILE] [ADDR ...]: layers() for every open function with a
    pool draft (or the given ones), one JSON line each, appended to runs/why_layers.jsonl"""
    import json
    import subprocess
    import time
    from concurrent.futures import ThreadPoolExecutor
    from rcpath import ROOT as root
    procs, cap, out, addrs = 2, 600, root / "runs" / "why_layers.jsonl", []
    i = 0
    while i < len(argv):
        if argv[i] == "--procs":
            procs = int(argv[i + 1]); i += 1
        elif argv[i] == "--cap":
            cap = int(argv[i + 1]); i += 1
        elif argv[i] == "--out":
            out = Path(argv[i + 1]); i += 1
        else:
            addrs.append("0x%x" % int(argv[i], 16))
        i += 1
    if not addrs:
        raise SystemExit("name the functions: the pool of drafts belonged to the older pipeline")
    out.parent.mkdir(parents=True, exist_ok=True)

    def one(a):
        t0 = time.time()
        try:
            q = subprocess.run([sys.executable, str(Path(__file__).resolve()), a, "--layers", "--json"],
                               capture_output=True, text=True, timeout=cap)
            ln = [x for x in q.stdout.split("\n") if x.startswith("{")]
            d = json.loads(ln[-1]) if ln else {"addr": a, "ok": False, "err": (q.stderr or q.stdout)[-300:]}
        except subprocess.TimeoutExpired:
            d = {"addr": a, "ok": False, "err": "timeout %d s" % cap}
        except Exception as e:                                  # noqa: BLE001
            d = {"addr": a, "ok": False, "err": repr(e)[:200]}
        d.setdefault("secs", round(time.time() - t0, 1))
        with open(out, "a", encoding="utf-8") as f:
            f.write(json.dumps(d) + "\n")
        print("%s %s" % (a, ("rows %s" % " -> ".join("%s %d" % tuple(h) for h in d["hist"])) if d.get("ok")
                         else "FAILED " + str(d.get("err"))[-120:].replace("\n", " ")), flush=True)
        return d
    with ThreadPoolExecutor(procs) as ex:
        res = list(ex.map(one, addrs))
    ok = [d for d in res if d.get("ok")]
    print("done: %d functions, %d ok; rows natural %d, after allocator %d, after scheduler %d, end %d" % (
        len(res), len(ok), sum(d["rows0"] for d in ok), sum(d["rows_alloc"] for d in ok),
        sum(d["rows_sched"] for d in ok), sum(d["rows"] for d in ok)))
    return 0


def main(argv):
    if not argv:
        print(__doc__)
        return 2
    if argv[0] == "batch":
        return batch(argv[1:])
    addr = "0x%x" % int(argv[0], 16)
    src, mx, show = None, 12, False
    i = 1
    while i < len(argv):
        if argv[i] == "--src":
            src = Path(argv[i + 1]).read_text(encoding="utf-8")
            i += 1
        elif argv[i] == "--max":
            mx = int(argv[i + 1])
            i += 1
        elif argv[i] == "--show":
            show = True
        i += 1
    import rcbase
    import pdbfull
    import rctruth
    size = rctruth.size_of(addr)
    fl = None
    if not src:
        src, fl = draft_of(addr)
    else:
        # a source file is nearly always an edit of the pool draft: compile it with the draft's own flag set,
        # not the default one (0x14166f750: default flags gave 3,237 rows where the draft's give 55)
        if "--flags" in argv:
            fl = argv[argv.index("--flags") + 1].split()
        else:
            try:
                fl = draft_of(addr)[1]
            except Exception:
                fl = None
    if not src or not size:
        print("no source or size for", addr)
        return 1
    fl = fl or rcbase.flags_for(addr)

    def log(st):
        c = st["cause"]
        print("  force %-14s %s -> %s  rows %s -> %s | range %s prio %s pos %s offered %s held by %s (%s)" % (
            c["lifetime"], c["took"], c["game"], st["rows_before"], st["rows_after"], c["range"], c["prio"],
            c["order_pos"], ",".join(c["offered_first"]) or "-", c["game_reg_held_by"] or "-", c["fixed_order"]))
    if "--layers" in argv:
        import json
        import time
        t0 = time.time()
        r = layers(src, fl, int(addr, 16), size)
        if "--json" in argv:
            if not r["ok"]:
                print(json.dumps({"addr": addr, "ok": False, "err": (r.get("err") or "")[-300:]}))
                return 1
            fd = [{"name": x["name"], "took": x["raw"], "to": x["forced"], "prio": x["prio"], "start": x["start"],
                   "end": x["end"], "pref": x["pref"], "votes": x["votes"]}
                  for x in r["final"].get("dec") or [] if x.get("forced")]
            print(json.dumps({"addr": addr, "ok": True, "size": size, "t": int(t0), "secs": round(time.time() - t0, 1),
                              "flags": fl, "ng": r["ng"], "no": r["no"], "hist": r["hist"], "rows0": r["rows0"],
                              "rows_alloc": r["rows_alloc"], "rows_sched": r["rows_sched"], "rows": r["rows"],
                              "forced": r["forced"], "runs": r["runs"], "ndec": r["ndec"], "voted": r["voted"],
                              "sched0": r["sched0"], "sched": r["sched"], "breaks": r["breaks"],
                              "first": r["first"], "decisions": fd, "req": r["req"],
                              "scheduled": bool((r["final"].get("rec") or {}).get("pre"))}))
            return 0
        if not r["ok"]:
            print("failed:", r["err"])
            return 1
        print("%s: %d game instructions; rows %s; %d allocator decisions forced, %d runs reordered; runs %s" % (
            addr, r["ng"], " -> ".join("%s %d" % h for h in r["hist"]), r["forced"], r["runs"], r["sched"]))
        for q in r["req"]:
            o = q.get("other")
            print("  alloc %-10s %-16s took %s, game %s (prio %s, turn %s)%s%s; %d more follow" % (
                q["kind"], q["name"][:16], q["took"], q["game"], q["prio"], q["n"],
                ("  vs %s (game %s, prio %s, turn %s)" % (o["name"][:16], o["game"], o["prio"], o["n"])) if o else "",
                ("  " + q["why"]) if q.get("why") else ("  offered " + ",".join(q.get("offered") or []))
                if q["kind"] == "preference" else "", len(q["follows"])))
        for f in r["first"][:12]:
            print("  order: have [%s] (prio %s, pre %s, line %s)  want [%s] (prio %s, pre %s, line %s)" % (
                f["have_text"][:40], f["have_prio"], f["have_pre"], f["have_line"],
                f["want_text"][:40], f["want_prio"], f["want_pre"], f["want_line"]))
        if show:
            print(rccmp.show(r["final"]["res"]))
        return 0
    if "--all" in argv:
        r = structural(src, fl, int(addr, 16), size)
        if not r["ok"]:
            print("failed:", r["err"])
            return 1
        print("%s: rows %d -> %d with %d decisions forced at once (decisions %d, with a game register %d) %s" % (
            addr, r["rows0"], r["rows"], r["forced"], r["ndec"], r["voted"], r.get("stopped") or ""))
        if show:
            print(rccmp.show(r["final"]["res"]))
        return 0
    r = explain(src, fl, int(addr, 16), size, max_force=mx, log=log)
    if not r["ok"]:
        print("failed:", r["err"])
        return 1
    print("%s %s: rows %d -> %d with %d forced decisions (game %d ins, ours %d, aligned %s, decisions %d, "
          "unmapped %s) %s" % (addr, r["target"][:50], r["rows0"], r["rows"], r["forced"], r["ng"], r["no"],
                               r["aligned"], r["ndec"], r["unmapped"], r.get("note") or ""))
    if show:
        print(rccmp.show(r["final"]["res"]))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
