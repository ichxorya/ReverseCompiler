"""veckind.py LIST.json .. seen=A.json,B.json: per kind of vector (what choose() goes by) the default against "-", over functions and over unseen families"""
import os as _o, sys as _s; _s.path.insert(0, _o.path.join(_o.path.dirname(_o.path.dirname(_o.path.abspath(__file__))), _o.environ.get("RC_CODE", "rc"))); from rcpath import in_project; _here = _o.path.dirname(_o.path.abspath(__file__))  # noqa: E401,E402,E702
import sys, json, collections
import rcread, rcbatch, rctruth, rclow, rcpe
from capstone import Cs, CS_ARCH_X86, CS_MODE_64
md = Cs(CS_ARCH_X86, CS_MODE_64); im = rcpe.image()
key = lambda a: tuple(x[2] for x in md.disasm_lite(im.read(int(a, 16), rctruth.size_of(a)), int(a, 16)))
A = [a for f in sys.argv[1:] if not f.startswith("seen=") for a in json.load(open(f))]
seen = {key(a) for f in sys.argv[1:] if f.startswith("seen=") for g in f[5:].split(",") for a in json.load(open(g))}
J = collections.defaultdict(list); K = {}
if len(A) > 100:
    import heavy; heavy.turn()
for a in dict.fromkeys(A):
    try: L = rclow.Lift(a, {})
    except Exception: continue
    if not (L.vecs or L.vecs1): continue
    K[a] = (L.vauto, L.vecn, min(L.vecs, 3), min(L.vecs1, 3), L.vecbad > 0)
    for o in ("", "-", "1", "2", "3"):
        try: t = rcread.start(a, {"vec": o} if o else {}); t = t[0] if isinstance(t, tuple) else t
        except Exception: continue
        J[tuple(rcread.L0_flags(a)[0])].append(((a, o), t, int(a, 16), rctruth.size_of(a)))
R = {}
for f, L in J.items():
    for i in range(0, len(L), 300): R.update({k: rcread.dist(r) for k, r in rcbatch.run(L[i:i + 300], list(f)).items()})
G = collections.defaultdict(list)
for a, k in K.items(): G[k[0], k[1]].append(a); G["all", ""].append(a)
for u in (0, 1):
    print("unseen families" if u else "all functions")
    for k, L in sorted(G.items(), key=str):
        L = [a for a in L if all((a, o) in R and R[a, o] < 1 << 19 for o in ("", "-", "1", "2", "3")) and not (u and key(a) in seen)]
        if L: print("  ", k, len(L), "exact auto/-/1/2/3", [sum(R[a, o] == 0 for a in L) for o in ("", "-", "1", "2", "3")], "auto fewer", sum(R[a, ""] < R[a, "-"] for a in L), "more", sum(R[a, ""] > R[a, "-"] for a in L), "sum", [sum(min(R[a, o], 400) for a in L) for o in ("", "-", "1", "2", "3")])
json.dump({a: [K[a]] + [R.get((a, o)) for o in ("", "-", "1", "2", "3")] for a in K}, open(in_project("runs/low/flt_veckind.json"), "w"))
