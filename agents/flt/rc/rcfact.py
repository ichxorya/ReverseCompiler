"""FactCanonSort seen from inside: operands of each sorted node with kind, key, symbol id and name, before / after"""
import sys
import rctrace, rcil
src = open(sys.argv[1], encoding="utf-8").read()
flags = sys.argv[2:] or ["/O2"]
t = rctrace.Tracer()
il = rcil.IL(t)
out = []

def ops(node):
    res, p, n = [], t.u32(node + 0x30), 0
    while p and n < 40:
        kind = t.u8(p + 0xc)
        key = t.u32(p + 0x18)
        d = {"p": p, "kind": kind, "key": key, "op": t.u16(p + 8)}
        if kind in (1, 2):
            s = t.u32(p + 0x24)
            d["sid"] = t.u32(s + 0x20) if s else None
            d["defd"] = t.u32(s + 0x18) if s else None
            d["name"] = il.symtext(s) if s else None
        elif kind in (5, 6):
            b = t.u32(p + 0x30); d["disp"] = t.i32(p + 0x38)
            if b:
                bk = t.u8(b + 0xc); d["bkind"] = bk
                if bk in (1, 2):
                    s = t.u32(b + 0x24)
                    d["sid"] = t.u32(s + 0x20) if s else None
                    d["defd"] = t.u32(s + 0x18) if s else None
                    d["name"] = il.symtext(s) if s else None
        elif kind == 7:
            d["val"] = t.i32(p + 0x28)
        res.append(d)
        p = t.u32(p + 4); n += 1
    return res

def enter(t, c):
    node = c.ecx
    return {"node": node, "before": ops(node), "op": t.u16(node + 8), "kind": t.u8(node + 0xc)}

def leave(t, c, saved):
    if not saved: return
    a = ops(saved["node"])
    if len(a) < 2: return
    out.append((saved, a, t.u32(saved["node"] + 0x18)))

t.on("FactCanonSort", enter=enter, leave=leave)
r = t.run(src, flags)
print("rc", r.get("rc"), "sorted nodes with >= 2 operands:", len(out))
def fmt(d):
    s = "k%d" % d["kind"]
    if "name" in d: s += " %s#%s" % (d["name"], d["sid"])
    if "disp" in d: s += " [+%d]" % d["disp"]
    if "val" in d: s += " %d" % d["val"]
    if d.get("defd"): s += " def"
    return s
for saved, a, nk in out[:int(1e9)]:
    b = saved["before"]
    moved = [x["p"] for x in b] != [x["p"] for x in a]
    print("node op %#x kind %d key %08x %s" % (saved["op"], saved["kind"], nk, "REORDERED" if moved else ""))
    print("   before: " + " | ".join(fmt(x) for x in b))
    print("   after : " + " | ".join("%s key %08x" % (fmt(x), x["key"]) for x in a))
