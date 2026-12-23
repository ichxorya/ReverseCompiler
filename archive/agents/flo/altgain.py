"""altgain.py KIND[,KIND] FILE.jsonl [ADDR..|@LIST.json] [show=1] [only=goto]: every alternative of these kinds applied ONCE to the stored best text of each
function; rows of the text -> best rows of an alternative.  For looking, no lock (small lists)"""
import sys as _s, pathlib as _p; _R = _p.Path(__file__).resolve().parents[3]; _s.path[:0] = [str(_R / "rc"), str(_R / "scripts")]; from rcpath import in_project; _here = str(_R / "scripts")  # noqa: E401,E402,E702
import sys, json, re, collections
import rcread, rcbatch, rcprint
o = dict(x.split("=", 1) for x in sys.argv[3:] if "=" in x); W = [x for x in sys.argv[3:] if "=" not in x]
A = {a for x in W for a in (json.load(open(x[1:])) if x[0] == "@" else [x])}
K = sys.argv[1].split(",")
F = {}
for l in open(sys.argv[2], encoding="utf-8"):
    r = json.loads(l)
    if r.get("text") and (not A or r["addr"] in A): F[r["addr"]] = r
S = collections.Counter()
for a, r in F.items():
    if "only" in o and o["only"] not in r["text"]: continue
    s = rcread.Src(r["text"]); fl = r["flags"] if isinstance(r["flags"], list) else r["flags"].split()
    T, name = [(0, r["text"], int(a, 16), r["size"])], {0: "-"}
    for k, nm, f in rcread.alternatives(s):
        if k not in K: continue
        try: q = f(s)
        except Exception as e:
            print(a, nm, "FAILS", type(e).__name__, e); S["fails"] += 1; continue
        if q is None or q.text() in [t[1] for t in T]: continue
        name[len(T)] = nm; T.append((len(T), q.text(), int(a, 16), r["size"]))
    if len(T) == 1: continue
    R = rcbatch.run(T, fl); d = {k: rcread.dist(x) for k, x in R.items()}
    bad = [k for k in d if d[k] >= 1 << 20]
    b = min((d[k], k) for k in d if k) if len(d) > 1 else (1 << 20, 0)
    S["n"] += 1; S["better"] += b[0] < d[0]; S["exact"] += b[0] == 0 and d[0] > 0; S["same"] += b[0] == d[0]; S["errors"] += len(bad)
    print("%s %4d B rows %s -> %s  %s   (%d texts, %d bad)" % (a, r["size"], d[0], b[0], name[b[1]][:80], len(T) - 1, len(bad)), flush=True)
    if bad and "show" in o:
        print("    ", name[bad[0]], (R[bad[0]].get("err") or "")[-300:].strip().replace("\n", " | "))
        if o["show"] == "2": print(T[bad[0]][1])
print(dict(S))
