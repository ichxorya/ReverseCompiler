"""altshow.py FILE.jsonl ADDR NAME-PART..: apply the alternatives whose names contain these parts, one after the other, to the stored best text; print text and rows.
A part `rows` prints the rows at that point"""
import sys as _s, pathlib as _p; _R = _p.Path(__file__).resolve().parents[3]; _s.path[:0] = [str(_R / "rc"), str(_R / "scripts")]; from rcpath import in_project; _here = str(_R / "scripts")  # noqa: E401,E402,E702
import sys, json, re
import rcread, rcbatch
a = sys.argv[2]
for l in open(sys.argv[1], encoding="utf-8"):
    r = json.loads(l)
    if r["addr"] == a: break
s = rcread.Src(r["text"]); fl = r["flags"] if isinstance(r["flags"], list) else r["flags"].split()
def rows(s):
    x = rcbatch.run([(1, s.text(), int(a, 16), r["size"])], fl)[1]
    print("rows", x.get("rows"), (x.get("err") or "")[-400:])
    f = lambda i: "%x %-6s %s" % (i.addr & 0xffff, i.mn, i.ops)
    for tag, G, O in x.get("diff", []): print("  ", tag, "|", "; ".join(map(f, G))[:260], "|", "; ".join(map(f, O))[:260])
for p in sys.argv[3:]:
    if p == "rows": rows(s); continue
    if p == "list": print("\n".join("%s: %s" % (k, n) for k, n, f in rcread.alternatives(s) if k not in ("order", "keep", "name", "base"))); continue
    q = [(k, n, f) for k, n, f in rcread.alternatives(s) if p in n]
    for k, n, f in q:
        o = f(s)
        if o is not None: s = o; print("applied", k, n); break
    else: print("NOT applied:", p, [n for _k, n, _f in q][:5])
print(s.text()[s.text().index("rt_fn("):]); rows(s)
