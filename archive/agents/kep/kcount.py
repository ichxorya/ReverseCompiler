"""kcount.py: the functions whose search chain used keep / address: exact at the first text with this topic's rules and without"""
import sys as _s, pathlib as _p; _R = _p.Path(__file__).resolve().parents[3]; _s.path[:0] = [str(_R / "rc"), str(_R / "scripts")]; from rcpath import in_project; _here = str(_R / "scripts")  # noqa: E401,E402,E702
import sys, subprocess, re
import rcread, rcbatch, rctruth
OFF = {k: "0" for k in "van late over iv unf inc wide mset csel".split()}
for K in ("keep", "address"):
    A = re.findall(r"^(0x\w+) \d+ low", subprocess.run([sys.executable, "run/kindex.py", K, "500"], capture_output=True, text=True, encoding="utf-8").stdout, re.M)
    w, o, L = 0, 0, []
    for a in A:
        T = {}
        for k, q in ((1, {}), (0, OFF)):
            try: T[k] = rcread.start(a, q)
            except Exception: pass
        R = rcbatch.run([(k, t, int(a, 16), rctruth.size_of(a)) for k, t in T.items()], list(rcread.L0_flags(a)[0]))
        d = [rcread.dist(R[k]) if k in R else None for k in (1, 0)]
        w += d[0] == 0; o += d[1] == 0; L.append((a, d))
    print(K, len(A), "exact with", w, "without", o); print("  ", [x for x in L if x[1][0]])
