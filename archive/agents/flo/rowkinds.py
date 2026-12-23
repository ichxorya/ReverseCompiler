"""rowkinds.py FILE.jsonl MAXROWS [from=0] [n=100] [pat=REGEX]: the stored best texts compiled again; every differing block of the near ones, one line each, instructions without addresses"""
import sys as _s, pathlib as _p; _R = _p.Path(__file__).resolve().parents[3]; _s.path[:0] = [str(_R / "rc"), str(_R / "scripts")]; from rcpath import in_project; _here = str(_R / "scripts")  # noqa: E401,E402,E702
import sys, json, re, collections
import rcbatch, rcread
o = dict(x.split("=", 1) for x in sys.argv[3:] if "=" in x); P = re.compile(o.get("pat", "."))
R = [json.loads(l) for l in open(sys.argv[1], encoding="utf-8")]
R = [r for r in R if r.get("text") and 0 < (r.get("rows") or 0) <= int(sys.argv[2])]
R.sort(key=lambda r: r["rows"]); print(len(R), "functions with 1 ..", sys.argv[2], "rows"); R = R[int(o.get("from", 0)):][:int(o.get("n", 100))]
G = collections.defaultdict(list)
for r in R: G[tuple(r["flags"] if isinstance(r["flags"], list) else r["flags"].split())].append(r)
f = lambda i: re.sub(r"(qword|dword|byte|word) ptr ", lambda m: m.group(1)[0] + " ", "%s %s" % (i.mn, i.ops))
for fl, L in G.items():
    X = rcbatch.run([(r["addr"], r["text"], int(r["addr"], 16), r["size"]) for r in L], list(fl))
    for r in L:
        out = []
        for tag, A, B in X[r["addr"]].get("diff") or []:
            x = "; ".join(map(f, A))[:150] + "  |  " + "; ".join(map(f, B))[:150]
            if P.search(x): out.append("     %s  %s" % (tag[:3], x))
        if out: print("==", r["addr"], r["size"], "rows", rcread.dist(X[r["addr"]])); print("\n".join(out[:8]))
