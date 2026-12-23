"""tpairs.py FILE: lines left of a vocabulary run that are the same but for types, conversions, constants (value or class)"""
import sys as _s, pathlib as _p; _R = _p.Path(__file__).resolve().parents[3]; _s.path[:0] = [str(_R / "rc"), str(_R / "scripts")]; from rcpath import in_project; _here = str(_R / "scripts")  # noqa: E401,E402,E702
import sys, json, re, collections
def sk(x):
    x = re.sub(r"\((?:[suf]\d|P)\)", "", x); x = re.sub(r":[suf]?\d+", "", x); x = re.sub(r"cmp[us]\(", "cmp(", x); x = re.sub(r"[()]", "", x)
    return x
n = 0; C = collections.Counter()
for l in open(in_project("runs/low/%s.jsonl") % sys.argv[1]):
    r = json.loads(l)
    if "want" not in r: continue
    H = collections.defaultdict(list)
    for x in r["have"]: H[sk(x)].append(x)
    out = []
    for x in r["want"]:
        if H.get(sk(x)): out.append((x, H[sk(x)].pop()))
    if out:
        print(r["addr"], r["size"], "left", len(r["want"]) + len(r["have"]), "rows", r["rows"], "pairs", len(out)); n += 2 * len(out)
        for w, h in out: print("     W", w[:150]); print("     H", h[:150])
print("lines in pairs", n)
