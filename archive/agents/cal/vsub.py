"""vsub.py ADDR [f=FILE.jsonl] [diff] < variants: replacements `old ==> new` (\\n = line break; `+decl T v;`) in the stored end text; variants separated by blank lines"""
import sys as _s, pathlib as _p; _R = _p.Path(__file__).resolve().parents[3]; _s.path[:0] = [str(_R / "rc"), str(_R / "scripts")]; from rcpath import in_project; _here = str(_R / "scripts")  # noqa: E401,E402,E702
import sys, json
import rcbatch
O = dict(x.split("=", 1) for x in sys.argv[2:] if "=" in x)
a = sys.argv[1]
r = [json.loads(l) for l in open(O.get("f", in_project("runs/low/voc1.jsonl")), encoding="utf-8")]
r = [x for x in r if x["addr"] == a and x.get("text")][-1]
fl = r["flags"] if isinstance(r["flags"], list) else r["flags"].split()
T, names = [r["text"]], ["as it is"]
for v in sys.stdin.read().replace("\r", "").split("\n\n"):
    if not v.strip():
        continue
    t = r["text"]
    for ln in v.strip("\n").split("\n"):
        if ln.startswith("+decl "):
            i = t.index("\n{\n", t.index("rt_fn("))
            t = t[:i + 3] + "    " + ln[6:] + "\n" + t[i + 3:]
            continue
        x, y = ln.split(" ==> ") if " ==> " in ln else (ln.replace(" ==>", ""), "")
        x, y = x.replace("\\n", "\n"), y.replace("\\n", "\n")
        n = int(x[1]) if x[:1] == "#" and x[1].isdigit() else None
        if n is not None:
            x = x[3:]
        q = "\n".join(l.strip() for l in t.split("\n"))
        if x not in q:
            print("not found:", x[:100])
        if n is None:
            t = q.replace(x, y)
        else:
            i = -1
            for _ in range(n):
                i = q.index(x, i + 1)
            t = q[:i] + y + q[i + len(x):]
    T.append(t); names.append(v.strip().split("\n")[0][:110])
R = rcbatch.run([(i, t, int(a, 16), r["size"]) for i, t in enumerate(T)], fl)
s = lambda i: "%x %-7s %s" % (i.addr & 0xffff, i.mn, i.ops)
for i, n in enumerate(names):
    q = R[i]
    print("rows %s  %s  %s" % (q.get("rows"), n, (q.get("err") or "")[-250:]))
    if "diff" in sys.argv:
        for tag, G, P in q.get("diff") or []:
            for g in G: print("      G ", s(g)[:100])
            for o in P: print("      O ", s(o)[:100])
