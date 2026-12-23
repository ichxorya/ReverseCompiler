"""ordlist.py FILE [max]: order-only misses; writes low/ord_list.json and prints rows of the small ones"""
import sys as _s, pathlib as _p; _R = _p.Path(__file__).resolve().parents[3]; _s.path[:0] = [str(_R / "rc"), str(_R / "scripts")]; from rcpath import in_project; _here = str(_R / "scripts")  # noqa: E401,E402,E702
import sys, json, collections, random
src = open(_here + "/clus.py").read().split("G = coll")[0].replace("json.load(open(", "(lambda *_: None)((").replace("sys.argv[2]", "'8'").replace("sys.argv[3]", "'8'")
exec(src)
R = json.load(open(in_project("runs/low/%s.json") % sys.argv[1])); L = []
for a, size, n, err, d in R:
    if not n: continue
    G = [norm(x) for t, g, o in d for x in g if "nop" not in x]; O = [norm(x) for t, g, o in d for x in o if "nop" not in x]
    if G != O and sorted(G) == sorted(O): L.append((a, size, n, d))
json.dump(L, open(in_project("runs/low/ord_list.json"), "w"))
print(len(L), collections.Counter(min(n, 20) for a, s, n, d in L))
random.Random(3).shuffle(L)
for a, s, n, d in L[:int(sys.argv[2])]:
    print(a, s, n)
    for t, g, o in d[:5]: print("    %s | %s | %s" % (t, "; ".join(x[:44] for x in g[:7]), "; ".join(x[:44] for x in o[:7])))
