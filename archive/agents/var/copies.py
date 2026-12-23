"""copies.py OUT MAXROWS: misses of the first text whose rows hold a register copy in only one of the two sides; the place of the copy in the game's code"""
import sys as _s, pathlib as _p; _R = _p.Path(__file__).resolve().parents[3]; _s.path[:0] = [str(_R / "rc"), str(_R / "scripts")]; from rcpath import in_project; _here = str(_R / "scripts")  # noqa: E401,E402,E702
import sys, json, re, collections
import rcfn
R = json.load(open(in_project("runs/low/%s.json") % sys.argv[1])); MX = int(sys.argv[2])
REG = r"(?:r[a-d]x|e[a-d]x|r[sd]i|e[sd]i|rbp|ebp|r\d+d?|[a-d]l|r\d+[bw]|[a-d]x|sil|dil)"
CP = re.compile(r"\bmov(?:zx)?\s+(%s)\s*,\s*(%s)$" % (REG, REG))
def cps(L): return [CP.search(re.sub(r"\s+", " ", x.split("//")[0]).strip()) for x in L]
if __name__ == "__main__":
    K = collections.Counter(); E = collections.defaultdict(list)
    for a, size, n, err, d in R:
        if not n or n > MX: continue
        g = sum(bool(x) for t, G, O in d for x in cps(G)); o = sum(bool(x) for t, G, O in d for x in cps(O))
        ng = sum(len(G) for t, G, O in d); no = sum(len(O) for t, G, O in d)
        if g == o: continue
        k = ("missing %d" % (g - o) if g > o else "extra %d" % (o - g)) + (" len %+d" % (ng - no))
        K[k] += 1; E[k].append((n, a, size))
    for k, c in K.most_common(40): print("%4d %-22s" % (c, k), " ".join("%s/%d" % (a, n) for n, a, s in sorted(E[k])[:9]))
