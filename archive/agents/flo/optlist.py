"""optlist.py LIST.json MAX OPT,OPT..: like opttest.py, but over a given list (functions picked by a pattern of their instructions)"""
import sys as _s, pathlib as _p; _R = _p.Path(__file__).resolve().parents[3]; _s.path[:0] = [str(_R / "rc"), str(_R / "scripts")]; from rcpath import in_project; _here = str(_R / "scripts")  # noqa: E401,E402,E702
import sys, json, time
from concurrent.futures import ProcessPoolExecutor
import opttest
if __name__ == "__main__":
    A = json.load(open(sys.argv[1]))[:int(sys.argv[2])]
    if len(A) > 100: import heavy; heavy.turn()
    S = {(int(f["address"], 16) if isinstance(f["address"], str) else f["address"]): f["size"] for f in json.load(open(in_project("local/f4check/function_index.json")))["functions"]}
    t0 = time.time()
    with ProcessPoolExecutor(2) as ex: R = [r for q in ex.map(opttest.f, [(int(a, 16), S[int(a, 16)]) for a in A], chunksize=6) for r in q]
    print(len(A), "functions, %d s" % (time.time() - t0))
    for k in sys.argv[3].split(","):
        Q = [r for r in R if r[0] == k]
        print("%-8s changed %d  exact with %d without %d  fewer %d more %d" % (k, len(Q), sum(r[3] == 0 for r in Q), sum(r[4] == 0 for r in Q), sum(r[3] < r[4] for r in Q), sum(r[3] > r[4] for r in Q)))
        print("   lost", [r[1:] for r in Q if r[4] == 0 and r[3]]); print("   more", [r[1:] for r in Q if r[3] > r[4]]); print("   fewer", [r[1:] for r in Q if r[3] < r[4]])
