"""sbt.py FILE ADDR OLD NEW [OLD NEW ..]: a stored text with replacements: rows"""
import sys as _s, pathlib as _p; _R = _p.Path(__file__).resolve().parents[3]; _s.path[:0] = [str(_R / "rc"), str(_R / "scripts")]; from rcpath import in_project; _here = str(_R / "scripts")  # noqa: E401,E402,E702
import sys, json
import rcread, rcbatch, rctruth
R = {}
for r in map(json.loads, open(in_project("runs/low/%s.jsonl") % sys.argv[1], encoding="utf-8")): R[r["addr"]] = r
a = sys.argv[2]; t = R[a]["text"]
for o, n in zip(sys.argv[3::2], sys.argv[4::2]):
    print(t.count(o), "x", o); t = t.replace(o, n)
r = rcbatch.run([(0, t, int(a, 16), rctruth.size_of(a))], R[a]["flags"])[0]
g = lambda I: "; ".join(str(i)[10:70] for i in I)
print("rows", rcread.dist(r), (r.get("err") or "")[-300:])
for x in r.get("diff") or []: print("   %s | %s | %s" % (x[0], g(x[1]), g(x[2])))
