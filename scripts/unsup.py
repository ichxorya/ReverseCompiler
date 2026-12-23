"""unsup.py N MIN MAX SEED: random game functions of a size range -> text or the reason why there is none (no compile)"""
import os as _o, sys as _s; _s.path.insert(0, _o.path.join(_o.path.dirname(_o.path.dirname(_o.path.abspath(__file__))), _o.environ.get("RC_CODE", "rc"))); from rcpath import in_project; _here = _o.path.dirname(_o.path.abspath(__file__))  # noqa: E401,E402,E702
import sys, json, random, collections, time
import rclow, rctruth
from concurrent.futures import ProcessPoolExecutor
P = in_project("runs/low/")
def job(a):
    t = time.time()
    try:
        rclow.text(a, {}); return a, "", time.time() - t
    except Exception as e: return a, "%s: %s" % (type(e).__name__, str(e)[:70]), time.time() - t
if __name__ == "__main__":
    n, lo, hi, seed = map(int, sys.argv[1:5])
    D = json.load(open(in_project("local/f4check/function_index.json")))["functions"]
    H = set()
    import glob
    for f in glob.glob(in_project("runs/*h97*")) + glob.glob(in_project("runs/*v42*")):
        try:
            for l in open(f, encoding="utf-8", errors="ignore"):
                import re
                H.update(re.findall(r"0x14[0-9a-f]{7}", l[:200]))
        except Exception: pass
    W = sorted(d["address"] if isinstance(d["address"], str) else hex(d["address"]) for d in D if lo <= d["size"] < hi and d.get("kind") != "thunk")
    W = [a for a in W if a not in H]; random.seed(seed); W = random.sample(W, n)
    with ProcessPoolExecutor(2) as ex: R = list(ex.map(job, W, chunksize=8))
    C = collections.Counter(re.sub(r"0x[0-9a-f]+|\d+", "#", r) for _a, r, _t in R if r)
    print(n, "functions, no text", sum(C.values()), "%.1f %%" % (100 * sum(C.values()) / n), "median s", sorted(t for _a, _r, t in R)[n // 2])
    ex_ = {}
    for a, r, _t in R:
        if r: ex_.setdefault(re.sub(r"0x[0-9a-f]+|\d+", "#", r), []).append(a)
    for k, c in C.most_common(40): print("%4d %-80s %s" % (c, k, " ".join(ex_[k][:3])))
    json.dump([(a, r) for a, r, _t in R], open(P + "unsup_%d_%d_%d.json" % (lo, hi, seed), "w"))
