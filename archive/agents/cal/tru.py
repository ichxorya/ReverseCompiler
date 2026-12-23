"""tru.py ADDR [diff] [< variants]: the known true source, its rows; then replacements `old ==> new` in it (variants separated by blank lines)"""
import sys as _s, pathlib as _p; _R = _p.Path(__file__).resolve().parents[3]; _s.path[:0] = [str(_R / "rc"), str(_R / "scripts")]; from rcpath import in_project; _here = str(_R / "scripts")  # noqa: E401,E402,E702
import sys
import rcprint, rcbatch, rctruth
a = sys.argv[1]
d = rcprint.truth_cap(a)
if not d:
    print("no true source"); sys.exit()
t, fl = d["text"], d["flags"]
va, size = int(a, 16), rctruth.size_of(a)
def show(q):
    s = lambda i: "%x %-7s %s" % (i.addr & 0xffff, i.mn, i.ops)
    for tag, G, O in q.get("diff") or []:
        for g in G: print("  G ", s(g)[:100])
        for o in O: print("  O ", s(o)[:100])
if sys.stdin.isatty() or "show" in sys.argv:
    import re
    print(" ".join(fl))
    print(re.sub(r"(?:    virtual void vf\d+\(\);\n)+", "    ..\n", t) if "all" not in sys.argv else t)
import rccmp
q = rccmp.compile_and_compare(t, fl, va, size, d.get("name") or "")
print("true source: rows", q.get("rows"), q.get("err"))
if not sys.stdin.isatty():
    V = [v for v in sys.stdin.read().replace("\r", "").split("\n\n") if v.strip()]
    for v in V:
        o = t
        for ln in v.strip("\n").split("\n"):
            x, y = ln.split(" ==> ") if " ==> " in ln else (ln.replace(" ==>", ""), "")
            y = y.replace("\\n", "\n")
            if x not in o:
                print("not found:", x)
            o = o.replace(x, y)
        q = rccmp.compile_and_compare(o, fl, va, size, d.get("name") or "")
        print("--", v.strip()[:160], "-> rows", q.get("rows"), (q.get("err") or "")[-300:])
        if "diff" in sys.argv:
            show(q)
