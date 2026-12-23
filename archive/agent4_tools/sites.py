"""python sites.py ADDR [--all] [--flip kind:key,...] [--text]: rows of each new site flipped alone (or a set together)"""
from rcpath import in_project  # noqa: E402
import sys, json
sys.path[:0] = [in_project("rc"), in_project("rc")]
import rcdec, rccmp, glob
NEW = ("asgtop", "parmweb", "sel2", "splitcall", "callinline", "accum", "boolvar", "retelem", "xrepeat", "asglate")
a = sys.argv[1]
fl = "/O2 /GS- /MD /EHsc /GR"
for p in glob.glob(in_project("runs/rcbench_*_v14b.jsonl")):
    for l in open(p):
        r = json.loads(l)
        if r["addr"] == a:
            fl = r.get("flags") or fl
fl = fl.split()
va, size = int(a, 16), rcdec._kit_size(a)


def rows(opts):
    t, d = rcdec.decompile(a, opts)
    r = rccmp.compile_and_compare(t, fl, va, size)
    return (r["rows"] if r["ok"] else "ERR " + r["err"][-300:].replace("\n", " ")), t, d


base = {}
if "--base" in sys.argv:
    base = json.loads(sys.argv[sys.argv.index("--base") + 1])
    base["flip"] = [tuple(f) for f in base.get("flip", [])]
r0, t0, d0 = rows(base)
print("base", r0)
if "--flip" in sys.argv:
    fs = [tuple([x.split(":")[0], int(x.split(":")[1])]) for x in sys.argv[sys.argv.index("--flip") + 1].split(",")]
    o = dict(base); o["flip"] = list(base.get("flip", [])) + fs
    r, t, d = rows(o)
    print("flip", fs, r)
    if "--text" in sys.argv:
        print(t)
    sys.exit()
for key in d0.sites:
    if key[0] in NEW:
        o = dict(base); o["flip"] = list(base.get("flip", [])) + [key]
        r, t, d = rows(o)
        print(key, r)
