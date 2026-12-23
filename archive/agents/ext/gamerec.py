"""gamerec.py OUT: how many of the measured game functions have a debug record, and the exact share with / without"""
import sys as _s, pathlib as _p; _R = _p.Path(__file__).resolve().parents[3]; _s.path[:0] = [str(_R / "rc"), str(_R / "scripts")]; from rcpath import in_project; _here = str(_R / "scripts")  # noqa: E401,E402,E702
import sys, json, collections
import pdbfull, devcalls
R = json.load(open(in_project("runs/low/%s.json") % sys.argv[1]))
C = collections.defaultdict(lambda: [0, 0])
for a, size, n, err, d in R:
    s = pdbfull.get(a) or {}
    b = next((h for h in (32, 60, 120, 300, 901) if size < h), 901)
    k = "no record" if not s else s.get("tier") if s.get("size") == size else "size differs"
    for q in (b, 0): C[k, q][0] += 1; C[k, q][1] += n == 0
for k in sorted(C, key=str): print(k, C[k][0], "exact %.1f" % (100 * C[k][1] / C[k][0]))
