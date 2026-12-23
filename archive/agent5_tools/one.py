import sys, json, time
import rcbench
for a in sys.argv[1:]:
    t0 = time.time()
    r = rcbench.one(a, 40)
    print(a, r.get("status"), "first", r.get("first_rows"), "best", r.get("best_rows"), r.get("best_label"), "tried", r.get("tried"), "%.0fs" % (time.time() - t0), flush=True)
