"""opttest.py N SEED OPT,OPT..: random functions whose first text a rule (switched off with OPT=0) changes: rows with / without"""
import sys as _s, pathlib as _p; _R = _p.Path(__file__).resolve().parents[3]; _s.path[:0] = [str(_R / "rc"), str(_R / "scripts")]; from rcpath import in_project; _here = str(_R / "scripts")  # noqa: E401,E402,E702
import sys, json, random, time
from concurrent.futures import ProcessPoolExecutor
def f(h):
    import rclow, rcread, rcbatch
    va, size = h; a = hex(va); out = []
    def t(o):
        try: return rcread.start(a, o)
        except Exception as e: return None
    T = {"": t({})}
    for k in OPT: T[k] = t({k: "0"}) if k != "all" else t({q: "0" for q in OPT if q != "all"})
    J = {x for k, x in T.items() if k and x != T[""] and x} | ({T[""]} if T[""] else set())
    if len(J) < 2: return []
    try: X = rcbatch.run([(x, x, va, size) for x in J], list(rcread.L0_flags(a)[0]))
    except Exception: return []
    d = lambda x: rcread.dist(X[x]) if x else 1 << 20
    return [(k, a, size, d(T[""]), d(T[k])) for k in OPT if T[k] != T[""]]
OPT = sys.argv[3].split(",") if len(sys.argv) > 3 else []
if __name__ == "__main__":
    import heavy; heavy.turn()                                # one heavy run at a time over all copies
    t0 = time.time()
    F = json.load(open(in_project("local/f4check/function_index.json")))["functions"]
    F = [(int(f["address"], 16) if isinstance(f["address"], str) else f["address"], f["size"]) for f in F]
    F = [f for f in F if 24 <= f[1] <= 900]; random.Random(int(sys.argv[2])).shuffle(F); F = F[:int(sys.argv[1])]
    with ProcessPoolExecutor(2) as ex: R = [r for q in ex.map(f, F, chunksize=20) for r in q]
    print(len(F), "functions, %d s" % (time.time() - t0))
    json.dump(R, open(in_project("runs/low/%s_opttest.json") % __file__.replace("\\", "/").split("/")[-3], "w"))
    for k in OPT:
        Q = [r for r in R if r[0] == k]
        print("%-8s changed %d  exact with %d without %d  fewer %d more %d" % (k, len(Q), sum(r[3] == 0 for r in Q), sum(r[4] == 0 for r in Q), sum(r[3] < r[4] for r in Q), sum(r[3] > r[4] for r in Q)))
        print("   lost", [r[1:] for r in Q if r[4] == 0 and r[3]][:10]); print("   more", [r[1:] for r in Q if r[3] > r[4]][:14])
