"""gotoshow.py FILE.jsonl [max=3] ADDR..: the skeleton of the texts with gotos: heads, jumps, labels, what stands around them"""
import sys as _s, pathlib as _p; _R = _p.Path(__file__).resolve().parents[3]; _s.path[:0] = [str(_R / "rc"), str(_R / "scripts")]; from rcpath import in_project; _here = str(_R / "scripts")  # noqa: E401,E402,E702
import sys, json, re
o = dict(x.split("=", 1) for x in sys.argv[2:] if "=" in x); W = [x for x in sys.argv[2:] if "=" not in x]
for l in open(sys.argv[1], encoding="utf-8"):
    r = json.loads(l); t = r.get("text")
    if not t or W and r["addr"] not in W: continue
    B = t[t.index("rt_fn("):].split("\n")
    G = [i for i, x in enumerate(B) if re.search(r"\bgoto \w+;", x)]
    if not G or len(G) > int(o.get("max", 3)): continue
    keep = set()
    for i, x in enumerate(B):
        if re.match(r"^(if|while|do|for|\}|switch)", x.strip()) or re.match(r"^\s*L\d+: ;", x) or i in G or re.match(r"\s*(return|break|continue)", x): keep.add(i)
        if i in G or re.match(r"^\s*L\d+: ;", x): keep |= {i - 1, i + 1, i + 2}
    print("=" * 8, r["addr"], r["size"], "rows", r.get("rows"), len(G), "gotos")
    d, last = 0, -1
    for i, x in enumerate(B):
        x = x.strip()
        if x.startswith("}"): d -= 1
        if i in keep:
            if last < i - 1: print("  " * d + "   ..")
            print("%s%s" % ("  " * d, x[:110] + (" ... {" if x.endswith("{") and len(x) > 110 else "")))
            last = i
        if x.endswith("{") and x[:1] != "{" or x == "{": d += 1
