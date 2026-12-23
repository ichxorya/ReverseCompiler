"""which differences between truth and candidate INSIDE the compiler go with a failed match?
Per pass boundary: opcode multiset difference of the differing segments; a feature = (opcode, side with more).
Counted in functions whose candidate ends exact (E) and in the others (N)."""
from rcpath import in_project  # noqa: E402
import sys, json, collections
POINTS = ["read", "opt<", "opt>", "low<", "low>", "peep", "reg<", "reg>", "frame", "flow", "late", "sch<", "sch>", "emit"]
rows = [json.loads(l) for s in sys.argv[2:] for l in open(in_project("runs/stage_%s.jsonl") % s, encoding="utf-8")]
rows = [r for r in rows if r.get("status") == "ok" and r.get("truth_rows") == 0]
names = json.load(open(in_project("data/opnames.json"), encoding="utf-8"))
nm = lambda k: (max(names[k], key=names[k].get) if k in names else k)
pt = POINTS.index(sys.argv[1])
E = [r for r in rows if r["cand_rows"] == 0]; N = [r for r in rows if r["cand_rows"] != 0]
print("functions", len(rows), "exact", len(E), "not", len(N), "| boundary", sys.argv[1])
def feats(r):
    v = r["vec"][pt] if pt < len(r["vec"]) else None
    if not v or not v.get("sig"):
        return None, (v or {}).get("st")
    c = collections.Counter()
    for a, b in v["sig"]:
        for x in a: c[x] += 1
        for x in b: c[x] -= 1
    return {(k, "truth+" if n > 0 else "cand+") for k, n in c.items() if n}, v.get("st")
ce, cn = collections.Counter(), collections.Counter()
se, sn = collections.Counter(), collections.Counter()
for grp, cc, ss in ((E, ce, se), (N, cn, sn)):
    for r in grp:
        f, st = feats(r)
        ss["same" if st in ("=", "o", "~") else "order" if st == "p" else "differ" if st else "absent"] += 1
        for x in f or (): cc[x] += 1
print("state  exact:", dict(se), " not:", dict(sn))
allf = set(ce) | set(cn)
tab = sorted(allf, key=lambda f: -(cn[f] / max(1, len(N)) - ce[f] / max(1, len(E))))
print("%-22s %7s %7s   (share of exact / of not exact functions with the feature)" % ("feature", "exact", "not"))
for f in tab[:22]:
    print("%-22s %3d %3.0f%% %3d %3.0f%%" % (nm(f[0]) + " " + f[1], ce[f], 100.0 * ce[f] / max(1, len(E)), cn[f], 100.0 * cn[f] / max(1, len(N))))
print("  ...")
for f in tab[-6:]:
    print("%-22s %3d %3.0f%% %3d %3.0f%%" % (nm(f[0]) + " " + f[1], ce[f], 100.0 * ce[f] / max(1, len(E)), cn[f], 100.0 * cn[f] / max(1, len(N))))
