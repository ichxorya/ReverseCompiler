"""leftcen.py N SEED [MIN MAX]: how often is the LEFT operand of an == / != the one that is loaded (`mov r,[A]; cmp r,[B]`) although both are memory in the lifted list,
against the plain form (`mov r,[B]; cmp [A],r`)?"""
import sys as _s, pathlib as _p; _R = _p.Path(__file__).resolve().parents[3]; _s.path[:0] = [str(_R / "rc"), str(_R / "scripts")]; from rcpath import in_project; _here = str(_R / "scripts")  # noqa: E401,E402,E702
import sys, json, random, collections, time
import rclow, heavy
if __name__ == "__main__":
    N, seed = int(sys.argv[1]), int(sys.argv[2]); lo, hi = (int(x) for x in (sys.argv[3:5] or (24, 900)))
    F = json.load(open(in_project("local/f4check/function_index.json")))["functions"]
    F = [(int(f["address"], 16) if isinstance(f["address"], str) else f["address"], f["size"]) for f in F]
    F = [f for f in F if lo <= f[1] <= hi]; random.Random(seed).shuffle(F)
    if N > 100: heavy.turn()
    C = collections.Counter(); X = {}; t0 = time.time()
    for a, z in F[:N]:
        try: L = rclow.Lift(hex(a), {})
        except Exception: C["no lift"] += 1; continue
        C["functions"] += 1
        for i in L.order:
            for s in L.B[i].S:
                if s.k is None or s.k >= len(L.ins): continue
                for n in s.nodes():
                    if n.op == "cmp" and n.x in (1, 2):
                        q = [x for x in n.a]
                        for j in (0, 1):
                            while q[j].op == "cv": q[j] = q[j].a[0]
                        if q[0].op == "m" and q[1].op == "m":
                            k = s.k
                            while k >= 0 and L.ins[k].mn not in ("cmp",): k -= 1
                            if k < 0 or s.k - k > 4: C["far"] += 1; continue
                            o = L.ins[k].ops
                            w = "left loaded" if o[0].k == "r" and o[1].k == "m" else "right loaded" if o[0].k == "m" else "both loaded"
                            C[w, n.a[0].T[1]] += 1; X.setdefault((w, n.a[0].T[1]), []).append(hex(a))
    print("%.0f s" % (time.time() - t0), dict(C))
    for w, A in X.items(): print(w, len(set(A)), list(dict.fromkeys(A))[:12])
