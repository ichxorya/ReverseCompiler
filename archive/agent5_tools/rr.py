"""rows of reader readings: python rr.py ADDR 'json opts' ...  (flags = census meta flags)"""
from rcpath import in_project  # noqa: E402
import sys, json
import rcdec, rctruth
a = sys.argv[1]
fl = json.load(open(in_project("runs/census/%s/meta.json") % a))["flags"].split()
for o in sys.argv[2:]:
    opts = json.loads(o)
    if opts.get("flip"):
        opts["flip"] = [tuple(f) for f in opts["flip"]]
    try:
        t = rcdec.decompile(a, opts)[0]
    except Exception as e:
        print(o, "DECOMPILE ERR", e); continue
    b = rctruth.build(a, t, fl)
    print(o, "rows", b.get("rows"), "" if b["ok"] else b["err"][-200:])
    if "--save" in sys.argv[-1:]:
        pass
