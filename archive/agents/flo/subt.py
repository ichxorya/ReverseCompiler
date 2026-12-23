"""subt.py FILE.jsonl ADDR [diff] [show] < variants: replacements in the STORED best text; 'old ==> new' lines (\\n = line end; old may be a regex with `re:` in front), a blank line ends a variant"""
import sys as _s, pathlib as _p; _R = _p.Path(__file__).resolve().parents[3]; _s.path[:0] = [str(_R / "rc"), str(_R / "scripts")]; from rcpath import in_project; _here = str(_R / "scripts")  # noqa: E401,E402,E702
import sys, json, re
import rcbatch, rcread
a = sys.argv[2]
for l in open(sys.argv[1], encoding="utf-8"):
    r = json.loads(l)
    if r["addr"] == a: break
t = r["text"]; t = "\n".join(x.strip() if i else x for i, x in enumerate(t.split("\n")))
fl = r["flags"] if isinstance(r["flags"], list) else r["flags"].split()
V, cur = [], []
for ln in sys.stdin.read().split("\n") + [""]:
    if ln.strip(): cur.append(ln)
    elif cur: V.append(cur); cur = []
T = [("base", t)]
for i, v in enumerate(V):
    q = t; ok = True
    for ln in v:
        old, new = ln.split("==>"); old, new = old.strip().replace("\\n", "\n"), new.strip().replace("\\n", "\n")
        if old.startswith("re:"):
            q2 = re.sub(old[3:], new, q)
            if q2 == q: ok = False; print("variant", i + 1, "not found:", old)
            q = q2; continue
        if old not in q: ok = False; print("variant", i + 1, "not found:", old)
        q = q.replace(old, new)
    if ok: T.append((i + 1, q))
T = [(k, ('#include <string.h>\n' if 'memcmp(' in q and 'string.h' not in q else '') + q) for k, q in T]
R = rcbatch.run([(k, q, int(a, 16), r["size"]) for k, q in T], fl)
f = lambda i: "%x %-6s %s" % (i.addr & 0xffff, i.mn, i.ops)
for k, q in T:
    print("==", k, rcread.dist(R[k]), str(R[k].get("err") or "")[-300:])
    if "show" in sys.argv: print(q[q.index("rt_fn("):])
    if "diff" in sys.argv:
        for tag, G, O in R[k].get("diff") or []: print("     ", tag, "|", "; ".join(map(f, G))[:200], "|", "; ".join(map(f, O))[:200])
