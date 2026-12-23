"""Compact reader for the decompiled compiler (local/c2decomp/fn, local/c1decomp/fn).

  python rc/c2read.py NAME [NAME ..] [--full] [--calls] [--c1] [--lines A-B]
  python rc/c2read.py --who NAME        callers of NAME
  python rc/c2read.py --grep REGEX      functions whose decompiled text matches (name, hits)

NAME is a function name (exact, as in functions.tsv, namespace optional) or a hex va. Default output drops the
abort / progress boilerplate (AbortInProgress, ExitPass, the 0xdcbc progress word) and blank lines; --calls prints
only control flow and call lines (the pass order of a driver); --full prints everything.
"""
import csv
import re
import sys
from pathlib import Path

from rcpath import ROOT  # noqa: E402


def load(c1=False):
    d = ROOT / "local" / ("c1decomp" if c1 else "c2decomp")
    rows = list(csv.reader(open(d / "functions.tsv", encoding="utf-8", errors="replace"), delimiter="\t"))[1:]
    files = {}
    for p in (d / "fn").iterdir():
        files[p.name.split("_", 1)[0]] = p
    return d, rows, files


def find(rows, name):
    n = name.lower()
    hits = [r for r in rows if r[0].lower() == n or r[2] == name or r[2].split("::")[-1] == name]
    return hits


_BOIL = re.compile(r"AbortInProgress|ExitPass\(|\+ 0xdcbc\) = 0;")


def compact(text, calls=False):
    out = []
    L = text.split("\n")
    i = 0
    while i < len(L):
        x = L[i]
        if not x.strip():
            i += 1
            continue
        if "AbortInProgress" in x and x.strip().startswith("if"):
            # the compiler's abort check: skip the whole block up to its closing brace
            j = i + 1
            while j < len(L) and L[j].strip() != "}":
                j += 1
            i = j + 1
            continue
        if _BOIL.search(x):
            i += 1
            continue
        if calls and not re.search(r"\b(if|else|while|for|do|switch|case|return|goto)\b|[A-Za-z_]\w*\(|^\S", x):
            i += 1
            continue
        out.append(x.rstrip())
        i += 1
    return "\n".join(out)


def main(argv):
    c1 = "--c1" in argv
    full = "--full" in argv
    calls = "--calls" in argv
    args = [a for a in argv if a not in ("--c1", "--full", "--calls")]
    d, rows, files = load(c1)
    if args and args[0] == "--who":
        for h in find(rows, args[1]):
            va = h[0].lower()
            cs = [r for r in rows if va in [x.lower() for x in r[4].split(",")]]
            print("%s %s: called by %d: %s" % (h[0], h[2], len(cs), " ".join("%s:%s" % (r[2], r[1]) for r in cs)))
        return
    if args and args[0] == "--grep":
        rx = re.compile(args[1])
        res = []
        for r in rows:
            p = files.get(r[0].lower())
            if not p:
                continue
            t = p.read_text(encoding="utf-8", errors="replace")
            n = len(rx.findall(t))
            if n:
                res.append((n, r[2], r[1]))
        for n, name, sz in sorted(res, reverse=True)[:int(args[2]) if len(args) > 2 else 60]:
            print("%4d %s:%s" % (n, name, sz))
        return
    rng = None
    if "--lines" in args:
        k = args.index("--lines")
        a, b = args[k + 1].split("-")
        rng = (int(a), int(b))
        args = args[:k] + args[k + 2:]
    for name in args:
        hs = find(rows, name)
        if not hs:
            print("?? no function %s" % name)
            continue
        for h in hs:
            p = files.get(h[0].lower())
            if not p:
                print("?? no file for %s %s" % (h[0], h[2]))
                continue
            t = p.read_text(encoding="utf-8", errors="replace")
            body = t if full else compact(t, calls)
            if rng:
                body = "\n".join(body.split("\n")[rng[0] - 1:rng[1]])
            print("=== %s %s size=%s (%d lines, shown %d)" % (h[0], h[2], h[1], t.count("\n"), body.count("\n") + 1))
            print(body)


if __name__ == "__main__":
    main(sys.argv[1:])
