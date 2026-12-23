"""python rrcopy.py ADDR FILE: register-to-register moves in the game's bytes and in FILE's compile (whole function)"""
from rcpath import in_project  # noqa: E402
import sys, json, glob, re
sys.path[:0] = [in_project("rc"), in_project("rc")]
import rcdec, rccmp
a, f = sys.argv[1], sys.argv[2]
fl = "/O2 /GS- /MD /EHsc /GR"
for p in glob.glob(in_project("runs/rcbench_*_v14c.jsonl")):
    for l in open(p):
        r = json.loads(l)
        if r["addr"] == a and r.get("flags"):
            fl = r["flags"]
r = rccmp.compile_and_compare(open(f, encoding="utf-8").read(), fl.split(), int(a, 16), rcdec._kit_size(a))
REG = r"(r[0-9a-z]+d?|e[a-z]{2}|xmm\d+)"
def rr(ins):
    out = []
    for x in ins:
        t = (getattr(x, "text", None) or "%s %s" % (getattr(x, "mn", ""), getattr(x, "ops", ""))).lower()
        if re.match(r"^(mov|movaps|movss|movsd)\s+%s,\s*%s$" % (REG, REG), t.strip()):
            out.append(t.strip())
    return out
g, o = rr(r["G"]) if "G" in r else [], rr(r["O"]) if "O" in r else []
print(f.split("/")[-1], "rows", r["rows"], "| game reg-reg moves", len(g), "| ours", len(o))
