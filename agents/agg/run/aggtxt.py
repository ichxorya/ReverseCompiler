"""aggtxt.py [SRC=first5.json] : first texts of all functions of the sample -> runs/low/agg_texts.jsonl (addr, size, rows, text); two processes, one heavy turn"""
import os as _o, sys as _s; _s.path.insert(0, _o.path.join(_o.path.dirname(_o.path.dirname(_o.path.abspath(__file__))), _o.environ.get("RC_CODE", "rc"))); from rcpath import in_project; _here = _o.path.dirname(_o.path.abspath(__file__))  # noqa: E401,E402,E702
import sys, json, time
from pathlib import Path
import rcread
def one(r):
    try: return [r[0], r[1], r[2], rcread.start(r[0])]
    except Exception as e: return [r[0], r[1], r[2], None]
def main():
    import heavy
    from concurrent.futures import ProcessPoolExecutor
    R = [r[:3] for r in json.load(open(in_project("runs/low/first5.json"))) if r[2] is not None]
    if len(sys.argv) > 1 and sys.argv[1] == "miss": R = [r for r in R if r[2] > 0]
    heavy.turn(); t0 = time.time()
    with ProcessPoolExecutor(2) as ex, open(in_project("runs/low/agg_texts.jsonl"), "w", encoding="utf-8", newline="\n") as f:
        for r in ex.map(one, R, chunksize=40): f.write(json.dumps(r) + "\n")
    print(len(R), "texts, %.0f s" % (time.time() - t0))
if __name__ == "__main__": main()
