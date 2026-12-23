"""cntopt.py N SEED [secs=220]: random functions (24..900 B); where one of my defaults did something (counters of the lift, a declaration inside a
block) the first text with the option switched off is made as well: rows with / without.  One reading per function, so more functions fit"""
import sys as _s, pathlib as _p; _R = _p.Path(__file__).resolve().parents[3]; _s.path[:0] = [str(_R / "rc"), str(_R / "scripts")]; from rcpath import in_project; _here = str(_R / "scripts")  # noqa: E401,E402,E702
import sys, json, random, time, re
from concurrent.futures import ProcessPoolExecutor
DECL = re.compile(r"^(?!return\b|goto\b)[A-Za-z_]\w* v\d+(\[\d+\])?;$")
OPTS = ("inner", "vtail", "again")


def f(h):
    import rclow, rcread, rcbatch
    va, size, end = h; a = hex(va)
    if time.time() > end: return None
    seen = []
    old = rclow.Lift.__init__

    def init(self, *p, **k):
        old(self, *p, **k); seen.append((getattr(self, "vtails", 0), getattr(self, "agains", 0)))
    rclow.Lift.__init__ = init
    try:
        x = rcread.start(a)
    except Exception:
        return []
    finally:
        rclow.Lift.__init__ = old
    W = [o for o, on in (("inner", any(DECL.match(y) for y in rcread.Src(x).body)), ("vtail", any(q[0] for q in seen)), ("again", any(q[1] for q in seen))) if on]
    out, T = [], {}
    for o in W:
        try: T[o] = rcread.start(a, {o: "0"})
        except Exception: pass
    T = {o: y for o, y in T.items() if y != x}
    if not T: return []
    J = {x} | set(T.values())
    X = rcbatch.run([(y, y, va, size) for y in J], list(rcread.L0_flags(a)[0]))
    return [(o, a, size, rcread.dist(X[x]), rcread.dist(X[y])) for o, y in T.items()]


if __name__ == "__main__":
    import heavy; O = dict(x.split("=", 1) for x in sys.argv[3:])
    F = json.load(open(in_project("local/f4check/function_index.json")))["functions"]
    F = [(int(q["address"], 16) if isinstance(q["address"], str) else q["address"], q["size"]) for q in F]
    F = [q for q in F if 24 <= q[1] <= 900]; random.Random(int(sys.argv[2])).shuffle(F); F = F[:int(sys.argv[1])]
    heavy.turn(); t0 = time.time(); end = t0 + float(O.get("secs", 220))
    with ProcessPoolExecutor(2) as ex: R = list(ex.map(f, [q + (end,) for q in F], chunksize=20))
    n = sum(q is not None for q in R); R = [r for q in R if q for r in q]
    print("%d of %d functions read, %d s" % (n, len(F), time.time() - t0))
    json.dump(R, open(in_project("runs/low/cal_cntopt.json"), "w"))
    for k in OPTS:
        Q = [r for r in R if r[0] == k]
        print("%-6s changed %d  exact with %d without %d  fewer %d more %d same %d" % (k, len(Q), sum(r[3] == 0 for r in Q), sum(r[4] == 0 for r in Q), sum(r[3] < r[4] for r in Q),
              sum(r[3] > r[4] for r in Q), sum(r[3] == r[4] for r in Q)))
        print("   new ", [r[1:] for r in Q if r[3] == 0 and r[4]][:12]); print("   lost", [r[1:] for r in Q if r[4] == 0 and r[3]][:10]); print("   more", [r[1:] for r in Q if r[3] > r[4]][:12])
