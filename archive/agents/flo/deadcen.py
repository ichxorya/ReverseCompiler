"""deadcen.py N SEED: switches whose last case is only seen from a dead `dec` / `sub` (Lift.chains, case without a block): how many, and how many of
them have nothing to do on the way of the rest (the value the rest sets stands in front of the switch)"""
import sys as _s, pathlib as _p; _R = _p.Path(__file__).resolve().parents[3]; _s.path[:0] = [str(_R / "rc"), str(_R / "scripts")]; from rcpath import in_project; _here = str(_R / "scripts")  # noqa: E401,E402,E702
import sys, json, random, collections, time
import rclow, heavy
if __name__ == "__main__":
    N, seed = int(sys.argv[1]), int(sys.argv[2]); lo, hi = (int(x) for x in (sys.argv[3:5] or (40, 900)))
    F = json.load(open(in_project("local/f4check/function_index.json")))["functions"]
    F = [(int(f["address"], 16) if isinstance(f["address"], str) else f["address"], f["size"]) for f in F]
    F = [f for f in F if lo <= f[1] <= hi]; random.Random(seed).shuffle(F)
    if N > 100: heavy.turn()
    C = collections.Counter(); X = {}; t0 = time.time()
    O = rclow.Lift.chains; now = []
    def ch(self):
        n = set(self.B); O(self)
        for i in self.order:
            b = self.B[i]
            if b.S and b.S[-1].kind == "sw" and any(t not in n for t in b.S[-1].x[0]):
                r = b.S[-1].x[1]
                now.append("empty" if not self.B[r].S else "same code")
    rclow.Lift.chains = ch
    for a, z in F[:N]:
        now.clear()
        try: L = rclow.Lift(hex(a), {})
        except Exception: C["no lift"] += 1; continue
        C["functions"] += 1
        for w in set(now): C[w] += 1; X.setdefault(w, []).append(hex(a))
    print("%.0f s" % (time.time() - t0), dict(C)); print(X)
