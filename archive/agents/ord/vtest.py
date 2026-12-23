import sys as _s, pathlib as _p; _R = _p.Path(__file__).resolve().parents[3]; _s.path[:0] = [str(_R / "rc"), str(_R / "scripts")]; from rcpath import in_project; _here = str(_R / "scripts")  # noqa: E401,E402,E702
import sys, re
sys.path[:0] = [in_project("rc")]
import rcread, rctruth, rcbatch, rcord
for a in sys.argv[1:]:
    va = int(a, 16); t = rcread.start(a, {}); t = t[0] if isinstance(t, tuple) else (t.text() if hasattr(t, "text") else t)
    fl = list(rcread.L0_flags(a)[0]); size = rctruth.size_of(a)
    V = {"as is": t}
    V["volatile stores"] = re.sub(r"(?m)^(\s*)\*\((\w+)\*\)(\(s8\)[av]\d+|\(\(s8\)[av]\d+ \+ \d+i64\)) = ", r"\1*(volatile \2*)\3 = ", t)
    i = t.index("rt_fn("); b = t.index("{", i)
    V["locals for params"] = re.sub(r"\ba(\d)\b", r"w\1", t[b + 1:]); n = sorted(set(re.findall(r"\bw(\d)\b", V["locals for params"])))
    V["locals for params"] = t[:b + 1] + "\n" + "".join("    P w%s = (P)a%s;\n" % (k, k) for k in n) + V["locals for params"]
    R = rcbatch.run([(k, x, va, size) for k, x in V.items()], fl)
    print(a, {k: (rcread.dist(r) if r.get("ok") else r.get("err", "")[:80]) for k, r in R.items()})
    r = R["volatile stores"]
    if r.get("ok"): print("  G", " | ".join(rcord.txt(x) for x in r["G"][:14])); print("  O", " | ".join(rcord.txt(x) for x in r["O"][:14]))
