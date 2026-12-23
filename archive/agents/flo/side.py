"""side.py FILE.jsonl ADDR ..: per function the body of the true source, our best text, the differing rows, the lines left in FILE's walk"""
import sys as _s, pathlib as _p; _R = _p.Path(__file__).resolve().parents[3]; _s.path[:0] = [str(_R / "rc"), str(_R / "scripts")]; from rcpath import in_project; _here = str(_R / "scripts")  # noqa: E401,E402,E702
import sys, json, re
import rcprint, rcbatch
def body(t, nm):
    n = re.match(r"\?+(?:0|1|_\w)?(\w+)@", nm); n = n.group(1) if n else nm
    i = [m.start() for m in re.finditer(r"\b%s\b\s*\(" % re.escape(n), t)]
    for k in reversed(i):
        j = t.find("{", k); s = t.find(";", k)
        if j >= 0 and (s < 0 or j < s):
            a = t.rfind("\n", 0, k) + 1; d = 0
            for e in range(j, len(t)):
                d += (t[e] == "{") - (t[e] == "}")
                if d == 0: return t[a:e + 1]
    return t[-1500:]
F = {}
for l in open(sys.argv[1], encoding="utf-8"):
    r = json.loads(l); F[r["addr"]] = r
for a in sys.argv[2:]:
    if a == "full": continue
    r = F[a]; q = rcprint.truth_cap(a)
    print("=" * 20, a, r["size"], "B rows", r.get("rows"))
    t = q["text"]
    if "full" in sys.argv: print(t)
    else: print(re.sub(r"\n\s*\n", "\n", body(t, q["name"])))
    fl = r["flags"] if isinstance(r["flags"], list) else r["flags"].split()
    x = rcbatch.run([(1, r["text"], int(a, 16), r["size"])], fl)[1]
    t = r["text"]; print("--- ours"); print(t[t.index("rt_fn(") - 5:])
    s = lambda i: "%x %-6s %s" % (i.addr & 0xffff, i.mn, i.ops)
    for tag, G, O in x.get("diff", []):
        print("  ", tag, "|", "; ".join(map(s, G))[:260], "|", "; ".join(map(s, O))[:260])
