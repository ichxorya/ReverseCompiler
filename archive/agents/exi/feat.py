"""feat.py: features of the copies of exits against which reading is right (low/startax.json)"""
import sys as _s, pathlib as _p; _R = _p.Path(__file__).resolve().parents[3]; _s.path[:0] = [str(_R / "rc"), str(_R / "scripts")]; from rcpath import in_project; _here = str(_R / "scripts")  # noqa: E401,E402,E702
import sys, json, collections
import rclow, rcread
R = [(a, s, d) for a, s, d in json.load(open(in_project("runs/low/startax.json"))) if "exit=tail" in d]
def feats(a):
    L = rclow.Lift(a, {"exk": "0", "exr": "0"}); f = L.fn
    RET = [s for i in L.order for s in L.B[i].S if s.kind == "ret" and s.e is not None]
    vals = {L.show(s, {}) for s in RET}
    G = collections.defaultdict(list)
    for s in RET: G[L.leave(s)].append(s)
    # byte copies of each group: blocks of the function that hold a ret
    big = full = 0; diffrest = 0
    byv = collections.defaultdict(set)
    for (v, T), S in G.items(): byv[v].add(T)
    diffrest = any(len(x) > 1 for x in byv.values())
    for (v, T), S in G.items():
        K = sorted({L.blk[s.k] for s in S})
        if len(S) < 2: continue
        if len(K) > 1:
            for b in K:
                b = L.B0[b]; n = 0
                for j in range(b.end - 1, b.start - 1, -1):
                    x = L.ins[j]
                    if x.mn in ("ret", "repz ret") or x.text in T: n += x.size if hasattr(x, "size") else x.len
                    elif x.ops and x.ops[0].k == "r" and x.ops[0].reg in ("rax", "xmm0"): n += x.size if hasattr(x, "size") else x.len; break
                    else: break
                else:
                    full += 1
                big = max(big, n)
    return "single" if len(vals) == 1 else "multi", "big" if big > 20 else "small" if big else "onecopy", "full" if full else "", "rest" if diffrest else "", any(b.term == "jmp" for b in f.blocks) and "" or ""
C = collections.defaultdict(collections.Counter); E = collections.defaultdict(list)
for a, s, d in R:
    try: k = feats(a)
    except Exception as e: k = ("err " + repr(e)[:60],)
    t, o = d[""], d["exit=tail"]
    r = "both" if t == 0 == o else "TAIL" if t == 0 else "SEP" if o == 0 else "same" if t == o else "tail<" if t < o else "sep<"
    C[k][r] += 1; E[k, r].append((s, a, t, o))
for k, c in sorted(C.items(), key=lambda x: -sum(x[1].values())):
    print(k, dict(c))
    for r in ("SEP", "sep<", "tail<"): print("     ", r, " ".join("%s:%d/%d" % (a, t, o) for s, a, t, o in sorted(E[k, r])[:8]))
