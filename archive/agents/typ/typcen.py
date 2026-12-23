"""typcen.py FIRST.json [MAXROWS]: missed functions of a first-text run whose differing rows show a conversion or an operation of another width.
A pair of rows (game, ours) with the same mnemonic family and other register widths = width; a conversion only one side has = conv."""
import sys as _s, pathlib as _p; _R = _p.Path(__file__).resolve().parents[3]; _s.path[:0] = [str(_R / "rc"), str(_R / "scripts")]; from rcpath import in_project; _here = str(_R / "scripts")  # noqa: E401,E402,E702
import sys, json, re, collections
R = json.load(open(in_project("runs/low/%s.json") % sys.argv[1])); mx = int(sys.argv[2]) if len(sys.argv) > 2 else 40
R8 = r"\b(?:[a-d]l|[a-d]h|[sd]il|[sb]pl|r\d+b)\b"; R16 = r"\b(?:[a-d]x|[sd]i|[sb]p|r\d+w)\b"; R32 = r"\b(?:e[a-d]x|e[sd]i|e[sb]p|r\d+d)\b"; R64 = r"\b(?:r[a-d]x|r[sd]i|r[sb]p|r\d+)\b"
def w(op):
    if re.search(r"\bbyte ptr", op): return 1
    if re.search(r"\bdword ptr", op): return 4
    if re.search(r"\bqword ptr", op): return 8
    if re.search(r"\bword ptr", op): return 2
    if "[" in op: return 0
    for r, n in ((R8, 1), (R16, 2), (R32, 4), (R64, 8)):
        if re.match(r, op.strip()): return n
    return 0
CONV = ("movzx", "movsx", "movsxd", "cdqe", "cwde", "cdq", "cqo")
def sig(x):
    p = x.split(None, 2)[1:]; mn = p[0]; ops = [o for o in re.split(r",\s*(?![^\[]*\])", p[1])] if len(p) > 1 else []
    W = tuple(w(o) for o in ops)
    if mn == "mov" and W == (4, 4) and ops[0] != ops[1] and "[" not in p[1]: mn2 = "mov32"
    elif mn == "mov" and W == (4, 4) and "[" not in p[1]: mn2 = "ext32"
    else: mn2 = mn
    return mn2, W
C = collections.Counter(); E = collections.defaultdict(list); n = m = 0
for a, z, rows, err, D in R:
    if rows in (None, 0) or not D or rows > mx: continue
    n += 1; g, o = collections.Counter(), collections.Counter()
    for tag, G, O in D:
        for x in G: g[sig(x)] += 1
        for x in O: o[sig(x)] += 1
    k = set()
    for s in set(g) | set(o):
        d = g[s] - o[s]
        if d and (s[0] in CONV or s[0] == "ext32"): k.add(("+" if d > 0 else "-") + s[0])
    for mn in {s[0] for s in set(g) | set(o)}:
        gw = {s[1] for s in g if s[0] == mn and g[s] > o[s]}; ow = {s[1] for s in o if s[0] == mn and o[s] > g[s]}
        if gw and ow and mn not in CONV: k.add("w " + mn)
    if k: m += 1
    for x in k: C[x] += 1; E[x].append((rows, a))
print(n, "missed functions with at most", mx, "rows;", m, "show a conversion or another width")
for x, c in C.most_common(40): print("%4d  %-14s %s" % (c, x, " ".join("%s:%d" % (a, r) for r, a in sorted(E[x])[:9])))
