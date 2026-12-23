"""ccl.py OUT MAXROWS [TOP]: copy misses grouped by the shape of their differing rows (registers without numbers); funclets left out"""
import sys as _s, pathlib as _p; _R = _p.Path(__file__).resolve().parents[3]; _s.path[:0] = [str(_R / "rc"), str(_R / "scripts")]; from rcpath import in_project; _here = str(_R / "scripts")  # noqa: E401,E402,E702
import sys, json, re, collections
from copies import CP, REG, cps
import rcfn
R = json.load(open(in_project("runs/low/%s.json") % sys.argv[1])); MX = int(sys.argv[2])
def w(r): return "b" if re.fullmatch(r"[a-d]l|sil|dil|r\d+b", r) else "w" if re.fullmatch(r"[a-d]x|r\d+w", r) else "d" if r[0] == "e" or r.endswith("d") else "q"
def norm(x):
    x = re.sub(r"^\S+ ", "", x); x = re.sub(r"\b%s\b" % REG, lambda m: w(m.group(0)), x)
    x = re.sub(r"0x[0-9a-f]+|\b\d+\b", "N", x); return re.sub(r"\[[^\]]*\]", "[]", x).replace("qword ptr ", "Q").replace("dword ptr ", "D").replace("byte ptr ", "B")
G = collections.defaultdict(list); nf = 0
for a, size, n, err, d in R:
    if not n or n > MX: continue
    g = sum(bool(x) for t, A, O in d for x in cps(A)); o = sum(bool(x) for t, A, O in d for x in cps(O))
    if g == o: continue
    f = rcfn.Fn(int(a, 16), size)
    if any(i.text.startswith("mov rbp, rdx") for i in f.ins[:6]): nf += 1; continue
    s = " / ".join("%s=>%s" % ("; ".join(map(norm, A)), "; ".join(map(norm, O))) for t, A, O in d if t != "target")
    G[s].append((n, a))
print("funclets", nf, "groups", len(G), "functions", sum(map(len, G.values())))
for s, L in sorted(G.items(), key=lambda q: -len(q[1]))[:int(sys.argv[3])]: print(len(L), " ".join(a for n, a in L[:5]), "|", s[:230])
