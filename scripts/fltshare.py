"""fltshare.py [RUN]: how many functions of a stored first-text run read a float constant that lies several times in the game, and how they do in the first text"""
import os as _o, sys as _s; _s.path.insert(0, _o.path.join(_o.path.dirname(_o.path.dirname(_o.path.abspath(__file__))), _o.environ.get("RC_CODE", "rc"))); from rcpath import in_project; _here = _o.path.dirname(_o.path.abspath(__file__))  # noqa: E401,E402,E702
import sys, json, collections, struct
import rcfn, rcpe
W = in_project("runs/low/")
im = rcpe.image()
lo, hi = [(im.base + r, im.base + r + v) for n, r, v, raw, s in im.secs if n == ".rdata"][0]
FL = {int(k, 16): n for w in ("4", "8") for k, n in json.load(open(W + "fltlit.json"))[w].items()}
V = collections.defaultdict(list)
for w in ("4", "8"):
    for k, n in json.load(open(W + "fltlit.json"))[w].items():
        V[w, im.read(int(k, 16), int(w))].append(int(k, 16))
other = {t for x in V.values() for t in x if t != min(x)}
R = json.load(open(W + (sys.argv[1] if len(sys.argv) > 1 else "first5") + ".json"))
C = collections.Counter(); ex = collections.defaultdict(list)
ARI = ("addss", "subss", "mulss", "divss", "comiss", "ucomiss", "sqrtss", "addsd", "subsd", "mulsd", "divsd", "comisd", "cvtss2sd", "cvtsd2ss", "minss", "maxss", "movss", "movsd",
       "cvtsi2ss", "cvttss2si", "cvtdq2ps", "addps", "mulps", "subps", "shufps")
for a, size, rows, err, d in R:
    c = "<60" if size < 60 else "<120" if size < 120 else "<300" if size < 300 else "<901"
    try: fn = rcfn.Fn(int(a, 16), size)
    except Exception: continue
    mn = [i.mn for i in fn.ins]
    fl = any(m in ARI for m in mn)
    ari = any(m in ARI and m not in ("movss", "movsd") for m in mn)
    k = "float arithmetic" if ari else "float moves" if fl else "none"
    C[c, k] += 1; C[c, k, "ok"] += rows == 0
    T = [(i.ops[-1].target, i.mn) for i in fn.ins if i.ops and i.ops[-1].k == "m" and i.ops[-1].base == "rip" and i.ops[-1].target in FL]
    if not T: continue
    G = collections.defaultdict(list)
    for t, m in T: G[t].append(m)
    tw = [t for t, L in G.items() if sum(m in ("movss", "movsd") for m in L) > 1]
    odd = [t for t in G if t in other]
    C["with constants"] += 1; C["with constants", "ok"] += rows == 0
    if tw: C["loaded twice"] += 1; C["loaded twice", "ok"] += rows == 0; ex["loaded twice"].append((a, size, rows))
    if odd: C["other copy"] += 1; C["other copy", "ok"] += rows == 0; ex["other copy"].append((a, size, rows, hex(odd[0])))
for k in sorted((k for k in C if not (isinstance(k, tuple) and k[-1] == "ok")), key=str):
    n = C[k]; o = C[(k if isinstance(k, tuple) else (k,)) + ("ok",)]
    print("%-40s %5d  exact %5d  %.1f %%" % (k, n, o, 100.0 * o / n))
for k in ex: print(k, len(ex[k]), [x for x in ex[k] if x[2]][:12])
