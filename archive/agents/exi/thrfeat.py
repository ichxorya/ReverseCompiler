"""thrfeat.py: features of the first known way (unthread) against which start of axis thr is right (startax.json)"""
import sys as _s, pathlib as _p; _R = _p.Path(__file__).resolve().parents[3]; _s.path[:0] = [str(_R / "rc"), str(_R / "scripts")]; from rcpath import in_project; _here = str(_R / "scripts")  # noqa: E401,E402,E702
import sys, json, collections
import rclow
from concurrent.futures import ProcessPoolExecutor
def feat(L):
    H = {}
    T0 = rclow.Lift.truth
    def truth(self, p, t, e, pred):
        r = T0(self, p, t, e, pred)
        H["last"] = (p, t, e, pred)
        if r is not None: H.setdefault("known", []).append((p, t, e, r, dict(pred)))
        return r
    rclow.Lift.truth = truth
    U0 = rclow.Lift.unthread
    def un(self, do, mark=False):
        H.clear()
        n = U0(self, False)
        if n:
            p, t, e, pred = H["last"]
            q = [i for i in self.order if self.B[i].S and self.B[i].S[-1].kind == "br" and self.B[i].S[-1].e is e][0]
            P, Q = self.B[p], self.B[q]
            s = P.S[-1] if P.S else None
            own = s is not None and s.kind == "br"
            f = {}
            f["pkind"] = "samecmp" if own and s.e.op == "cmp" and repr(s.e.a) == repr(e.a) else "br" if own else "def" if s is not None and s.kind == "def" and s.e.op == "c" else "other" if s is not None else "empty"
            f["op"] = self.REL[e.x] if hasattr(self, "REL") else ""
            f["c"] = e.a[1].op
            f["qlen"] = min(len(Q.S), 3)
            f["qpred"] = min(len(pred[q]), 3)
            f["p>q"] = p in pred[q]
            f["ret"] = len(self.B[t].S) > 0 and self.B[t].S[-1].kind == "ret"
            f["tkind"] = "jump" if Q.S[-1].x == t else "next"
            f["pnear"] = P.next == t
            f["back"] = self.order.index(p) > self.order.index(q)
            f["par"] = "-"
            if own and s.e.op == "cmp" and repr(s.e.a) == repr(e.a) and P.next is not None:
                o = P.next if s.x == t else s.x
                F = set(self.REL[s.e.x]); F = F if o == s.x else set("<=>") - F
                W = set(self.REL[e.x])
                succ = {i: self.goes(i) for i in self.order}
                fw, td = set(), [o]
                while td:
                    i = td.pop()
                    if i in fw or i == p: continue
                    fw.add(i)
                    if i != q: td += succ[i]
                bw, td = set(), [q]
                while td:
                    i = td.pop()
                    if i in bw or i == p: continue
                    bw.add(i); td += pred.get(i, ())
                V = {n.x for a in e.a for n in a.walk() if n.op == "r"}
                D = any(z.kind == "def" and z.d in V for i in (fw & bw) for z in self.B[i].S)
                mem = any(n.op == "m" for a in e.a for n in a.walk())
                f["par"] = ("implied" if F <= W or not F & W else "open") + (" set" if D else "") + (" mem" if mem else "") + (" dom" if q in fw and not (bw - fw) else "")
            H["f"] = f
        return U0(self, do, mark)
    rclow.Lift.unthread = un
    try: rclow.Lift(L, {"thr": "0"})
    finally: rclow.Lift.truth, rclow.Lift.unthread = T0, U0
    return H.get("f")
def one(r):
    try: f = feat(r[0])
    except Exception as x: return r, repr(x)[:80]
    return r, f
if __name__ == "__main__":
    D = [r for r in json.load(open(in_project("runs/low/startax.json"))) if "thr=1" in r[2] and "" in r[2]]
    D = D[:int(sys.argv[1])] if len(sys.argv) > 1 else D
    with ProcessPoolExecutor(2) as ex: R = list(ex.map(one, D, chunksize=8))
    json.dump(R, open(in_project("runs/low/exi_thr.json"), "w"))
    C = collections.Counter(); X = collections.defaultdict(collections.Counter)
    for (a, n, d), f in R:
        y, x = d[""], d["thr=1"]
        if x is None or y is None: continue
        c = "own<" if x < y else "unthr<" if y < x else "same"
        c0 = c + (" ex" if min(x, y) == 0 and c != "same" else "")
        C[c0] += 1
        if isinstance(f, dict):
            for k, v in f.items(): X[k, str(v)][c0] += 1
        else: X["none", str(f)][c0] += 1
    print(C)
    for k in sorted(X): print(k, dict(X[k]))
