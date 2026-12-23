"""run the reader on a list of functions and compare with stored runs: grp.py OUT SECS OLDTAG[,OLDTAG] ADDR.."""
import os as _o, sys as _s; _s.path.insert(0, _o.path.join(_o.path.dirname(_o.path.dirname(_o.path.abspath(__file__))), _o.environ.get("RC_CODE", "rc"))); from rcpath import in_project; _here = _o.path.dirname(_o.path.abspath(__file__))  # noqa: E401,E402,E702
import sys, json, time
import rcread
from concurrent.futures import ProcessPoolExecutor
P = in_project("runs/low/")
def main():
    out, secs, tags, A = sys.argv[1], float(sys.argv[2]), sys.argv[3].split(","), sys.argv[4:]
    if A[0].startswith("@"): A = json.load(open(P + A[0][1:]))
    O = {}
    for t in [x for x in tags if x != '-']:
        for l in open(P + t + ".jsonl"):
            r = json.loads(l); O[r["addr"]] = r
    n = [0, 0, 0, 0]
    with open(P + out + ".jsonl", "w") as f, ProcessPoolExecutor(2) as ex:
        for r in ex.map(rcread.one, [(a, {"secs": secs, "tops": 2}) for a in A]):
            f.write(json.dumps(r) + "\n"); f.flush()
            o = O.get(r["addr"], {})
            x, y = o.get("rows"), r.get("rows")
            n[0] += x == 0; n[1] += y == 0
            if x is not None and y is not None: n[2] += y < x; n[3] += y > x
            print(r["addr"], r.get("size"), "old", x, "new", y, "s", r.get("sec"), "n", r.get("n"), r.get("bug") or r.get("unsup") or r.get("err") or "", flush=True)
    print("exact old %d new %d, fewer rows %d, more rows %d" % tuple(n))
if __name__ == "__main__":
    import heavy; heavy.turn()                                # one heavy run at a time over all copies
    main()
