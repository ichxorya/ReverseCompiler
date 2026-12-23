"""fcallrax.py LIST.json ..: where the rule fcall fires: what stands in rax at the exits"""
import os as _o, sys as _s; _s.path.insert(0, _o.path.join(_o.path.dirname(_o.path.dirname(_o.path.abspath(__file__))), _o.environ.get("RC_CODE", "rc"))); from rcpath import in_project; _here = _o.path.dirname(_o.path.abspath(__file__))  # noqa: E401,E402,E702
import sys, json
import rclow, rctruth
old = rclow.Lift.passed_on; H = []
def look(self, R, UND):
    n = old(self, R, UND)
    if n and not H:
        use = {}
        for i in self.order:
            for s in self.B[i].S:
                for x in s.nodes():
                    if x.op == "r":
                        for d in x.d: use.setdefault(d.id, []).append(s.kind)
        L = []
        for s in R:
            e = s.e.a[0]
            L.append(e.op if e.op != "r" else [("UND" if d is UND else "entry %s" % (d.entry,) if d.entry is not None else "none" if d.st is None else "%s used %s" % (d.st.e.op, sorted(set(use.get(d.id, []))))) for d in e.d or ()])
        H.append((n, L))
    return n
rclow.Lift.passed_on = look
A = []
for f in sys.argv[1:]: A += [a if isinstance(a, str) else a[0] for a in json.load(open(f))]
for a in dict.fromkeys(A):
    H.clear(); rclow.Lift.RESULT.clear()
    try: L = rclow.Lift(a, {})
    except Exception: continue
    if H: print(a, rctruth.size_of(a), H[0])
