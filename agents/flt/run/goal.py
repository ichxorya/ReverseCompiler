"""goal.py ADDR[=FILE.jsonl] ..: the optimizer's result list (GlobalOptimize:leave) of the true source against that of the reader's best text,
canonical names, as a diff: what the reader's text says differently, free of spelling"""
import os as _o, sys as _s; _s.path.insert(0, _o.path.join(_o.path.dirname(_o.path.dirname(_o.path.abspath(__file__))), _o.environ.get("RC_CODE", "rc"))); from rcpath import in_project; _here = _o.path.dirname(_o.path.abspath(__file__))  # noqa: E401,E402,E702
import sys, json, difflib, re
import rcil0, rcprint, rcfix
def best(addr, tags):
    for t in tags:
        for l in open(t, encoding="utf-8"):
            if addr in l[:60]:
                r = json.loads(l)
                if r["addr"] == addr and r.get("text"): return r
    return None
def lists(addr, text, flags, point="GlobalOptimize:leave"):
    c = rcil0.capture(text, flags, point=point); G = c["funcs"].get("rt_fn") or next((v for k, v in c["funcs"].items() if "rt_fn" in str(k)), None)
    if G is None: return ["no list: " + str(c["out"])[-300:]]
    return rcprint.Canon(G).lines
def main(a):
    tags = [x for x in a if x.endswith(".jsonl")]; A = [x for x in a if not x.endswith(".jsonl")]
    for ad in A:
        d = rcfix.truth(ad, "opt")
        r = best(ad, tags)
        print("=====", ad, r and r.get("size"), "rows", r and r.get("best_rows", r.get("rows")), "flags", r and r.get("flags"))
        if not d or not d["F"] or not r: print("   no truth list" if not d or not d["F"] else "   no text"); continue
        fl = r["flags"] if isinstance(r["flags"], list) else r["flags"].split()
        T = rcprint.Canon(d["F"]).lines; O = lists(ad, r["text"], fl)
        n = 0
        for x in difflib.unified_diff(T, O, lineterm="", n=1):
            if x[:3] in ("---", "+++"): continue
            print("  ", x[:170]); n += 1
            if n > 60: print("   ..."); break
        print("   lines", len(T), len(O))
main(sys.argv[1:])
