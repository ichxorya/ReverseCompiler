#!/usr/bin/env python3
"""rcsearch: the candidate search of the reverse compiler (rcdec) with a two-level score.

Why: on 120 matched functions (120-900 B) 70 of the 75 failing readings already differ from the game in the
INSTRUCTION STREAM (other instructions, or the same ones elsewhere), and of the readings whose stream is right 40 of
45 are exact.  Register rows are mostly consequences: one changed statement renames registers all over the function.
A search that scores by the total of differing rows (rcdec.search) therefore rejects a change that repairs the stream
when it shuffles registers somewhere else.

Score of a candidate = (stream, rows), compared in that order:
    stream   rows that differ when registers, stack offsets and jump targets are blanked and the prologue / epilogue
             saves and padding are left out (the code the source makes the compiler emit)
    rows     the exact comparison (rccmp.compare)

Search: the canonical reading, then single changes (rcdec._plans: the per-site alternatives nearest to the differing
stream places first, then the global dimensions, then the other sites); a change that lowers the score is kept.  When
no single change helps, the pairs of the least harmful single changes are tried (two forms that only help together).

    python rc/rcsearch.py ADDR [--cap 120] [--show]
"""
import difflib
import re
import sys
from pathlib import Path

from rcpath import ROOT  # noqa: E402
import rccmp  # noqa: E402
import rcdec  # noqa: E402
import rcwhy  # noqa: E402

CALLEE = r"(?:rbx|rbp|rsi|rdi|r1[2-5]|xmm(?:[6-9]|1[0-5]))"
SAVE = re.compile(
    r"^(?:push \w+|pop \w+|(?:sub|add) rsp, \S+|mov (?:rax|r11), rsp|mov rsp, r11|lea (?:rsp|r11|rbp), .*|"
    r"(?:mov|movaps|movups|movdqa|movsd|movss) \w+ ptr \[(?:rsp|rax|r11|rbp)[^\]]*\], " + CALLEE + r"|"
    r"(?:mov|movaps|movups|movdqa|movsd|movss) " + CALLEE + r", \w+ ptr \[(?:rsp|rax|r11|rbp)[^\]]*\])$")


def rowclass(g):
    """'save' (prologue / epilogue: which callee-saved registers the function uses and where it keeps them - a
    consequence of register allocation), 'pad' (alignment), or 'code'"""
    if g.mn in ("nop", "int3"):
        return "pad"
    if SAVE.match("%s %s" % (g.mn, g.ops)):
        return "save"
    return "code"


def stream(G, O):
    """-> (stream rows, [game addresses at them]): the code rows of both sides aligned with registers, stack offsets
    and jump targets blanked"""
    g = [x for x in G if rowclass(x) == "code"]
    o = [x for x in O if rowclass(x) == "code"]
    a = [rcwhy.shape(x) for x in g]
    b = [rcwhy.shape(x) for x in o]
    n, at = 0, set()
    for tag, i1, i2, j1, j2 in difflib.SequenceMatcher(None, a, b, autojunk=False).get_opcodes():
        if tag == "equal":
            continue
        n += max(i2 - i1, j2 - j1)
        for x in g[i1:i2] or g[max(0, i1 - 1):i1 + 1]:
            at.add(x.addr)
    return n, sorted(at)


def score(res):
    """res = rccmp.compile_and_compare result (ok) -> {"rows", "stream", "hint"}; hint = game addresses of the
    stream places, or of all differing rows once the stream is right"""
    s, at = stream(res["G"], res["O"])
    return {"rows": res["rows"], "stream": s, "hint": at if s else res["gaddr"]}


def _delta(base, o):
    """the change that turns the option set base into o: ({dimension: choice}, [site flips to toggle])"""
    dims = {k: v for k, v in o.items() if k != "flip" and base.get(k) != v}
    fa, fb = [tuple(f) for f in base.get("flip") or ()], [tuple(f) for f in o.get("flip") or ()]
    return dims, [f for f in fa + fb if (f in fa) != (f in fb)]


def _apply(o, delta):
    dims, flips = delta
    n = dict(o)
    n.update(dims)
    fl = [tuple(f) for f in o.get("flip") or ()]
    for f in flips:
        if f in fl:
            fl = [x for x in fl if x != f]
        else:
            fl = fl + [f]
    n["flip"] = fl
    if not fl:
        n.pop("flip")
    return n


def search(addr, check, cap=40, pairs=6):
    """check(text) -> None (does not compile) or {"rows", "stream", "hint"}.
    -> {"first", "best", "stream", "first_stream", "label", "text", "tried", "errors", "opts"}"""
    out = {"first": None, "best": None, "stream": None, "first_stream": None, "label": None, "text": None,
           "tried": 0, "errors": 0, "opts": {}}
    opts = {}
    text, dec = rcdec.decompile(addr, opts)
    idx = {x.addr: k for k, x in enumerate(dec.fn.ins)}
    seen = {text}

    def key(r):
        return (r["stream"], r["rows"])

    def hint_of(r):
        return [idx[a] for a in r["hint"] if a in idx]
    r = check(text)
    out["tried"] = 1
    cur = None
    hint = None
    if r is None:
        out["errors"] += 1
    else:
        cur, hint = key(r), hint_of(r)
        out.update(first=r["rows"], best=r["rows"], stream=r["stream"], first_stream=r["stream"],
                   label="canonical", text=text)
    failed = set()
    labels = []

    def attempt(label, o):
        """-> (key or None, text, dec) of the candidate, None when it adds nothing new"""
        try:
            t2, d2 = rcdec.decompile(addr, o)
        except Exception:                                  # noqa: BLE001  (Unsupported and internal faults)
            return None
        if t2 in seen:
            return None
        seen.add(t2)
        r2 = check(t2)
        out["tried"] += 1
        if r2 is None:
            out["errors"] += 1
            return None
        return key(r2), t2, d2, r2

    def accept(label, o, got):
        nonlocal cur, hint, opts, dec
        k2, t2, d2, r2 = got
        cur, hint, opts, dec = k2, hint_of(r2), o, d2
        labels.append(label)
        out.update(best=r2["rows"], stream=r2["stream"], label=" + ".join(labels), text=t2, opts=o)
    while out["tried"] < cap and cur != (0, 0):
        progress = False
        singles = []
        for label, o in rcdec._plans(dec, opts, failed, hint):
            if out["tried"] >= cap:
                break
            got = attempt(label, o)
            if got is None:
                failed.add(label)
                continue
            if cur is None or got[0] < cur:
                accept(label, o, got)
                progress = True
                break
            failed.add(label)
            singles.append((got[0], label, _delta(opts, o)))
        if progress:
            continue
        # no single change helps: pairs of the least harmful ones
        singles.sort(key=lambda s: s[0])
        top = singles[:pairs]
        for i in range(len(top)):
            for j in range(i + 1, len(top)):
                if out["tried"] >= cap or progress:
                    break
                label = "%s & %s" % (top[i][1], top[j][1])
                o = _apply(_apply(opts, top[i][2]), top[j][2])
                got = attempt(label, o)
                if got is not None and got[0] < cur:
                    accept(label, o, got)
                    progress = True
            if progress:
                break
        if not progress:
            break
    return out


def main(argv):
    import rcbase
    import pdbfull
    addr = "0x%x" % int(argv[0], 16)
    cap = int(argv[argv.index("--cap") + 1]) if "--cap" in argv else 120
    size = (pdbfull.get(addr) or {}).get("size")
    fl = rcbase.flags_for(addr)
    last = {}

    def check(text):
        r = rccmp.compile_and_compare(text, fl, int(addr, 16), size)
        if not r["ok"]:
            return None
        last[text] = r
        return score(r)
    res = search(addr, check, cap)
    print("%s first %s (stream %s) -> best %s (stream %s) with %s; tried %d, compile errors %d" % (
        addr, res["first"], res["first_stream"], res["best"], res["stream"], res["label"], res["tried"],
        res["errors"]))
    if "--show" in argv and res["text"]:
        print(res["text"])
        print(rccmp.show(last[res["text"]], 200))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
