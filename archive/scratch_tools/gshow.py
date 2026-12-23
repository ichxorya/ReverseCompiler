"""show a reading with its classified gotos (and the true source for matched samples): python gshow.py ADDR [canon|best|opt=val,...] [--src] [--dump]"""
from rcpath import in_project  # noqa: E402
import sys, json, re, sqlite3
import gotocause, rcdec
addr = sys.argv[1]
rd = sys.argv[2] if len(sys.argv) > 2 else "canon"
o = {}
if rd == "best":
    for s in ("g41a", "g41b", "g41c", "g41d", "g41e", "11", "23"):
        for l in open(in_project("runs/rcbench_%s_v12.jsonl") % s, encoding="utf-8"):
            r = json.loads(l)
            if r["addr"] == addr:
                o = dict(r.get("best_opts") or {})
                print("// best", r.get("best_rows"), r.get("best_label"))
    if "flip" in o:
        o["flip"] = [tuple(x) for x in o["flip"]]
elif rd != "canon":
    for kv in rd.split(","):
        k, v = kv.split("=")
        o[k] = v
t, d = rcdec.decompile(addr, o)
body = t[t.rindex("FUN_" + addr[2:]):]
print(body)
for g in gotocause.classify(d, d._gotos):
    print(g)
if "--dump" in sys.argv:
    for b in d.fn.blocks:
        print("B%d %s %s succ %s pred %s items %d" % (b.idx, hex(b.addr), b.term, b.succ, b.pred, len(d.items.get(b.idx, ()))))
if "--src" in sys.argv:
    db = sqlite3.connect(in_project("local/truth/ours.sqlite"))
    r = db.execute("select source from items where addr=?", (addr,)).fetchone()
    src = r[0] if r and r[0] else ""
    k = src.find("FUN_" + addr[2:] + "(")
    print("---- true source ----")
    print(src[max(0, k - 200):] if k >= 0 else src[-3000:])
