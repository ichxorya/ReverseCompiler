import sys as _s, pathlib as _p; _R = _p.Path(__file__).resolve().parents[3]; _s.path[:0] = [str(_R / "rc"), str(_R / "scripts")]; from rcpath import in_project; _here = str(_R / "scripts")  # noqa: E401,E402,E702
import sys
import rclow
for a in sys.argv[1:]:
    if a[0] != "0": print("=====", a); continue
    I = rclow.Lift(a, {}).ins; P = []
    for i, x in enumerate(I):
        if x.mn == "mov" and x.ops[0].k == "m" and x.ops[1].k == "r" and i and I[i-1].mn == "mov" and I[i-1].ops[0].k == "r" and I[i-1].ops[0].reg == x.ops[1].reg and I[i-1].ops[1].k == "m": P.append(i - 1)
    for p, q in zip(P, P[1:]):
        if q == p + 2 and I[p].ops[0].reg == "rcx" and I[q].ops[0].reg == "rax":
            c = max([j for j in range(q) if I[j].mn == "call"] or [-99]); s = max([j for j in range(q) if I[j].mn == "mov" and len(I[j].ops) == 2 and I[j].ops[1].k == "r" and I[j].ops[1].reg == "rax" and I[j].ops[0].k == "r"] or [-99])
            j = [k for k in range(c + 1, q) if I[k].mn[0] == "j"]
            print(a, "first rcx", next(z for z in P if I[z].ops[0].reg == "rcx" and z > c) - c, "last rcx", p - c, "first rax", q - c, "from copy", q - s, "jumps", len(j), "ins", " ".join(I[k].mn for k in range(c + 1, q)))
