"""goto census by cause (graph based).
python gotocause.py VER OUT.jsonl [samples...]
For every function of the samples, two readings: the canonical one and the stored best one (best_opts of
runs/rcbench_<s>_<VER>.jsonl). Every goto the reader prints is recorded as the edge (block b -> block t) that
Flow.jump turned into `goto` and classified by the block graph:
  2 thread   the jump (or the single-predecessor path to it) already decides a later test J whose same outcome
             leads to t (same tested quantity: same value, or a load of a location the value was stored to)
  6 switch   jump table, its bound check, a case run, or a jump between / out of the cases of a switch
  4 loop     back edge printed as goto; leaving a loop (break / return); entering a loop not at its head
  3 shortc   one of two adjacent condition blocks sharing a target (a && b, a || b)
  1 exit     to the synthetic exit (returns=merged) or to a branch-free tail that ends in return
  5 shared   to a join block (two or more predecessors) that is not the structured follow
  7 other
  8 gotoread the reading is flow=goto (every jump is a goto by choice)
"""
from rcpath import in_project  # noqa: E402
import sys, json, re, collections
import rcdec, rcflow

R = in_project("runs/")
_orig_jump = rcflow.Flow.jump
_orig_text = rcflow.Flow.text


def _jump(self, b, t, ctx):
    s = _orig_jump(self, b, t, ctx)
    if s.startswith("goto"):
        tt = self._thru(t)
        self._gotos.setdefault((b.idx, tt.idx), ctx.get("loop"))
        self.__dict__.setdefault("_gfol", {})[(b.idx, tt.idx)] = self.pos.get(tt.idx) == ctx.get("follow")
    return s


def _text(self):
    self._gotos = {}
    return _orig_text(self)


rcflow.Flow.jump = _jump
rcflow.Flow.text = _text

CCSET = {"e": {"eq"}, "z": {"eq"}, "ne": {"lt", "gt"}, "nz": {"lt", "gt"},
         "l": {"lt"}, "b": {"lt"}, "c": {"lt"}, "nae": {"lt"}, "nge": {"lt"},
         "le": {"lt", "eq"}, "be": {"lt", "eq"}, "na": {"lt", "eq"}, "ng": {"lt", "eq"},
         "g": {"gt"}, "a": {"gt"}, "nbe": {"gt"}, "nle": {"gt"},
         "ge": {"eq", "gt"}, "ae": {"eq", "gt"}, "nb": {"eq", "gt"}, "nc": {"eq", "gt"}, "nl": {"eq", "gt"}}
SIGNED = {"l", "le", "g", "ge", "nge", "ng", "nle", "nl"}
UNSIGNED = {"b", "be", "a", "ae", "c", "nae", "na", "nbe", "nb", "nc"}


def vkey(d, v, depth=0):
    v = d.strip(v)
    while v.op in ("zext", "sext", "trunc") and v.a:
        v = d.strip(v.a[0])
    if depth > 6:
        return ("deep", v.id)
    if v.op == "const":
        return ("k", v.x)
    if v.op in ("stk", "ga", "init"):
        return (v.op, str(v.x))
    if v.op == "load":
        return ("ld", vkey(d, v.a[0], depth + 1))
    if v.op in ("call", "ret", "phi", "ent", "undef", "rd", "rdx"):
        return (v.op, v.id)
    try:
        hash(v.x)
        x = v.x
    except TypeError:
        x = str(v.x)
    return (v.op, x, tuple(vkey(d, a, depth + 1) for a in v.a))


def test_of(d, bidx, stored):
    """(names of the tested quantity, key of the other operand, kind, cc) of the jcc of block bidx, or None"""
    for e in d.sem.eff[bidx]:
        if e.op != "jcc":
            continue
        c = e.a[0]
        if c.op != "cond" or not c.a:
            return None
        f = c.a[0]
        if f.op != "flags" or len(f.a) < 2 or f.x not in ("cmp", "test"):
            return None
        a0, a1 = f.a[0], f.a[1]
        kind = f.x
        if kind == "test" and d.strip(a0) is d.strip(a1):
            kind, k1 = "cmp", ("k", 0)
        else:
            k1 = vkey(d, a1)
        k0 = vkey(d, a0)
        names = {k0}
        if k0[0] == "ld":
            names.add(("mem", k0[1]))
        for ak in stored.get(k0, ()):
            names.add(("mem", ak))
        return (names, k1, kind, c.x)
    return None


def decides(fact, jt, want):
    (names, k1, kind, cc), o = fact
    jn, jk1, jkind, jcc = jt
    if not (names & jn) or k1 != jk1 or kind != jkind:
        return False
    if kind == "test":
        if cc not in ("e", "ne", "z", "nz") or jcc not in ("e", "ne", "z", "nz"):
            return False
    if cc not in CCSET or jcc not in CCSET:
        return False
    if (cc in SIGNED and jcc in UNSIGNED) or (cc in UNSIGNED and jcc in SIGNED):
        if not ({cc, jcc} <= {"e", "ne", "z", "nz"}):
            return False
    S = CCSET[cc] if o else ({"lt", "eq", "gt"} - CCSET[cc])
    SJ = CCSET[jcc]
    if want:
        return S <= SJ
    return not (S & SJ)


def classify(d, gotos):
    B = d.B
    blocks = [b for b in d.fn.blocks]
    X = getattr(d, "xret", None)
    idom = d._idoms()

    def dom(a, b):           # a dominates b
        while True:
            if a == b:
                return True
            p = idom.get(b)
            if p is None or p == b:
                return False
            b = p
    # stores: value key -> address keys
    tests = {}
    for b in blocks:
        if b.term == "jcc":
            stored = collections.defaultdict(set)      # stores of the test's own block: the value is that location
            for e in d.sem.eff[b.idx]:
                if e.op == "store" and len(e.a) == 2:
                    try:
                        stored[vkey(d, e.a[1])].add(vkey(d, e.a[0]))
                    except Exception:
                        pass
            try:
                tests[b.idx] = test_of(d, b.idx, stored)
            except Exception:
                tests[b.idx] = None
    # natural loops
    loops = []
    for b in blocks:
        for s in b.succ:
            if s in B and dom(s, b.idx):
                body = {s, b.idx}
                st = [b.idx]
                while st:
                    q = st.pop()
                    if q == s:
                        continue
                    for p in B[q].pred:
                        if p not in body:
                            body.add(p)
                            st.append(p)
                loops.append((s, b.idx, body))
    switches = [b for b in blocks if b.term == "switch"]

    def ret_tail(t):
        seen = set()
        while t is not None and t not in seen:
            seen.add(t)
            bb = B[t]
            if bb.term in ("ret", "tail"):
                return True
            if bb.term in ("jmp", "fall") and len(bb.succ) == 1:
                t = bb.succ[0]
                continue
            return False
        return False

    def condonly(q):
        return B[q].term == "jcc" and not d.items.get(q)

    out = []
    for (bi, ti), lp in gotos.items():
        b = B[bi]
        fl = []
        # 2 threaded test
        facts = []
        if b.term == "jcc" and tests.get(bi) and b.succ and d._thru(B[b.succ[0]]).idx == ti:
            facts.append((tests[bi], True))
        cur, walked = bi, {bi}
        for _ in range(10):
            pr = B[cur].pred
            if len(pr) != 1:
                break
            p = pr[0]
            if p in walked:
                break
            walked.add(p)
            if B[p].term == "jcc" and tests.get(p) and B[p].succ[0] != B[p].succ[-1]:
                facts.append((tests[p], B[p].succ[0] == cur))
            cur = p
        thr = None
        for J, jt in tests.items():
            js = [d._thru(B[q]).idx for q in B[J].succ]
            if jt is None or J in walked or ti not in js or js[0] == js[-1]:
                continue
            want = js[0] == ti
            for f in facts:
                if decides(f, jt, want):
                    thr = J
                    break
            if thr is not None:
                break
        if thr is not None:
            fl.append("thread")
        # 6 switch
        sw = False
        if b.term == "switch" or bi in getattr(d, "sw_guard", ()):
            sw = True
        else:
            try:
                if b.term == "jcc" and d._case_range(b) is not None:
                    sw = True
            except Exception:
                pass
        if not sw:
            for S in switches:
                if S.idx != bi and dom(S.idx, bi) and (ti in S.succ or (dom(S.idx, ti) and len(B[ti].pred) >= 2)):
                    sw = True
                    break
        if sw:
            fl.append("switch")
        # 4 loops
        lk = None
        for (h, u, body) in loops:
            if ti == h and bi in body:
                lk = "backedge/continue" if bi != u else "backedge"
                break
            if bi in body and ti not in body:
                lk = "exit-ret" if (ti == X or ret_tail(ti)) else "exit"
            if ti in body and bi not in body and ti != h:
                lk = "enter-middle"
        if lk:
            fl.append("loop:" + lk)
        # 3 short-circuit
        sc = False
        if b.term == "jcc":
            for c in set(b.pred) | set(b.succ):
                if c == bi or c not in B or B[c].term != "jcc":
                    continue
                first, second = (c, bi) if bi in B[c].succ else (bi, c)
                # the second test is evaluated only after the first (its statements, calls included, belong to
                # the condition or are scheduled into it)
                if second not in B[first].succ or B[second].pred != [first]:
                    continue
                if set(B[c].succ) & set(b.succ):
                    sc = True
                    break
        if sc:
            fl.append("shortc")
        # 1 exit / return tail
        if ti == X:
            fl.append("exit:X")
        elif ret_tail(ti):
            fl.append("exit:tail")
        # 5 shared
        if len(B[ti].pred) >= 2:
            fl.append("shared")
        if d.opt.get("flow") == "goto":
            cls = "8gotoread"
        elif "thread" in fl:
            cls = "2thread"
        elif "switch" in fl:
            cls = "6switch"
        elif any(f.startswith("loop:") for f in fl):
            cls = "4loop"
        elif "shortc" in fl:
            cls = "3shortc"
        elif any(f.startswith("exit") for f in fl):
            cls = "1exit"
        elif "shared" in fl:
            cls = "5shared"
        else:
            cls = "7other"
        out.append({"b": bi, "t": ti, "baddr": "0x%x" % b.addr, "taddr": "0x%x" % B[ti].addr, "term": b.term,
                    "cls": cls, "flags": fl, "J": thr, "inloop": lp is not None,
                    "tofollow": bool(getattr(d, "_gfol", {}).get((bi, ti)))})
    # the bypassed test's own jump: once the threaded edge goes back into it, it is the structured re-test
    Js = {g["J"] for g in out if g["J"] is not None}
    for g in out:
        if g["b"] in Js and g["cls"] not in ("2thread", "8gotoread"):
            g["flags"].append("thread-partner")
            g["cls"] = "2thread"
    return out


def main():
    ver, outp = sys.argv[1], sys.argv[2]
    samples = sys.argv[3:] or ["g41a", "g41b", "g41c", "g41d", "g41e", "11", "23"]
    fo = open(outp, "w", encoding="utf-8")
    for s in samples:
        for l in open(R + "rcbench_%s_%s.jsonl" % (s, ver), encoding="utf-8"):
            r = json.loads(l)
            if r.get("best_rows") is None:
                continue
            bo = dict(r.get("best_opts") or {})
            if "flip" in bo:
                bo["flip"] = [tuple(x) if isinstance(x, list) else x for x in bo["flip"]]
            for rd, o, rows in (("canon", {}, r.get("first_rows")), ("best", bo, r.get("best_rows"))):
                rec = {"s": s, "addr": r["addr"], "size": r["size"], "rd": rd, "rows": rows,
                       "opts": {k: v for k, v in o.items() if k != "flip"}}
                try:
                    t, d = rcdec.decompile(r["addr"], dict(o))
                    body = t[t.rindex("FUN_" + r["addr"][2:]):]
                    rec["ntext"] = len(re.findall(r"\bgoto\b", body))
                    rec["gotos"] = classify(d, d._gotos)
                except Exception as e:
                    rec["err"] = "%s: %s" % (type(e).__name__, str(e)[:80])
                fo.write(json.dumps(rec) + "\n")
                fo.flush()
    fo.close()


if __name__ == "__main__":
    main()
