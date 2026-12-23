"""fresh.py LIST.json OUT: first text of the reader as it was copied (flt/base) against the reader as it is (flt/rc), each with its own flags; takes the lock, two processes.
fresh.py side DIR LIST.json OUT.json: one side.   fresh.py show OUT [SEEN.json ..]: the table, split by families (same mnemonics) that the SEEN lists hold"""
import os as _o, sys as _s; _s.path.insert(0, _o.path.join(_o.path.dirname(_o.path.dirname(_o.path.abspath(__file__))), _o.environ.get("RC_CODE", "rc"))); from rcpath import in_project; _here = _o.path.dirname(_o.path.abspath(__file__))  # noqa: E401,E402,E702
import sys, json, time, subprocess, collections
from pathlib import Path
LOW = in_project("runs/low/"); FLT = Path(in_project("agents/flt"))
OLD = FLT / "base"


def side(d, lst, out):
    sys.path.insert(0, d)
    import rclow, rcread, rcbatch, rctruth
    assert Path(rclow.__file__).resolve().parent == Path(d).resolve() == Path(rcread.__file__).resolve().parent, rclow.__file__
    J = collections.defaultdict(list); R = {}
    for a in json.load(open(lst)):
        try:
            t = rcread.start(a); t = t[0] if isinstance(t, tuple) else t
            for f in rcread.L0_flags(a): J[tuple(f)].append((a, t, int(a, 16), rctruth.size_of(a)))
            R[a] = None
        except Exception as e:
            R[a] = "!" + type(e).__name__
    for f, L in J.items():
        for i in range(0, len(L), 300):
            for a, r in rcbatch.run(L[i:i + 300], list(f)).items():
                v = rcread.dist(r)
                if R[a] is None or v < R[a]: R[a] = v
    json.dump(R, open(out, "w"))


if sys.argv[1] == "side":
    side(*sys.argv[2:5])
elif sys.argv[1] == "show":
    sys.path.insert(0, str(FLT / "rc"))
    import rcpe, rctruth
    from capstone import Cs, CS_ARCH_X86, CS_MODE_64
    md = Cs(CS_ARCH_X86, CS_MODE_64); im = rcpe.image()
    key = lambda a: tuple(x[2] for x in md.disasm_lite(im.read(int(a, 16), rctruth.size_of(a)), int(a, 16)))
    A, B = (json.load(open(LOW + sys.argv[2] + "_%s.json" % s)) for s in ("old", "new"))
    seen = {key(a) for f in sys.argv[3:] for a in json.load(open(f))}
    K = {a: key(a) for a in A}; bad = lambda v: v is None or isinstance(v, str) or v >= 1 << 19
    def rep(n, L):
        P = [(a, A[a], B[a]) for a in L if not bad(A[a]) and not bad(B[a])]
        f = lambda S: "%d (%d fam.)" % (len(S), len({K[a] for a, *_ in S}))
        print("%-34s %d: exact %d -> %d | newly exact %s, lost %s | fewer rows %s, more %s | sum of rows %d -> %d" % (n, len(P), sum(x == 0 for _a, x, _y in P), sum(y == 0 for _a, _x, y in P),
              f([p for p in P if p[2] == 0 < p[1]]), f([p for p in P if p[1] == 0 < p[2]]), f([p for p in P if p[2] < p[1]]), f([p for p in P if p[2] > p[1]]), sum(p[1] for p in P), sum(p[2] for p in P)))
        return P
    P = rep("all", list(A)); rep("families not in the lists seen", [a for a in A if K[a] not in seen])
    for lo, hi in ((24, 60), (61, 120), (121, 300), (301, 900)): rep("  %d-%d bytes" % (lo, hi), [a for a in A if lo <= rctruth.size_of(a) <= hi])
    print("no text: old", sum(bad(v) for v in A.values()), "new", sum(bad(v) for v in B.values()), "| no text only now", [(a, B[a]) for a in A if bad(B[a]) and not bad(A[a])])
    print("lost", [p for p in P if p[1] == 0 < p[2]]); print("more", sorted((p for p in P if p[2] > p[1]), key=lambda p: p[1] - p[2])[:15]); print("new", [(p[0], p[1], rctruth.size_of(p[0])) for p in P if p[2] == 0 < p[1]])
else:
    sys.path.insert(0, str(FLT / "run")); import heavy
    lst, out = sys.argv[1:3]
    heavy.turn(); t0 = time.time()
    Q = [subprocess.Popen([sys.executable, __file__, "side", str(d), lst, LOW + out + "_%s.json" % s]) for s, d in (("old", OLD), ("new", FLT / "rc"))]
    print("exit", [q.wait() for q in Q], "%.0f s" % (time.time() - t0))
