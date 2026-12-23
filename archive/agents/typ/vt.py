"""vt.py FILE ADDR ..: the text a vocabulary walk ended with (stored), lines left, and the flat text of the true list"""
import sys as _s, pathlib as _p; _R = _p.Path(__file__).resolve().parents[3]; _s.path[:0] = [str(_R / "rc"), str(_R / "scripts")]; from rcpath import in_project; _here = str(_R / "scripts")  # noqa: E401,E402,E702
import sys, json
import rcfix
R = {r["addr"]: r for r in map(json.loads, open(in_project("runs/low/%s.jsonl") % sys.argv[1])) if "want" in r}
for a in sys.argv[2:]:
    r = R[a]; t = r["text"]; print("=====", a, "rows", r["rows"], r["how"]); print("\n".join(x for x in t[t.index("rt_fn(") - 20:].split("\n") if not x.startswith("    ") or " = " in x))
    for x in r["want"]: print("   want", x[:180])
    for x in r["have"]: print("   have", x[:180])
    T = rcfix.trip(a, "opt")
    if T and T.get("text"): t = T["text"]; print("---- true, code equal", T.get("code")); print("\n".join(x for x in t[t.index("rt_fn(") - 20:].split("\n") if not x.startswith("    ") or " = " in x or "return" in x or "if" in x))
