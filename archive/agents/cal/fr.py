"""fr.py ADDR.. [f=first5.json]: the stored rows of first texts"""
import sys as _s, pathlib as _p; _R = _p.Path(__file__).resolve().parents[3]; _s.path[:0] = [str(_R / "rc"), str(_R / "scripts")]; from rcpath import in_project; _here = str(_R / "scripts")  # noqa: E401,E402,E702
import json, sys
O = dict(x.split("=", 1) for x in sys.argv[1:] if "=" in x)
R = {r[0]: r for r in json.load(open(in_project("runs/low/") + O.get("f", "first5.json")))}
for a in [x for x in sys.argv[1:] if "=" not in x]:
    r = R[a]
    print("==", a, r[1], "B rows", r[2])
    for t, g, o in r[4]:
        for x in g: print("  G ", x[:100])
        for x in o: print("  O ", x[:100])
