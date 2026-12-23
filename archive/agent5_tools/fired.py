"""which agent-5 rules fire canonically on each benchmark function (no compiles), and the v14c -> NEW effect
python fired.py NEW"""
from rcpath import in_project  # noqa: E402
import sys, json, collections
import rcdec
R = in_project("runs/")
NEW = sys.argv[1]
SAMPLES = ["g41a", "g41b", "g41c", "g41d", "g41e", "11", "23", "m41a", "m41b", "t41c", "t41d", "t41e"]
KINDS = ("addneg", "ldorder", "selelse", "lostcopy", "asgjoin", "retvoid", "retfloat")
stat = collections.defaultdict(lambda: collections.Counter())
out = open(R + "fired_%s.jsonl" % NEW, "w")
for s in SAMPLES:
    a = {json.loads(l)["addr"]: json.loads(l) for l in open(R + "rcbench_%s_v14c.jsonl" % s) if l.strip()}
    b = {json.loads(l)["addr"]: json.loads(l) for l in open(R + "rcbench_%s_%s.jsonl" % (s, NEW)) if l.strip()}
    for addr, rb in b.items():
        ra = a.get(addr, {})
        if rb.get("status") != "ok" or ra.get("status") != "ok":
            continue
        try:
            t, d = rcdec.decompile(addr, {})
        except Exception:
            continue
        f = set(k[0] for k in d.sites if k[0] in KINDS)
        if "retfloat" in f or any("xmm0 transfer" in n for n in d.notes):
            f.discard("retfloat")
            if any("xmm0 transfer" in n for n in d.notes):
                f.add("retfloat(canon)")
            else:
                f.add("retfloat(site)")
        if any(v.op == "div" and v.ins is not None and d.fn.ins[v.ins].mn == "sar" for v in d.live.values()):
            f.add("pow2div")
        e0, e1 = ra.get("best_rows") == 0, rb.get("best_rows") == 0
        eff = "gained" if e1 and not e0 else "lost" if e0 and not e1 else "better" if rb["best_rows"] < ra["best_rows"] \
            else "worse" if rb["best_rows"] > ra["best_rows"] else "same"
        lab = rb.get("best_label") or ""
        for k in f:
            stat[k][eff] += 1
            if k.split("(")[0] in lab:
                stat[k]["in best label"] += 1
        out.write(json.dumps({"s": s, "addr": addr, "fired": sorted(f), "eff": eff, "label": lab}) + "\n")
for k in sorted(stat):
    print("%-16s %s" % (k, dict(stat[k])))
