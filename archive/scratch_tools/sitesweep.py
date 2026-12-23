"""no-compile sweep of a site kind: python sitesweep.py KIND [samples]; for every bench function: sites of KIND in the
canonical reading, and per site the goto count / return count / exception with the site flipped (multi and merged)"""
from rcpath import in_project  # noqa: E402
import sys, json, re, collections
import rcdec
R = in_project("runs/")
kind = sys.argv[1]
samples = sys.argv[2:] or ["g41a", "g41b", "g41c", "g41d", "g41e", "11", "23"]
tot = collections.Counter()
for s in samples:
    for l in open(R + "rcbench_%s_v12.jsonl" % s, encoding="utf-8"):
        r = json.loads(l)
        a = r["addr"]
        try:
            t0, d0 = rcdec.decompile(a, {})
        except Exception as e:
            continue
        ks = [k for k in d0.sites if k[0] == kind]
        if not ks:
            continue
        tot["functions"] += 1
        g0 = len(re.findall(r"\bgoto\b", t0))
        for k in ks:
            tot["sites"] += 1
            out = []
            for o in ({}, {"returns": "merged"}):
                o = dict(o)
                o["flip"] = [k]
                try:
                    t, d = rcdec.decompile(a, o)
                    out.append("g%d" % len(re.findall(r"\bgoto\b", t)))
                    tot["ok"] += 1
                except rcdec.Unsupported as e:
                    out.append("U:" + str(e)[:40])
                    tot["unsupported"] += 1
                except Exception as e:
                    out.append("EXC:%s %s" % (type(e).__name__, str(e)[:60]))
                    tot["exc"] += 1
            print(s, a, r["size"], "best", r.get("best_rows"), "canon goto", g0, k, " | ".join(out))
print(dict(tot))
