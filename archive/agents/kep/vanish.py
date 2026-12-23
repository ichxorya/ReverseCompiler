"""vanish.py OUT: callee-saved registers that are saved and restored but not used in between, against the rows of the first text"""
import sys as _s, pathlib as _p; _R = _p.Path(__file__).resolve().parents[3]; _s.path[:0] = [str(_R / "rc"), str(_R / "scripts")]; from rcpath import in_project; _here = str(_R / "scripts")  # noqa: E401,E402,E702
import sys, json, collections
import rcfn
from rcfn import SAVED
def empty(F):
    """callee-saved registers a function saves without using them"""
    n = collections.Counter(); sv = set()
    for y in F.ins:
        for k, o in enumerate(y.ops):
            if o.k == "r" and o.reg in SAVED:
                if y.mn in ("push", "pop") or y.mn in ("mov", "movaps", "movups") and any(p.k == "m" and p.base in ("rsp", "r11", "rax", "rbp") for p in y.ops) and o.w in (64, 128):
                    sv.add(o.reg)
                    if y.mn == "push" or y.mn != "pop" and k: n[o.reg, "s"] += 1
                    else: n[o.reg, "l"] += 1
                else: n[o.reg, "u"] += 1
            if o.k == "m":
                for r in (o.base, o.index):
                    if r in SAVED: n[r, "u"] += 1
    return [r for r in sv if n[r, "s"] == 1 and n[r, "l"] >= 1 and not n[r, "u"]]
if __name__ == "__main__":
    R = json.load(open(in_project("runs/low/%s.json") % sys.argv[1])); C = collections.Counter(); E = collections.defaultdict(list)
    for a, size, n, err, d in R:
        try: F = rcfn.Fn(int(a, 16), size)
        except Exception: continue
        e = empty(F)
        if e:
            k = "none" if n is None else "exact" if n == 0 else "miss"; C[k, len(e)] += 1; E[k].append((n or 0, size, a, " ".join(e)))
    print(C)
    for k in E: print(k, len(E[k]), sorted(E[k])[:60])
