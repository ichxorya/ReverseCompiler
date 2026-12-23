"""variadic scan (rcsig.variadic) against the debug records: the game (functions with a record) and the projects (all)"""
import os as _o, sys as _s; _s.path.insert(0, _o.path.join(_o.path.dirname(_o.path.dirname(_o.path.abspath(__file__))), _o.environ.get("RC_CODE", "rc"))); from rcpath import in_project; _here = _o.path.dirname(_o.path.abspath(__file__))  # noqa: E401,E402,E702
import sys, json, os
import rcext, rcsig, pdbfull
old = {int(a, 16): n for a, n in json.load(open(in_project("data/variadic.json"))).items()}
new = rcsig.variadic()
this = lambda s: bool(s.get("class")) and not pdbfull._static_member(s)
rec = {}
for f in os.listdir(in_project("local/pdbfull")):
    if f.startswith("0x"):
        s = json.load(open(in_project("local/pdbfull/") + f))
        if "params" in s and s.get("tier") == "high": rec[int(f[:-5], 16)] = len(s["params"]) - 1 + this(s) if s["params"][-1:] == ["void"] else None
def judge(V, R): return "true %d wrong count %d false %d missed %d" % (sum(R[a] == n for a, n in V.items() if a in R), sum(R[a] not in (n, None) for a, n in V.items() if a in R), sum(R[a] is None for a in V if a in R), sum(1 for a, n in R.items() if n is not None and a not in V))
print("game: list", len(old), "->", len(new), "| records", len(rec), "| old:", judge(old, rec), "| new:", judge(new, rec))
print("   missed", [hex(a) for a, n in rec.items() if n is not None and a not in new][:12], "false", [hex(a) for a in new if a in rec and rec[a] is None][:6])
for p in rcext.PROJECTS:
    P = rcext.use(p); V = rcsig.variadic(); R = {}
    for a, n, nm in rcext.functions(p):
        s = P.get(a); R[a] = len(s["params"]) - 1 + (bool(s.get("class")) and not P.static_member(s)) if s["params"][-1:] == ["void"] else None
    print(p, len(V), judge(V, R), [rcext.info(a)["name"][:40] for a, n in R.items() if n is not None and a not in V][:4], [rcext.info(a)["name"][:40] for a in V if R.get(a, 0) is None][:4])
