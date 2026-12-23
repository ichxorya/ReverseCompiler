"""feat.py GAMEFILE EXTFILE [EXTFILE2 ..]: what the functions contain (loops, float code, exception tables, calls ..): share of the functions
and exact share, the game next to the projects; then the difference forms (clus.py) that are clearly more frequent in the projects"""
import os as _o, sys as _s; _s.path.insert(0, _o.path.join(_o.path.dirname(_o.path.dirname(_o.path.abspath(__file__))), _o.environ.get("RC_CODE", "rc"))); from rcpath import in_project; _here = _o.path.dirname(_o.path.abspath(__file__))  # noqa: E401,E402,E702
import sys, json, re, collections
src = open(_here + "/clus.py").read().split("G = coll")[0].split("\n")
exec("\n".join(x for x in src if not x.startswith("R = json")))
import rcext, rcpe, rccmp
CL = (60, 120, 300, 901)
def feats(a, n):
    try: G = rccmp.game(a, n)
    except Exception: return {"undecoded"}
    F, T = set(), [(g.mn, g.ops) for g in G]
    at = {g.addr: i for i, g in enumerate(G)}
    back = [g for g in G if g.kind == "jin" and g.target <= g.addr]
    if back: F.add("loop")
    if len(back) > 1: F.add("two or more loops")
    if rcpe.has_cxx_eh(a): F.add("exception table")
    if any(m.startswith(("movss", "addss", "mulss", "subss", "divss", "comiss", "ucomiss", "sqrtss", "andps", "xorps", "cvt")) for m, o in T if "xmm" in o): F.add("scalar float")
    if any(m.endswith(("sd",)) and "xmm" in o or m in ("cvtss2sd", "cvtps2pd", "unpcklps") for m, o in T): F.add("double")
    if any(m in ("addps", "mulps", "subps", "shufps", "divps", "maxps", "minps", "movaps", "movups", "dpps", "unpckhps") and "[r" not in o for m, o in T) and any(m in ("addps", "mulps", "subps", "shufps", "dpps") for m, o in T): F.add("packed float")
    if any(m in ("jp", "jnp") for m, o in T): F.add("float compare == (parity)")
    c = sum(m == "call" for m, o in T); 
    if c: F.add("call")
    if c > 4: F.add("five or more calls")
    if any(m == "call" and "[r" in o and "rip" not in o or m == "jmp" and o.startswith(("r", "q")) and "rip" not in o for m, o in T): F.add("indirect call")
    if any(m == "call" and "rip" in o for m, o in T): F.add("import call")
    if any(m.startswith("rep") for m, o in T): F.add("string instruction")
    if any(m in ("idiv", "div") for m, o in T): F.add("division")
    if any(m in ("mul", "imul") and "," not in o for m, o in T): F.add("high product")
    if any(m.startswith("cmov") for m, o in T): F.add("cmov")
    if any(m.startswith("set") for m, o in T): F.add("setcc")
    if any(g.kind == "tab" for g in G): F.add("jump table")
    if sum(m in ("movsxd", "cdqe") for m, o in T): F.add("sign extension 32 to 64")
    if any(m == "lock" or m.startswith("lock") for m, o in T): F.add("lock")
    if any(m == "sub" and o.startswith("rsp") and int(o.split(", ")[1], 0) >= 0x80 for m, o in T if re.match(r"rsp, 0x[0-9a-f]+$", o)): F.add("frame of 80h or more")
    if any(m == "lea" and "[rsp" in o or m == "lea" and "[rbp" in o for m, o in T): F.add("address of a frame object")
    if not c and not back and not any(g.kind == "jin" for g in G): F.add("straight line, no call")
    return F
def load(f): return json.load(open(in_project("runs/low/%s.json") % f))
def cls(n): return next(c for c in CL if n < c)
E = [r for f in sys.argv[2:] for r in load(f)]; D = load(sys.argv[1])
rcext.use(None); A = [(cls(n), r == 0, feats(int(a, 16), n)) for a, n, r, e, d in D]
B, cur = [], None
for a, n, r, e, d in sorted(E, key=lambda x: x[0].split(":")[0]):
    p, a = a.split(":")
    if p != cur: rcext.use(p); cur = p
    B.append((cls(n), r == 0, feats(int(a, 16), n)))
rcext.use(None)
KN = sorted({k for x in A + B for k in x[2]})
print("%-28s" % "", " ".join("%-33s" % ("%s B: share / exact, game | ext" % {60: "24-60", 120: "60-120", 300: "120-300", 901: "300-900"}[c]) for c in CL))
for k in ["(all)"] + KN:
    L = []
    for c in CL:
        s = []
        for X in (A, B):
            Q = [x for x in X if x[0] == c]; q = [x for x in Q if k == "(all)" or k in x[2]]
            s.append("%3.0f%% %s" % (100 * len(q) / max(1, len(Q)), "%3.0f%% n%-4d" % (100 * sum(x[1] for x in q) / len(q), len(q)) if q else "   -      "))
        L.append(" | ".join(s))
    print("%-28s" % k, "  ".join("%-31s" % x for x in L))
def forms(R, m):
    G, n = collections.defaultdict(list), 0
    for a, size, k, err, d in R:
        if not k or k > m: continue
        n += 1
        for x in {(t, "; ".join(norm(y) for y in g), "; ".join(norm(y) for y in o)) for t, g, o in d}: G[x].append((k, a))
    return G, n
for m in (3, 12):
    (g, ng), (e, ne) = forms(D, m), forms(E, m)
    print("---- forms among the misses of 1-%d rows: game %d functions, projects %d; per 1000 of these" % (m, ng, ne))
    L = sorted(((len(v) / ne) / ((len(g.get(k, ())) + .5) / ng), len(v), k, v) for k, v in e.items() if len(v) >= (5 if m == 3 else 7)); L.sort(key=lambda x: -x[0] * min(1, x[1] / 12))
    for q, c, k, v in L[:32]: print("%5.0f %5.0f x%-5.1f %s | %s | %s | %s" % (1000 * len(g.get(k, ())) / ng, 1000 * c / ne, q, k[0][:3], k[1][:80], k[2][:80], " ".join(a for n, a in sorted(v)[:3])))
