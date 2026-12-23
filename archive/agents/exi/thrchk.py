"""thrchk.py: startax functions with known ways: which does the default mark change, and is that right?"""
import sys as _s, pathlib as _p; _R = _p.Path(__file__).resolve().parents[3]; _s.path[:0] = [str(_R / "rc"), str(_R / "scripts")]; from rcpath import in_project; _here = str(_R / "scripts")  # noqa: E401,E402,E702
import sys, json, collections
from concurrent.futures import ProcessPoolExecutor
def f(a):
    import rcread
    try: return a, rcread.start(a, {}) != rcread.start(a, {"thr": "0"})
    except Exception as e: return a, repr(e)[:60]
if __name__ == "__main__":
    R = {r[0][0]: r[0][2] for r in json.load(open(in_project("runs/low/exi_thr.json")))}
    C = collections.defaultdict(list)
    with ProcessPoolExecutor(2) as ex:
        for a, c in ex.map(f, list(R), chunksize=8):
            y, x = R[a][""], R[a]["thr=1"]
            C[str(c), "?" if None in (x, y) else "unthread" if y < x else "own" if x < y else "same"].append(a)
    for k in sorted(C): print(k, len(C[k]), C[k][:12])
