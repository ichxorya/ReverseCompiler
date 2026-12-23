"""list the register-only misses of first2.json -> runs/low/reg_list.json"""
import sys as _s, pathlib as _p; _R = _p.Path(__file__).resolve().parents[3]; _s.path[:0] = [str(_R / "rc"), str(_R / "scripts")]; from rcpath import in_project; _here = str(_R / "scripts")  # noqa: E401,E402,E702
import sys, json, re, collections
src = open(_here + "/clus.py").read().split("G = coll")[0].replace("json.load(open(", "(lambda *_: None)((").replace("sys.argv[2]", "'8'").replace("len(sys.argv) > 3", "0").replace("sys.argv[1]", "'x'")
exec(src)
R = json.load(open(in_project("runs/low/first2.json"))); out = []
for a, size, n, err, d in R:
    if not n: continue
    A = [norm(x) for t, g, o in d for x in g]; B = [norm(x) for t, g, o in d for x in o]
    if A == B: out.append((a, size, n, err, len(d)))
print(len(R), len(out), sum(1 for x in out if x[4] >= 14), collections.Counter(bool(x[3]) for x in out), out[:5])
json.dump(out, open(in_project("runs/low/reg_list.json"), "w"))
