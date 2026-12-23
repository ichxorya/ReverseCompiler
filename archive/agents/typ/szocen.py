"""szocen.py N SEED: compares of SizeOpt read back whose left side is a VARIABLE (several readers): there SzoLeafHiZero 10142fc0 knows nothing"""
import sys as _s, pathlib as _p; _R = _p.Path(__file__).resolve().parents[3]; _s.path[:0] = [str(_R / "rc"), str(_R / "scripts")]; from rcpath import in_project; _here = str(_R / "scripts")  # noqa: E401,E402,E702
import sys, json, random, time
import rcread, rclow, rcszo
F = json.load(open(in_project("local/f4check/function_index.json")))["functions"]
F = [(int(f["address"], 16) if isinstance(f["address"], str) else f["address"], f["size"]) for f in F]
F = [f for f in F if 24 <= f[1] <= 700]; random.Random(int(sys.argv[2])).shuffle(F)
old = rcszo.Rules.szocmp; H = []
def new(self, n):
    k = self.szos; a = n.a[0]
    old(self, n)
    if self.szos > k:
        A = n.a[0]
        while A.op == "cv": A = A.a[0]
        H.append((self.addr, A.op, len(self.use.get(A.x, ())) if A.op == "r" else 0))
rcszo.Rules.szocmp = new
t0 = time.time()
for a, z in F[:int(sys.argv[1])]:
    try: rcread.start(hex(a))
    except Exception: pass
print(len(H), "compares", sum(h[1] == "r" for h in H), "of a variable, %.0f s" % (time.time() - t0)); print(sorted(set(h for h in H if h[1] == "r")))
