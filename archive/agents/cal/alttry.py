"""alttry.py ADDR..|@LIST.json [f=FILE.jsonl] [kind=a,b] [top=6] [n=1]: every alternative applied once to the stored end text, compiled: the ones with fewer rows"""
import sys as _s, pathlib as _p; _R = _p.Path(__file__).resolve().parents[3]; _s.path[:0] = [str(_R / "rc"), str(_R / "scripts")]; from rcpath import in_project; _here = str(_R / "scripts")  # noqa: E401,E402,E702
import sys, json
import rcbatch, rcread
def run(r, kinds=None):
    fl = r["flags"] if isinstance(r["flags"], list) else r["flags"].split()
    s = rcread.Src(r["text"]); C, seen = [], {r["text"]}
    n = 0
    for kind, name, f in rcread.alternatives(s):
        if kinds and kind not in kinds:
            continue
        n += 1
        try:
            o = f(s)
        except Exception as e:
            print("   !", kind, name, type(e).__name__, str(e)[:80]); continue
        if o is not None and o.text() not in seen and not rcbatch.grown(o.text()):
            seen.add(o.text()); C.append((kind, name, o.text()))
    R = rcbatch.run([(-1, r["text"], int(r["addr"], 16), r["size"])] + [(i, c[2], int(r["addr"], 16), r["size"]) for i, c in enumerate(C)], fl)
    d0 = rcread.dist(R[-1])
    L = sorted((rcread.dist(R[i]), c[0], c[1], c[2]) for i, c in enumerate(C))
    bad = [c for c in L if c[0] >= 1 << 20]
    return d0, L, n, bad
if __name__ == "__main__":
    O = dict(x.split("=", 1) for x in sys.argv[1:] if "=" in x)
    A = [x for x in sys.argv[1:] if x[:2] == "0x"]
    for x in sys.argv[1:]:
        if x[0] == "@": A += json.load(open(x[1:]))
    Q = {}
    for l in open(O.get("f", in_project("runs/low/voc1.jsonl")), encoding="utf-8"):
        r = json.loads(l)
        if r.get("text"): Q[r["addr"]] = r
    K = set(O["kind"].split(",")) if "kind" in O else None
    win = 0
    for a in A or Q:
        if a not in Q: continue
        d0, L, n, bad = run(Q[a], K)
        good = [c for c in L if c[0] < d0]
        win += bool(good and good[0][0] == 0)
        print("%s %d B rows %s | %d alternatives, %d texts, %d do not compile | %s" % (a, Q[a]["size"], d0, n, len(L), len(bad),
              "; ".join("%d: %s %s" % (c[0], c[1], c[2][:60]) for c in good[:int(O.get("top", 6))])), flush=True)
        if "bad" in O:
            for c in bad[:int(O["bad"])]:
                x = rcbatch.run([(0, c[3], int(a, 16), Q[a]["size"])], Q[a]["flags"] if isinstance(Q[a]["flags"], list) else Q[a]["flags"].split())[0]
                print("     bad:", c[1], c[2][:80], (x.get("err") or "")[-160:].replace("\n", " "))
    print("exact with one step:", win)
