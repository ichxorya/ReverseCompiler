"""few.py OUT SECS ADDR ..: the whole reader on a few functions one after another in ONE process (for looking, no lock); rows against typ_b0"""
import sys as _s, pathlib as _p; _R = _p.Path(__file__).resolve().parents[3]; _s.path[:0] = [str(_R / "rc"), str(_R / "scripts")]; from rcpath import in_project; _here = str(_R / "scripts")  # noqa: E401,E402,E702
import sys, json, time, os
sys.path.insert(0, in_project("rc/rc0"))
import rcread
B = {}
for n in ("typ_b0",):
    p = in_project("runs/low/%s.jsonl") % n
    if os.path.exists(p): B.update({r["addr"]: r for r in map(json.loads, open(p, encoding="utf-8"))})
with open(in_project("runs/low/%s.jsonl") % sys.argv[1], "a", encoding="utf-8", newline="\n") as f:
    for a in sys.argv[3:]:
        t0 = time.time()
        r = rcread.one((a, {"secs": float(sys.argv[2]), "tops": 2}))
        f.write(json.dumps(r) + "\n"); f.flush()
        print(a, r.get("size"), "first", r.get("low"), "rows", r.get("rows"), "before", B.get(a, {}).get("rows"), "%.0f s" % (time.time() - t0), json.dumps(r.get("how"))[:200], str(r.get("log"))[-300:], flush=True)
