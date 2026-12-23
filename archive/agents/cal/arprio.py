"""arprio.py ADDR: class, rank and appearances of the parameters' lifetimes for every argument count the call could have"""
import sys as _s, pathlib as _p; _R = _p.Path(__file__).resolve().parents[3]; _s.path[:0] = [str(_R / "rc"), str(_R / "scripts")]; from rcpath import in_project; _here = str(_R / "scripts")  # noqa: E401,E402,E702
import sys, json
import rcread, rctruth, rcreg, rcbatch, rccall
a = sys.argv[1]; t = rcread.start(a); f = list(rcread.L0_flags(a)[0]); z = rctruth.size_of(a); va = int(a, 16)
S = rcread.Src(t); M = rccall.arities(S)
T = [("as read", t)] + [("%s %d -> %d" % m, rccall.arity(m)(S).text()) for m in M]
for k, (n, x) in enumerate(T):
    r = rcbatch.run([(k, x, va, z)], f).get(k); rec = rcreg.record([(k, x, va, z)], f).get(k)
    P = [((d.get("sym") or {}).get("name"), d.get("prio"), len(d.get("apps") or []), d.get("ranges"), [q.get("reg") for q in d.get("tries") or []][-1:]) for d in rec["order"] if ((d.get("sym") or {}).get("name") or "").startswith("a")] if rec else None
    print(n, "| rows", rcread.dist(r)); [print("    ", p) for p in P or []]
