"""gamecheck.py N OUT: the first N functions of the reference sample (first2: seed 31) read by this copy, rows against first2.json"""
import sys as _s, pathlib as _p; _R = _p.Path(__file__).resolve().parents[3]; _s.path[:0] = [str(_R / "rc"), str(_R / "scripts")]; from rcpath import in_project; _here = str(_R / "scripts")  # noqa: E401,E402,E702
import sys, json, runpy
from first import f
from concurrent.futures import ProcessPoolExecutor
if __name__ == "__main__":
    import heavy
    if int(sys.argv[1]) > 100: heavy.turn()
    O = json.load(open(in_project("runs/low/first2.json")))
    O = {r[0]: r for r in O}; F = [(int(a, 16), O[a][1]) for a in sorted(O)][::max(1, len(O) // int(sys.argv[1]))][:int(sys.argv[1])]
    C = [F[i:i + 40] for i in range(0, len(F), 40)]
    with ProcessPoolExecutor(2) as ex: R = [r for c in ex.map(f, C) for r in c]
    json.dump(R, open(in_project("runs/low/%s.json") % sys.argv[2], "w"))
    X = [(r[0], O[r[0]][2], r[2], r[3]) for r in R if O[r[0]][2] != r[2]]
    print(len(R), "functions, rows different from first2:", len(X), X[:20]); print("exact", sum(r[2] == 0 for r in R), "was", sum(O[r[0]][2] == 0 for r in R))
