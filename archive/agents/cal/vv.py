"""vv.py ADDR [f=FILE.jsonl] [notrue] [norows]: the stored end text of the vocabulary walk, its rows, and the known true source's body"""
import sys as _s, pathlib as _p; _R = _p.Path(__file__).resolve().parents[3]; _s.path[:0] = [str(_R / "rc"), str(_R / "scripts")]; from rcpath import in_project; _here = str(_R / "scripts")  # noqa: E401,E402,E702
import sys, json, re
import rcbatch, rcprint, rcfix
O = dict(x.split("=", 1) for x in sys.argv[2:] if "=" in x)
a = sys.argv[1]
f = O.get("f", in_project("runs/low/voc1.jsonl"))
r = [json.loads(l) for l in open(f, encoding="utf-8")]
r = [x for x in r if x["addr"] == a and x.get("text")][-1]
t = r["text"]
fl = r["flags"] if isinstance(r["flags"], list) else r["flags"].split()
print(a, r["size"], "B", " ".join(fl))
print(t[t.index("rt_fn(") - 20:])
if "norows" not in sys.argv:
    q = rcbatch.run([(1, t, int(a, 16), r["size"])], fl)[1]
    s = lambda i: "%x %-7s %s" % (i.addr & 0xffff, i.mn, i.ops)
    for tag, G, P in q.get("diff", []):
        for g in G: print("  G ", s(g)[:100])
        for o in P: print("  O ", s(o)[:100])
    print("rows", q.get("rows"), q.get("err"))
if "notrue" not in sys.argv:
    T = rcfix.trip(a, "opt")
    if T and T.get("text"):
        t = T["text"]; print("---- from the true list: code equal", T.get("code")); print(t[t.index("rt_fn(") - 20:])
