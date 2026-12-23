"""basecmp.py N [SEED]: first texts of N game functions made by this copy and by the untouched start copy (base/): the texts must be the same.
With an address list instead of N: these.  No compile."""
import sys as _s, pathlib as _p; _R = _p.Path(__file__).resolve().parents[3]; _s.path[:0] = [str(_R / "rc"), str(_R / "scripts")]; from rcpath import in_project; _here = str(_R / "scripts")  # noqa: E401,E402,E702
import sys, json, random, subprocess
D = in_project("agents/ext/")
if sys.argv[1] == "text":
    sys.path.insert(0, D + sys.argv[2]); import rcread, rcpe
    assert ("/" + sys.argv[2] + "/") in rcread.__file__.replace(chr(92), "/") and ("/" + sys.argv[2] + "/") in rcpe.__file__.replace(chr(92), "/"), (rcread.__file__, rcpe.__file__)
    out = {}
    for a in json.load(sys.stdin):
        try: t = rcread.start(a); out[a] = t if isinstance(t, str) else t[0]
        except Exception as e: out[a] = "error " + type(e).__name__ + str(e)[:80]
    json.dump(out, sys.stdout); sys.exit()
if sys.argv[1].startswith("0x"): F = sys.argv[1:]
else:
    F = [r[0] for r in json.load(open(in_project("runs/low/first2.json")))]; random.Random(int((sys.argv[2:] or ["1"])[0])).shuffle(F); F = F[:int(sys.argv[1])]
if len(F) > 100: import heavy; heavy.turn()
import os, re                                                  # the modules put .../ext/rc in front of sys.path themselves: the start copy needs its own path
os.makedirs(D + "base_run", exist_ok=True)
for f in os.listdir(D + "base"):
    if f.endswith(".py"): b = open(D + "base/" + f, "rb").read().replace(b"rc/ag/ext/rc", b"rc/ag/ext/base_run"); open(D + "base_run/" + f, "wb").write(b)
P = [subprocess.Popen([sys.executable, __file__, "text", d], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True, encoding="utf-8") for d in ("base_run", "rc")]
for p in P: p.stdin.write(json.dumps(F)); p.stdin.close()
A, B = (json.loads(p.stdout.read()) for p in P)
X = [a for a in F if A[a] != B[a]]
print(len(F), "functions, texts that differ:", len(X), X[:20], "| errors", sum(t.startswith("error") for t in A.values()), sum(t.startswith("error") for t in B.values()))
for a in X[:3]: print("== base", a, "\n", A[a][:900], "\n== copy\n", B[a][:900])
