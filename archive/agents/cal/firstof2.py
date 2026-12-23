"""firstof2.py DIR LIST.json OUT.json: rows and text of the first texts with the modules of DIR (base = the state the copy started from)"""
import sys as _s, pathlib as _p; _R = _p.Path(__file__).resolve().parents[3]; _s.path[:0] = [str(_R / "rc"), str(_R / "scripts")]; from rcpath import in_project; _here = str(_R / "scripts")  # noqa: E401,E402,E702
import sys, json
sys.path.insert(0, sys.argv[1])
import rcread, rctruth, rcbatch
D = sys.argv[1].replace("\\", "/").rstrip("/")
A = json.load(open(sys.argv[2])); A = [a if isinstance(a, str) else a[0] for a in A]; out = {}
for a in A:
    try:
        t = rcread.start(a); f = list(rcread.L0_flags(a)[0]); va = int(a, 16)
        out[a] = [rcread.dist(rcbatch.run([(0, t, va, rctruth.size_of(a))], f)[0]), t]
    except Exception as e:
        out[a] = [None, "%s %s" % (type(e).__name__, e)]
bad = [n for n, m in sys.modules.items() if n.startswith("rc") and getattr(m, "__file__", None) and m.__file__.replace("\\", "/").rsplit("/", 1)[0] != D]
assert not bad, bad                                  # every module from DIR, none from another copy
json.dump(out, open(sys.argv[3], "w"))
print(rcread.__file__, len(out), "exact", sum(v[0] == 0 for v in out.values()), "no text", sum(v[0] is None for v in out.values()))
