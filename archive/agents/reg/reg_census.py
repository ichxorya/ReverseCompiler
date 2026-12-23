"""reg_census.py OUT [N]: reason of the root of every register-only first text"""
import sys as _s, pathlib as _p; _R = _p.Path(__file__).resolve().parents[3]; _s.path[:0] = [str(_R / "rc"), str(_R / "scripts")]; from rcpath import in_project; _here = str(_R / "scripts")  # noqa: E401,E402,E702
import sys, json, collections, time
from concurrent.futures import ProcessPoolExecutor
OPT = {'whole': '0', 'rank': '0', 'stay': '0', 'keep': '0', 'early': '0', 'zero': '0'}
def gain(H):
    """rows of the first text without and with the new rules, written to a file of its own"""
    import rcread, rcbatch, os
    with open(in_project("runs/low/reg_gain_%d.jsonl") % os.getpid(), "a") as g:
        for a, size in H:
            try:
                T = [rcread.start(a, OPT), rcread.start(a)]
                R = rcbatch.run([(i, t, int(a, 16), size) for i, t in enumerate(T)], list(rcread.L0_flags(a)[0]))
                g.write(json.dumps([a, size, rcread.dist(R[0]), rcread.dist(R[1])]) + "\n")
            except Exception as e: g.write(json.dumps([a, size, None, str(e)[:80]]) + "\n")
def f(H):
    import rcread, rcreg
    gain(H)
    T, out = {}, []
    for a, size in H:
        try: T.setdefault(tuple(rcread.L0_flags(a)[0]), []).append((a, rcread.start(a, OPT), int(a, 16), size))
        except Exception as e: out.append((a, size, "lift", str(e)[:80], 0))
    for fl, B in T.items():
        for i in range(0, len(B), 25):
            try: R = rcreg.study(B[i:i + 25], list(fl))
            except Exception as e:
                import traceback; R = {b[0]: {"why": "crash " + traceback.format_exc()[-300:]} for b in B[i:i + 25]}
            for a, t, va, size in B[i:i + 25]:
                r = R[a]
                if not r.get("reg"): out.append((a, size, "- " + r["why"], "", r.get("rows", 0))); continue
                try: c, w = rcreg.reason(r)
                except Exception as e: c, w = "- reason failed", repr(e)[:90]
                out.append((a, size, c, w, r["rows"]))
    return out
if __name__ == "__main__":
    import heavy; heavy.turn()
    L = [(x[0], x[1]) for x in json.load(open(in_project("runs/low/reg_list.json")))]
    if len(sys.argv) > 2: L = L[:int(sys.argv[2])]
    t0 = time.time(); C = [L[i:i + 50] for i in range(0, len(L), 50)]
    with ProcessPoolExecutor(2) as ex: R = [r for c in ex.map(f, C) for r in c]
    json.dump(R, open(in_project("runs/low/%s.json") % sys.argv[1], "w"))
    G = collections.defaultdict(list)
    for a, size, c, w, n in R: G[c].append((n, a, size, w))
    print(len(R), "functions %.0f s" % (time.time() - t0))
    for c, v in sorted(G.items(), key=lambda x: -len(x[1])): print("%4d %-42s %s" % (len(v), c, "; ".join("%s %s" % (x[1], x[3][:46]) for x in sorted(v)[:4])))
