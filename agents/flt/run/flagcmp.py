"""flagcmp.py N SEED [MIN MAX]: the mode of the object file (rcbench.fpmode) against the mode guessed from the instructions, on random functions:
first text compiled under both, for the functions where the first flag set differs"""
import os as _o, sys as _s; _s.path.insert(0, _o.path.join(_o.path.dirname(_o.path.dirname(_o.path.abspath(__file__))), _o.environ.get("RC_CODE", "rc"))); from rcpath import in_project; _here = _o.path.dirname(_o.path.abspath(__file__))  # noqa: E401,E402,E702
import sys, json, random, time, collections
import rcread, rcbatch, rctruth, rclow, rcbench, heavy
if __name__ == "__main__":
    N, seed = int(sys.argv[1]), int(sys.argv[2]); lo, hi = (int(x) for x in (sys.argv[3:5] or (24, 900)))
    F = json.load(open(in_project("local/f4check/function_index.json")))["functions"]
    F = [(int(f["address"], 16) if isinstance(f["address"], str) else f["address"], f["size"]) for f in F]
    F = [f for f in F if lo <= f[1] <= hi]; random.Random(seed).shuffle(F); A = F[:N]
    heavy.turn(); t0 = time.time()
    sv = rcbench.fpmode, rcbench.fpset
    J = collections.defaultdict(list); W = {}; T = {}
    n = 0; back = []
    for va, z in A:
        a = hex(va)
        new = list(rcread.L0_flags(a)[0])
        rcbench.fpmode, rcbench.fpset = (lambda addr: None), (lambda addr, f: f)
        old = list(rcread.L0_flags(a)[0])
        rcbench.fpmode, rcbench.fpset = sv
        if new == old: continue
        n += 1
        try:
            t = rcread.start(a); t = t[0] if isinstance(t, tuple) else t
        except Exception as e:
            continue
        W[a] = (z, "fast" if "/fp:fast" in new else "precise"); T[a] = t
        J[tuple(new)].append(((a, 1), t, va, z)); J[tuple(old)].append(((a, 0), t, va, z))
    R = {}
    for f, L in J.items():
        for i in range(0, len(L), 400): R.update(rcbatch.run(L[i:i + 400], list(f)))
    S = [(a, W[a][0], W[a][1], rcread.dist(R[a, 0]), rcread.dist(R[a, 1])) for a in W]
    print("%d functions, flags differ in %d, lifted %d, %.0f s" % (len(A), n, len(S), time.time() - t0))
    for m in ("fast", "precise"):
        Q = [s for s in S if s[2] == m]
        print("to %s: %d; exact by guess %d, by the object file %d; fewer rows %d, more %d" % (m, len(Q), sum(s[3] == 0 for s in Q), sum(s[4] == 0 for s in Q),
              sum(s[4] < s[3] for s in Q), sum(s[4] > s[3] for s in Q)))
        print("  lost", [s for s in Q if s[3] == 0 and s[4]][:20]); print("  won", [s[0] for s in Q if s[4] == 0 and s[3]][:30])
        print("  more rows", [s for s in Q if s[4] > s[3]][:20])
