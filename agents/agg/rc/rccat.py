#!/usr/bin/env python3
"""rccat: what the bytes -> source reader (rcdec) writes differently from a known source, place by place.

For a matched function the reader's candidate and the true source (the submitted match) are both compiled.  The
candidate's instructions are aligned with the game's (rccmp); inside every differing run a second alignment on the
instruction SHAPES (registers blanked) splits the rows into

    reg      the same instruction with other registers            (register allocation decided differently)
    frame    the same instruction with another stack offset        (frame layout)
    target   the same jump to another place
    stream   the instruction stream itself differs                 (the source makes the compiler emit other code)

For every stream place the source lines of both sides are listed: the candidate's from its own listing, the truth's
from the truth's listing, whose instructions are the game's one to one.  That pair (what the reader wrote / what a
source that gives the game's code has there) is the reader's defect at that place; places are grouped by the
mnemonics on both sides.

    python rc/rccat.py run SAMPLE [--procs 2] [--only A,B]     reads runs/rcbench_SAMPLE.jsonl
    python rc/rccat.py report SAMPLE [SAMPLE ...] [--top 30] [--ex 2]
    python rc/rccat.py show SAMPLE ADDR
Results: runs/cat_SAMPLE.jsonl
"""
import collections
import difflib
import json
import re
import sys
import time
import traceback
from pathlib import Path

from rcpath import ROOT  # noqa: E402
import rccl  # noqa: E402
import rccmp  # noqa: E402
import rccoff  # noqa: E402
import rcstage  # noqa: E402
import rcwhy  # noqa: E402

OUT = ROOT / "runs"


def shape_reg(g):
    """the instruction with its registers blanked (width and class kept), stack offsets kept"""
    def f(m):
        n = m.group(1)
        if n[1:3] == "mm":
            return "X"
        b, c = rcwhy.NAME2[n]
        return n if b == 5 else "R" + c
    return rcwhy.REG_RE.sub(f, g.key)


CALLEE = r"(?:rbx|rbp|rsi|rdi|r1[2-5]|xmm(?:[6-9]|1[0-5]))"
SAVE = re.compile(
    r"^(?:push \w+|pop \w+|(?:sub|add) rsp, \S+|mov (?:rax|r11), rsp|mov rsp, r11|lea (?:rsp|r11|rbp), .*|"
    r"(?:mov|movaps|movups|movdqa|movsd|movss) \w+ ptr \[(?:rsp|rax|r11|rbp)[^\]]*\], " + CALLEE + r"|"
    r"(?:mov|movaps|movups|movdqa|movsd|movss) " + CALLEE + r", \w+ ptr \[(?:rsp|rax|r11|rbp)[^\]]*\])$")


def rowclass(g):
    """a row of a stream place: 'save' (prologue / epilogue: which callee-saved registers the function uses and
    where it saves them - a consequence of register allocation), 'pad' (alignment), or 'code'"""
    if g.mn in ("nop", "int3"):
        return "pad"
    if SAVE.match("%s %s" % (g.mn, g.ops)):
        return "save"
    return "code"


def compiled(text, flags, va, hint):
    """-> (instruction list with listing lines, obj, decorated name) or (None, error, None)"""
    r = rccl.compile_text(text, [f for f in flags if f != "/w"] + ["/w"], want_obj=True)
    if r["rc"] or not r.get("obj"):
        return None, (r["out"] or "")[-300:], None
    nm = rccl.pick(r["funcs"], hint) if hint else None
    if not nm:
        return None, "function not in the listing", None
    obj = rccoff.Obj(r["obj"])
    return rccmp.ours(r["funcs"][nm], obj, nm, va), obj, nm


def srcline(lines, n):
    if not n or n < 1 or n > len(lines):
        return None
    return lines[n - 1].strip()


def one(addr, opts):
    import rcbase
    import pdbfull
    va = int(addr, 16)
    size = (pdbfull.get(addr) or {}).get("size")
    fl = rcstage.flags_of(addr)
    T = rcstage.truth_source(addr)
    row = {"addr": addr, "size": size}
    if not T:
        row["status"] = "no truth"
        return row
    C = rcstage.candidate(addr, opts)
    G = rccmp.game(va, size)
    OT, objT, nmT = compiled(T, fl, va, rcbase.target_name(addr, T))
    if OT is None:
        row.update(status="truth does not build", err=objT)
        return row
    if rccmp.compare(G, OT, objT)["rows"]:
        row["status"] = "truth does not reproduce the game here"
        return row
    O, obj, nm = compiled(C, fl, va, "FUN_%x" % va)
    if O is None:
        row.update(status="candidate does not build", err=obj)
        return row
    res = rccmp.compare(G, O, obj)
    gi = {id(g): k for k, g in enumerate(G)}
    oi = {id(o): k for k, o in enumerate(O)}
    Tl, Cl = T.split("\n"), C.split("\n")
    tline = [x.line for x in OT] if len(OT) == len(G) else [None] * len(G)
    n = collections.Counter()
    places = []
    code_g, code_o = [], []
    for tag, gs, os_ in res["diff"]:
        if tag == "target":
            n["target"] += 1
            continue
        sa, sb = [rcwhy.shape(g) for g in gs], [rcwhy.shape(o) for o in os_]
        sm = difflib.SequenceMatcher(None, sa, sb, autojunk=False)
        for t2, i1, i2, j1, j2 in sm.get_opcodes():
            if t2 == "equal":
                for k in range(i2 - i1):
                    g, o = gs[i1 + k], os_[j1 + k]
                    n["reg" if shape_reg(g) == shape_reg(o) else "frame"] += 1
                continue
            ga, oa = gs[i1:i2], os_[j1:j2]
            cg = collections.Counter(rowclass(g) for g in ga)
            co = collections.Counter(rowclass(o) for o in oa)
            for k in ("save", "pad"):
                n[k] += max(cg[k], co[k])
            code_g += [rcwhy.shape(g) for g in ga if rowclass(g) == "code"]
            code_o += [rcwhy.shape(o) for o in oa if rowclass(o) == "code"]
            if not cg["code"] and not co["code"]:
                continue
            ga = [g for g in ga if rowclass(g) == "code"]
            oa = [o for o in oa if rowclass(o) == "code"]
            # source lines: of the rows themselves, else of the neighbours on that side
            gl = sorted(set(tline[gi[id(g)]] for g in ga if tline[gi[id(g)]]))
            ol = sorted(set(o.line for o in oa if o.line))
            if not ga:
                k = gi[id(gs[i1 - 1])] if i1 > 0 else (gi[id(gs[0])] if gs else None)
                if k is None and oa:
                    k = None
                gl = [tline[k]] if k is not None and tline[k] else []
            if not oa:
                k = oi[id(os_[j1 - 1])] if j1 > 0 else (oi[id(os_[0])] if os_ else None)
                ol = [O[k].line] if k is not None and O[k].line else []
            places.append({
                "g": ["%s %s" % (g.mn, g.ops) for g in ga][:14], "o": ["%s %s" % (o.mn, o.ops) for o in oa][:14],
                "sig": "%s | %s" % (" ".join(g.mn for g in ga[:7]), " ".join(o.mn for o in oa[:7])),
                "gs": [rcwhy.shape(g) for g in ga], "os": [rcwhy.shape(o) for o in oa],
                "tl": gl[:6], "cl": ol[:6],
                "ts": [srcline(Tl, x) for x in gl[:6]], "cs": [srcline(Cl, x) for x in ol[:6]]})
    # code rows of the stream places: the same instruction on both sides at another position has MOVED (statement
    # order or the scheduler); the rest exists on one side only
    mg, mo = collections.Counter(code_g), collections.Counter(code_o)
    moved = sum((mg & mo).values())
    n["moved"] = moved
    n["only_game"] = len(code_g) - moved
    n["only_ours"] = len(code_o) - moved
    mv = set((mg & mo).keys())
    for p in places:
        p["moved"] = bool(p["gs"] or p["os"]) and all(x in mv for x in p["gs"] + p["os"])
    row.update(status="ok", rows=res["rows"], ng=len(G), no=len(O), n={k: v for k, v in n.items() if v},
               places=places, lines_ok=len(OT) == len(G))
    return row


def _job(a):
    addr, opts, brows = a
    t0 = time.time()
    try:
        row = one(addr, opts)
    except Exception as ex:                                # noqa: BLE001
        row = {"addr": addr, "status": "error", "err": "%s: %s" % (type(ex).__name__, str(ex)[:160]),
               "tb": traceback.format_exc()[-500:]}
    row["bench_rows"] = brows
    row["secs"] = round(time.time() - t0, 1)
    return row


def run(sample, procs=2, only=None):
    jobs = []
    for l in (OUT / ("rcbench_%s.jsonl" % sample)).read_text(encoding="utf-8").split("\n"):
        if not l.strip():
            continue
        r = json.loads(l)
        if r["status"] != "ok" or r["best_rows"] == 0 or (only and r["addr"] not in only):
            continue
        jobs.append((r["addr"], r.get("best_opts") or {}, r["best_rows"]))
    t0 = time.time()
    rows = []
    if procs > 1 and len(jobs) > 1:
        import concurrent.futures as cf
        with cf.ProcessPoolExecutor(procs) as ex:
            rows = list(ex.map(_job, jobs))
    else:
        rows = [_job(j) for j in jobs]
    if not only:
        (OUT / ("cat_%s.jsonl" % sample)).write_text("\n".join(json.dumps(r) for r in rows) + "\n", encoding="utf-8")
    for r in rows:
        print("%s %-8s rows %s %s" % (r["addr"], r.get("status"), r.get("rows"), r.get("n") or r.get("err", "")[-80:]))
    print("%.0f s" % (time.time() - t0))
    report(rows)
    return rows


def load(samples):
    rows = []
    for s in samples:
        p = OUT / ("cat_%s.jsonl" % s)
        rows += [json.loads(l) for l in p.read_text(encoding="utf-8").split("\n") if l.strip()]
    return rows


def report(rows, top=30, ex=2):
    ok = [r for r in rows if r.get("status") == "ok"]
    c = collections.Counter()
    for r in ok:
        c.update(r["n"])
    tot = sum(c.values())
    print("functions %d (compared %d; %s)" % (len(rows), len(ok), dict(collections.Counter(
        r.get("status") for r in rows if r.get("status") != "ok"))))
    print("differing rows %d over %d game instructions: %s" % (
        tot, sum(r["ng"] for r in ok), ", ".join("%s %d (%.0f %%)" % (k, v, 100.0 * v / max(1, tot))
                                                for k, v in c.most_common())))
    only = collections.Counter()
    for r in ok:
        k = tuple(sorted(x for x, v in r["n"].items() if v))
        only[k] += 1
    print("functions by the kinds they have: %s" % ", ".join("%s %d" % ("+".join(k), v) for k, v in only.most_common()))
    sig = collections.defaultdict(list)
    nm = 0
    for r in ok:
        for p in r["places"]:
            if p.get("moved"):
                nm += 1
                continue
            sig[p["sig"]].append((r["addr"], p))
    print("code places that are not just moved: %d in %d groups (moved only: %d); the largest:" % (
        sum(len(v) for v in sig.values()), len(sig), nm))
    for s, v in sorted(sig.items(), key=lambda kv: -len(kv[1]))[:top]:
        print("%4d  in %2d functions  [%s]" % (len(v), len(set(a for a, _p in v)), s))
        for a, p in v[:ex]:
            print("        %s game: %s" % (a, "; ".join(p["g"])[:150]))
            print("        %s ours: %s" % (" " * len(a), "; ".join(p["o"])[:150]))
            print("        %s true: %s" % (" " * len(a), " // ".join(x or "?" for x in p["ts"])[:170]))
            print("        %s cand: %s" % (" " * len(a), " // ".join(x or "?" for x in p["cs"])[:170]))


def main(argv):
    if not argv:
        print(__doc__)
        return 2

    def opt(k, d=None):
        return argv[argv.index(k) + 1] if k in argv else d
    if argv[0] == "run":
        run(argv[1], int(opt("--procs", "2")), set(opt("--only").split(",")) if opt("--only") else None)
    elif argv[0] == "report":
        names = [a for a in argv[1:] if not a.startswith("--") and a not in (opt("--top"), opt("--ex"))]
        report(load(names), int(opt("--top", "30")), int(opt("--ex", "2")))
    elif argv[0] == "show":
        for r in load([argv[1]]):
            if r["addr"] == argv[2]:
                print(r["addr"], r.get("status"), r.get("rows"), r.get("n"))
                for p in r.get("places") or []:
                    print("  [%s]" % p["sig"])
                    print("     game: %s" % "; ".join(p["g"]))
                    print("     ours: %s" % "; ".join(p["o"]))
                    print("     true: %s" % " // ".join(x or "?" for x in p["ts"]))
                    print("     cand: %s" % " // ".join(x or "?" for x in p["cs"]))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
