"""gotocen.py FILE.jsonl: how many of the reader's best texts keep a goto, how many of the true sources write one"""
import sys as _s, pathlib as _p; _R = _p.Path(__file__).resolve().parents[3]; _s.path[:0] = [str(_R / "rc"), str(_R / "scripts")]; from rcpath import in_project; _here = str(_R / "scripts")  # noqa: E401,E402,E702
import sys, json, re
import rcprint
n = g = tg = both = exact = 0
L = []
for l in open(sys.argv[1], encoding="utf-8"):
    r = json.loads(l)
    t = r.get("text")
    if not t: continue
    n += 1
    k = len(re.findall(r"\bgoto \w+;", t))
    try: q = rcprint.truth_cap(r["addr"])["text"]
    except Exception: q = ""
    h = len(re.findall(r"\bgoto \w+;", q))
    g += k > 0; tg += h > 0; both += k > 0 and h > 0
    if k: L.append((r["addr"], r["size"], r.get("rows"), k, h))
print(n, "texts,", g, "with goto,", tg, "true sources with goto, both", both)
print(" ".join("%s:%s:%d/%d" % (a, w, k, h) for a, s, w, k, h in L))
