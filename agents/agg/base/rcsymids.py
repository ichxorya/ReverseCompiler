"""symbol numbers (sym+0x20) of every named symbol of each function, as the optimizer first sees them"""
import sys
import rctrace, rcil
src = open(sys.argv[1], encoding="utf-8").read()
t = rctrace.Tracer(); il = rcil.IL(t); got = []
def enter(t, c):
    il.reset()
    f = il.func()
    try: fname = t.cstr(t.u32(t.u32(f) + 4), 80)
    except Exception: fname = "?"
    rows = il.read(f); syms = {}
    seen = set()
    def walk(o, depth=0):
        if o["p"] in seen or depth > 6: return
        seen.add(o["p"])
        for k in ("sym", "msym"):
            if o.get(k):
                d = il.sym(o[k])
                if not d["phys"]: syms[d["id"]] = d["name"] or "t%d" % d["id"]
        for k in ("base", "index"):
            if o.get(k):
                try: walk(il.leaf(o[k]), depth + 1)
                except MemoryError: pass
    for r in rows:
        for o in (r.get("src") or []) + (r.get("dst") or []): walk(o)
    got.append((fname, sorted(syms.items())))
t.on("GlobalOptimize", enter=enter)
r = t.run(src, ["/O2"] + sys.argv[2:], timeout=60)
print("rc", r.get("rc"))
for fname, s in got:
    print(fname[:28], " ".join("%s#%d" % (n, i) for i, n in s)[:200])
