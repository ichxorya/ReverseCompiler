"""leftof.py FILE.jsonl ADDR.. | @LIST.json: every line left over per function (want / have), with rows and the way there"""
import sys as _s, pathlib as _p; _R = _p.Path(__file__).resolve().parents[3]; _s.path[:0] = [str(_R / "rc"), str(_R / "scripts")]; from rcpath import in_project; _here = str(_R / "scripts")  # noqa: E401,E402,E702
import json, sys
A = [x for x in sys.argv[2:] if x[0] != "@"]
for x in sys.argv[2:]:
    if x[0] == "@":
        A += json.load(open(x[1:]))
R = {}
for l in open(sys.argv[1], encoding="utf-8"):
    r = json.loads(l); R[r["addr"]] = r
for a in A or R:
    r = R.get(a)
    if not r or "err" in r:
        print("==", a, (r or {}).get("err")); continue
    print("== %s %d B  first %s last %s rows %s  how: %s" % (a, r["size"], tuple(r["first"]), tuple(r["last"]), r["rows"], "; ".join(r["how"])[:300]))
    for x in r["want"]:
        print("     want", x[:170])
    for x in r["have"]:
        print("     have", x[:170])
