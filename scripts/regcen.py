"""regcen.py @LIST.json|ADDR.. [out=NAME] [point=NColor:enter] [n=N]: the reader's best first text against the true source at the entry of the register
allocator: what differs in the instruction list (order, an extra copy, another form), or nothing (then symbol numbers / flags decide)"""
import os as _o, sys as _s; _s.path.insert(0, _o.path.join(_o.path.dirname(_o.path.dirname(_o.path.abspath(__file__))), _o.environ.get("RC_CODE", "rc"))); from rcpath import in_project; _here = _o.path.dirname(_o.path.abspath(__file__))  # noqa: E401,E402,E702
import sys, json, re, collections, difflib, time
import rcread, rcil0, rcprint, rctruth
o = dict(x.split("=", 1) for x in sys.argv[1:] if "=" in x)
A = [x for a in sys.argv[1:] if "=" not in a for x in (json.load(open(a[1:])) if a[0] == "@" else [a])][:int(o.get("n", 10 ** 6))]
P = o.get("point", "NColor:enter")
out = open(in_project("runs/low/%s.jsonl") % o["out"], "a", encoding="utf-8", newline="\n") if "out" in o else None


def lines(text, flags, nm):
    F = rcil0.capture(text, list(flags), point=P, only=lambda n: n == nm)["funcs"]
    F = list(F.values())
    return rcprint.Canon(F[0]).lines if F else None


def shape(x):
    """a line without variable numbers"""
    return re.sub(r"\b([a-zA-Z_]+)\d+\b", r"\1", x)


C = collections.Counter()
for a in A:
    try:
        L = rcread.lifted(a)[0]
        d, q, f, t = L[0]
        T = rcprint.truth_cap(a)
        if d == 0:
            C["exact"] += 1; continue
        X, Y = lines(T["text"], T["flags"].split() if isinstance(T["flags"], str) else T["flags"], T["name"]), lines(t, f, "rt_fn")
        if X is None or Y is None:
            C["no list"] += 1; print(a, "no list"); continue
    except Exception as e:
        C["error"] += 1; print(a, type(e).__name__, str(e)[:90]); continue
    D = [z for z in difflib.unified_diff(X, Y, lineterm="", n=0) if z[:2] not in ("--", "++", "@@")]
    g, w = collections.Counter(shape(z[1:]) for z in D if z[0] == "-"), collections.Counter(shape(z[1:]) for z in D if z[0] == "+")
    k = "equal" if not D else "order" if g == w else "extra in ours" if not g - w else "missing in ours" if not w - g else "other"
    C[k] += 1
    r = {"addr": a, "size": rctruth.size_of(a), "rows": d, "kind": k, "diff": D[:40], "n": [len(X), len(Y)]}
    if out: out.write(json.dumps(r) + "\n"); out.flush()
    print(a, r["size"], d, k, len(D), flush=True)
    if len(A) < 6:
        for z in D[:24]: print("     ", z[:170])
print(dict(C))
