"""python leverdiff.py OLD.json NEW.json VA VB: per changed canonical text, which part-A lever shows in the diff;
with the rows of benchmark versions VA / VB"""
from rcpath import in_project  # noqa: E402
import sys, json, difflib, re, glob
o, n = json.load(open(sys.argv[1])), json.load(open(sys.argv[2]))
va, vb = sys.argv[3], sys.argv[4]
rows = {}
for v in (va, vb):
    for p in glob.glob(in_project("runs/rcbench_*_%s.jsonl") % v):
        s = p.replace("\\", "/").split("/")[-1].split("_")[1]
        for l in open(p):
            r = json.loads(l)
            rows.setdefault(r["addr"], {})[v] = r.get("best_rows")
            rows[r["addr"]]["s"] = s
MARK = [("L1 16-bit sign", r"unsigned short \*"), ("L2 stack args", r"^extern \"C\""), ("L3 float zero", r"= -?[0-9.e+-]+f;$"),
        ("L4 param copy", r"\ba\d+_c\b"), ("L6 rdtsc", r"__rdtsc|<< 32"), ("L7 volatile pair", r"volatile int \*"),
        ("B8a accum", r"."), ]
cnt = {}
for a in sorted(o):
    if o[a] == n.get(a):
        continue
    d = [l for l in difflib.unified_diff(o[a].split("\n"), n[a].split("\n"), lineterm="", n=0)
         if l[:1] in "+-" and not l.startswith(("+++", "---"))]
    hit = [name for name, pat in MARK[:6] if any(re.search(pat, l[1:].strip()) for l in d)]
    r = rows.get(a, {})
    print(a, r.get("s"), "%s->%s" % (r.get(va), r.get(vb)), hit or ["other: " + (d[0][:90] if d else "")])
    for h in hit:
        cnt.setdefault(h, []).append((a, r.get(va), r.get(vb)))
for h, l in sorted(cnt.items()):
    print(h, len(l), "better", sum(1 for _a, x, y in l if x is not None and y is not None and y < x),
          "worse", sum(1 for _a, x, y in l if x is not None and y is not None and y > x))
