import sys
import rcdec
from rcemit import core
a = sys.argv[1]
t, d = rcdec.decompile(a, {})
for r, ps in d.webs.items():
    print("web", r, d.webname.get(r) if hasattr(d, "webname") else "")
    for p in ps:
        us = [u for u in d._users.get(p.id, ()) if u.id in d.live]
        print("  phi", p.id, "blk", p.x[0], p.x[1], "ops", [(o.op, o.id) for o in p.a], "users", [(u.op, u.id, d.blk_of.get(u.ins)) for u in us])
for b, its in d.items.items():
    for it in its:
        if it["k"] == "asg":
            print("asg blk", b, "pos", it["pos"], "web", it["web"], "val", it["v"].op, it["v"].id)
