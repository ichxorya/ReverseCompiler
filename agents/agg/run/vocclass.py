"""vocclass.py NAME.jsonl [show=CLASS] [max=N]: the lines vocab.py left over, sorted into kinds; per kind the functions that have it, and those
that have nothing else.  A line of the true list is paired with the line of ours that becomes equal when types are dropped (type), numbers of
arguments are ignored (args), the relation is turned (flow), a fast compare is written as a safe one (nan)."""
import os as _o, sys as _s; _s.path.insert(0, _o.path.join(_o.path.dirname(_o.path.dirname(_o.path.abspath(__file__))), _o.environ.get("RC_CODE", "rc"))); from rcpath import in_project; _here = _o.path.dirname(_o.path.abspath(__file__))  # noqa: E401,E402,E702
import collections
import json
import re
import sys

W = in_project("runs/low/")
F = {}
for q in ("far1.jsonl", "far2.jsonl"):
    try:
        for l in open(W + q, encoding="utf-8"):
            r = json.loads(l); F[r["addr"]] = r
    except OSError:
        pass


def untyped(x):
    x = re.sub(r"\((?:[suf]\d|P)\)", "", x)
    x = re.sub(r":(?:k?[suf]?\d+)", "", x)
    x = re.sub(r"\bcmp[us]\b", "cmp", x)
    return re.sub(r"\(([VPG][^()]*)\)", r"\1", x)


def args(x):
    m = re.search(r"@\(|\]:?\w*\(", x)
    return x[:m.end()] if m else None


def turned(x):
    x = re.sub(r"\b(==|!=)\) goto", "?) goto", x)
    x = re.sub(r" (<|>=|>|<=)\) goto", " ?) goto", x)
    return x


KIND = [("type", untyped), ("nan", lambda x: x.replace("ifN", "if")), ("flow", turned), ("args", args)]


def split(want, have):
    W_, H = list(map(str, want)), list(map(str, have))
    out = collections.defaultdict(list)
    for k, f in KIND:
        for x in list(W_):
            y = next((y for y in H if f(x) is not None and f(x) == f(y)), None)
            if y is not None:
                out[k].append((x, y)); W_.remove(x); H.remove(y)
    for side, L in (("want", W_), ("have", H)):
        for x in L:
            y = x
            k = ("struct" if "op_525" in y or re.search(r":k6\d+", y) else
                 "sse" if re.search(r"\bin_(?:1|2)\w\w\b|k1216", y) else
                 "intrinsic" if re.search(r"\bin_\w+\(", y) else
                 "goto" if y == "goto L" else
                 "if" if y.startswith(("if ", "ifN ")) else
                 "base" if y.startswith("base = ") else
                 "ret" if y.startswith("ret") else
                 "const" if re.match(r"^V:\S+ = #", y) else
                 "copy" if re.match(r"^[VP]:\S+ = [VP]:\S+$", y) else
                 "address" if re.match(r"^V:8 = (?:&|\([VPG][^()]*:8 \+ #-?\d+\)$)", y) else
                 "load" if re.match(r"^V:\S+ = \[[^\]]*\]:\w+$", y) or re.match(r"^V:\S+ = G", y) else
                 "call" if "@(" in y or re.search(r"\]:\d\(", y) else
                 "state" if re.search(r"op_5[78]\w", y) else
                 "float" if "f4" in y or "f8" in y else
                 "var" if y.startswith("V:") else
                 "store")
            out[k].append((side, x))
    return out


if __name__ == "__main__":
    A = [a for a in sys.argv[1:] if "=" not in a]
    O = dict(a.split("=", 1) for a in sys.argv[1:] if "=" in a)
    R = [json.loads(l) for l in open(A[0], encoding="utf-8")]
    R = [r for r in R if r.get("want") is not None]
    C, only = collections.defaultdict(list), collections.defaultdict(list)
    D = {}
    for r in R:
        D[r["addr"]] = d = split(r["want"], r["have"])
        for k in d:
            C[k].append(r["addr"])
        if len(d) == 1:
            only[next(iter(d))].append(r["addr"])
    if "show" not in O:
        print(len(R), "functions")
        for k, L in sorted(C.items(), key=lambda x: -len(x[1])):
            print("%-10s %3d  alone %2d   %s" % (k, len(L), len(only[k]), " ".join(L[:9])))
    else:
        n = int(O.get("max", 40))
        for a in C[O["show"]][:n]:
            print("==", a, F.get(a, {}).get("size"), "B rows", F.get(a, {}).get("rows"), " kinds:", " ".join("%s %d" % (k, len(v)) for k, v in D[a].items()))
            for x, y in D[a][O["show"]][:int(O.get("lines", 4))]:
                print("   ", x[:120]); print("       ", y[:120])
