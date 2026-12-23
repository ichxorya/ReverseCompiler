"""oneall LIST.json OUT SECS [PROCS]: the whole reader on a list of addresses, results to runs/low/OUT.jsonl"""
import os as _o, sys as _s; _s.path.insert(0, _o.path.join(_o.path.dirname(_o.path.dirname(_o.path.abspath(__file__))), _o.environ.get("RC_CODE", "rc"))); from rcpath import in_project; _here = _o.path.dirname(_o.path.abspath(__file__))  # noqa: E401,E402,E702
import sys, json, time, os
from pathlib import Path
R = Path(__file__).resolve().parents[1] / "rc"
import rcread


def main():
    import heavy
    from concurrent.futures import ProcessPoolExecutor
    A = json.load(open(sys.argv[1])); out = in_project("runs/low/%s.jsonl") % sys.argv[2]; o = {"secs": float(sys.argv[3]), "tops": 2}
    done = {}
    if os.path.exists(out):
        done = {r["addr"]: r for r in map(json.loads, open(out, encoding="utf-8"))}
    todo = [a for a in A if a not in done]
    heavy.turn()
    t0 = time.time()
    with ProcessPoolExecutor(int(sys.argv[4]) if len(sys.argv) > 4 else 2) as ex, open(out, "a", encoding="utf-8", newline="\n") as f:
        for n, r in enumerate(ex.map(rcread.one, [(a, o) for a in todo], chunksize=1)):
            done[r["addr"]] = r
            f.write(json.dumps(r) + "\n"); f.flush()
            if n % 60 == 59:
                print("%d of %d, %d exact, %.0f s" % (n + 1, len(todo), sum(x.get("rows") == 0 for x in done.values()), time.time() - t0), flush=True)
    D = [done[a] for a in A]
    print("%d functions, exact %d, first text exact %d, no text %d, %.0f s" % (len(D), sum(x.get("rows") == 0 for x in D), sum(x.get("low") == 0 for x in D),
          sum("rows" not in x for x in D), time.time() - t0))


if __name__ == "__main__":
    main()
