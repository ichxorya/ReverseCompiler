"""run the reader on functions and print the bodies and differing rows of those that stay inexact: left.py OUT SECS ADDR.."""
import os as _o, sys as _s; _s.path.insert(0, _o.path.join(_o.path.dirname(_o.path.dirname(_o.path.abspath(__file__))), _o.environ.get("RC_CODE", "rc"))); from rcpath import in_project; _here = _o.path.dirname(_o.path.abspath(__file__))  # noqa: E401,E402,E702
import sys, json
import rcread, rcbatch, rccmp
from concurrent.futures import ProcessPoolExecutor
P = in_project("runs/low/")
def body(t):
    L = t.split("\n"); i = next(k for k, x in enumerate(L) if " rt_fn(" in x and not x.endswith(";"))
    return [x.strip() for x in L[i:] if x.strip() and not x.strip() in ("{", "}")or x.strip() in ("}",)]
def main():
    out, secs, A = sys.argv[1], float(sys.argv[2]), sys.argv[3:]
    n = 0
    with open(P + out + ".jsonl", "w") as f, ProcessPoolExecutor(2) as ex:
        for r in ex.map(rcread.one, [(a, {"secs": secs, "tops": 2}) for a in A]):
            f.write(json.dumps(r) + "\n"); f.flush()
            if r.get("rows") == 0: n += 1; print("== exact", r["addr"], r.get("size")); continue
            print("=====", r["addr"], r.get("size"), "rows", r.get("rows"), r.get("how"), r.get("bug") or r.get("unsup") or r.get("err") or "", json.dumps(r.get("log"))[:200])
            if not r.get("text"): continue
            print("   " + " ".join(x[:150] for x in body(r["text"]))[:1100])
            x = rcbatch.run([(0, r["text"], int(r["addr"], 16), r["size"])], r["flags"])[0]
            G = [str(z) for z in x.get("G") or []]
            for d in (x.get("diff") or [])[:9]:
                print("  game", " | ".join(str(z)[10:] for z in d[1])[:200]); print("  ours", " | ".join(str(z)[10:] for z in d[2])[:200])
    print("exact", n, "of", len(A))
if __name__ == "__main__":
    import heavy; heavy.turn()                                # one heavy run at a time over all copies
    main()
