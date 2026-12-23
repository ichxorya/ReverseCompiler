"""fd.py FILE ADDR ..: text of a whole-reader result and its rows against the game"""
import sys as _s, pathlib as _p; _R = _p.Path(__file__).resolve().parents[3]; _s.path[:0] = [str(_R / "rc"), str(_R / "scripts")]; from rcpath import in_project; _here = str(_R / "scripts")  # noqa: E401,E402,E702
import sys, json, difflib
import rcread, rcbatch, rctruth
R = {}
for r in map(json.loads, open(in_project("runs/low/%s.jsonl") % sys.argv[1], encoding="utf-8")): R[r["addr"]] = r
for a in sys.argv[2:]:
    t = R[a]["text"]; i = t.index('extern "C"', t.index("rt_fn(") - 40)
    print("==", a, R[a]["rows"]); print(t[i:])
    r = rcbatch.run([(0, t, int(a, 16), rctruth.size_of(a))], R[a]["flags"])[0]
    print({k: (v if not isinstance(v, (list, str)) or len(v) < 300 else str(v)[:900]) for k, v in r.items()})
