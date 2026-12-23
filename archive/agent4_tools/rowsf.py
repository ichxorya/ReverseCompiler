"""python rowsf.py ADDR FILE [FILE..] [--side]: rows of text files under the v14b record's flag set"""
from rcpath import in_project  # noqa: E402
import sys, json, glob
sys.path[:0] = [in_project("rc"), in_project("rc")]
import rcdec, rccmp
a = sys.argv[1]
fl = "/O2 /GS- /MD /EHsc /GR"
for p in glob.glob(in_project("runs/rcbench_*_v14b.jsonl")) + glob.glob(in_project("runs/rcbench_m41*.jsonl")):
    for l in open(p):
        r = json.loads(l)
        if r["addr"] == a and r.get("flags"):
            fl = r["flags"]
for f in [x for x in sys.argv[2:] if not x.startswith("--")]:
    r = rccmp.compile_and_compare(open(f, encoding="utf-8").read(), fl.split(), int(a, 16), rcdec._kit_size(a))
    print(f.split("/")[-1], r["rows"] if r["ok"] else "ERR " + r["err"][-300:])
    if "--side" in sys.argv and r["ok"]:
        print(rccmp.show(r, 60))
