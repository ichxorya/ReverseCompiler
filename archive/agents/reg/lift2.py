import sys as _s, pathlib as _p; _R = _p.Path(__file__).resolve().parents[3]; _s.path[:0] = [str(_R / "rc"), str(_R / "scripts")]; from rcpath import in_project; _here = str(_R / "scripts")  # noqa: E401,E402,E702
import sys, json, random, time
import rclow, rcread
R0 = json.load(open(in_project("runs/low/reg_c0.json")))
L = [r[0] for r in R0 if not r[2].startswith(("-", "order of", "no reg"))]; random.Random(11).shuffle(L); L = L[:64]
S = {"0": [0, 0, 0], "1": [0, 0, 0]}; W = [0, 0]
for a in L:
    d = {}
    for m in "01":
        rcread.ROOTS = rcread.AXIS = m; rclow.OFF = ("rank", "stay", "keep", "early", "zero") if m == "0" else ()
        t = time.time()
        try: d[m] = rcread.lifted(a)[0][0][0]
        except Exception as e: d[m] = 1 << 20; print(a, m, e)
        S[m][0] += d[m] == 0; S[m][1] += d[m] if d[m] < 1 << 20 else 0; S[m][2] += time.time() - t
    W[0] += d["1"] < d["0"]; W[1] += d["1"] > d["0"]
    if d["1"] > d["0"]: print("more", a, d)
print(len(L), "exact, rows, seconds", S, "fewer / more", W)
