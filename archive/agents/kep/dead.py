"""dead.py OUT: stores that a later store of the same block overwrites, nothing reading or calling in between"""
import sys as _s, pathlib as _p; _R = _p.Path(__file__).resolve().parents[3]; _s.path[:0] = [str(_R / "rc"), str(_R / "scripts")]; from rcpath import in_project; _here = str(_R / "scripts")  # noqa: E401,E402,E702
import sys, json, collections
import rcfn
def dead(F):
    out = []
    for b in F.blocks:
        I = F.ins[b.start:b.end] if isinstance(b.start, int) and b.start < len(F.ins) else []
        for i, y in enumerate(I):
            if not y.mn.startswith("mov") or not y.ops or y.ops[0].k != "m" or y.ops[0].base in (None, "rsp"): continue
            o = y.ops[0]; mid = []
            for j in range(i + 1, len(I)):
                z = I[j]
                if z.mn == "call" or z.lock: break
                w = z.ops[0] if z.ops else None
                if any(p.k == "m" and z.mn != "lea" for p in z.ops[1:]): break
                if w is not None and w.k == "m":
                    if (w.base, w.index, w.disp) == (o.base, o.index, o.disp) and w.w >= o.w and z.mn.startswith("mov"):
                        out.append((hex(y.addr), hex(z.addr), len(mid))); break
                    if not z.mn.startswith("mov"): break
                    mid.append(z)
                if w is not None and w.k == "r" and w.reg in (o.base, o.index) and z.mn not in ("cmp", "test"): break
    return out
if __name__ == "__main__":
    R = json.load(open(in_project("runs/low/%s.json") % sys.argv[1])); C = collections.Counter(); E = []
    for a, size, n, err, d in R:
        try: F = rcfn.Fn(int(a, 16), size)
        except Exception: continue
        x = dead(F)
        if x: C["none" if n is None else "exact" if n == 0 else "miss"] += 1; E.append((n, size, a, x[:2]))
    print(C); E.sort(key=lambda e: (e[0] is None, e[0] or 0))
    for e in E[:70]: print(e)
