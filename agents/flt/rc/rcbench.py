"""rcbench: the acceptance test of the reverse compiler core (rc/rcdec.py).

For every function of a sample: build candidates from the game's BYTES alone, compile each with the function's
flags, compare with the game exactly (rc/rccmp.py). Results: runs/rcbench_<sample>.jsonl, one row per
function {addr, size, n, status, flags, first_rows, best_rows, best_label, best_opts, tried, compile_errors, ...}.

  python rc/rcbench.py run SAMPLE [--cap 40] [--procs N] [--first] [--only ADDR,ADDR] [--search stream] [--tag T]
      SAMPLE = a name with data/samples/sample_<NAME>.txt (11, 23, g41a, t42d, ...) or a file of addresses.
      --cap: compiles per search start (rcdec.msearch: the canonical greedy search, then one greedy search per
      structural reading); --procs: worker processes, one function each; --first: the canonical reading only
      (results rcbench_SAMPLE_first.jsonl); --only: these addresses only (printed; the results file is not
      written); --search stream: two-level score (rcsearch); --tag T: results rcbench_SAMPLE_T.jsonl.
  python rc/rcbench.py mksample NAME --lo LO --hi HI --n N --seed S [--matched] [--truth] [--fresh]
      a seeded random sample of the kit's function index (kinds pdata + leaf) with LO <= size < HI, written to
      data/samples/sample_NAME.txt. --matched: only functions with our own matched source; --truth: only functions with
      a stored text, ours or the other teams' (rc/rctruth.py); --fresh: leave out every function of the other
      sample_*.txt files (development samples, pools, validation pools and holdouts: addresses only).
  python rc/rcbench.py table SAMPLE..      the results of several samples as one table by size class, with
                                                 the whole-game estimate
  python rc/rcbench.py report SAMPLE       the summary of one results file
  python rc/rcbench.py show SAMPLE ADDR    the best candidate and its diff

Statuses: ok (a candidate compiled; best_rows = differing rows of the best one, 0 = exact), nobuild (no candidate
compiled), unsupported (the reader refused, rcfn.Unsupported, or the function belongs to another compiler), error
(an internal fault, kept with its traceback), thunk (a compiler-made adjustor thunk `sub rcx, N; jmp f`: it comes
with its class and counts as not produced).
Whole-game line (table): a stratified estimate, one stratum per size class (0-32, 32-60, 60-120, 120-300, 300-900,
900-2000, 2000-5000, 5000+ bytes) of the game's pdata / leaf functions. Functions = sum over the sampled classes of
(class share of all functions) x (exact / sampled); bytes = sum over the classes of (functions in the class /
sampled) x (bytes of the exact hits) / all code bytes. A class without a sample counts as nothing exact; both
numbers carry a 95 % interval from the per-class sampling error (the table shows the Wilson interval per class).
Version copies: rcbench_<sample>_<version>.jsonl (v14e, v14f, ...); archive/agent5_tools/cmp5.py compares two.
Pools and rules: docs/METHOD.md (development pools, validation pools, holdouts).
"""
from rcpath import in_project  # noqa: E402
import collections
import json
import sys
import time
import traceback
from pathlib import Path

from rcpath import ROOT  # noqa: E402
import rccmp  # noqa: E402
import rcdec  # noqa: E402
import rcfn  # noqa: E402
import rcsearch  # noqa: E402

OUT = ROOT / "runs"


def sample(name):
    p = OUT / ("sample_%s.txt" % name)
    if not p.exists():
        p = Path(name)
    return [l.strip() for l in p.read_text().split("\n") if l.strip()]


def flags_of(addr):
    import rcbase
    return rcbase.flags_for(addr)


BASE_FLAGS = ["/O2", "/GS-", "/MD", "/EHsc", "/GR"]


_FP = []


def fpmode(addr):
    """"fast" / "precise": the command line of the object file the function comes from (LF_BUILDINFO of the debug
    information; run/modflags.py, run/fpruns.py), "?" when the file has none, None without the table.  Off: RC_FPMODE=0"""
    import bisect
    import os
    if os.environ.get("RC_FPMODE") == "0":
        return None
    if not _FP:
        p = Path(in_project("data/flt_fpruns.json"))
        R = json.loads(p.read_text()) if p.exists() else []
        _FP.append(([r[0] for r in R], R))
    S, R = _FP[0]
    va = addr if isinstance(addr, int) else int(addr, 16)
    i = bisect.bisect_right(S, va) - 1
    if i < 0 or not R[i][0] <= va < R[i][1]:
        return "?" if R else None
    return R[i][2].split()[0]


def fpset(addr, flags):
    """the flags of a known source with the mode of its object file: a source can match under both"""
    m = fpmode(addr)
    if m == "fast" and "/fp:fast" not in flags:
        return flags + ["/fp:fast"]
    if m == "precise" and "/fp:fast" in flags:
        return [f for f in flags if f != "/fp:fast"]
    return flags


def flag_sets_of(addr, G=None):
    """the flag sets to try: the checker's flags when a true source is known, else the sets the game's own code
    allows, read from its instructions (the rule of the checker, rc/weak.py _alt_can_differ): /GS only when the
    function uses the stack cookie, /fp:fast only when it uses XMM registers (alone when it has a comis without a
    parity jump). The flags are part of what is unknown about a function."""
    import rcpe
    if rcpe.EXT is not None:                                # another project: its own command line
        return [list(rcpe.EXT.flags)]
    import rcbase
    try:
        has = bool(rcbase.true_source(addr))
    except Exception:                                      # noqa: BLE001
        has = False
    if has:
        return [fpset(addr, list(rcbase.flags_for(addr)))]
    if G is None:
        return [list(BASE_FLAGS)]
    txt = ["%s %s" % (g.mn, g.ops) for g in G]
    cookie = any(g.mn == "xor" and g.ops.replace(" ", "").endswith(",rsp") for g in G)
    xmm = any("xmm" in t for t in txt)
    comis = any(g.mn in ("comiss", "comisd", "ucomiss", "ucomisd") for g in G)
    parity = any(g.mn in ("jp", "jnp") for g in G)
    base = ["/GS" if (f == "/GS-" and cookie) else f for f in BASE_FLAGS]
    m = fpmode(addr)
    if m == "?":                                            # no command line on record: a test for equality without the
        m = "fast" if comis and not parity and any(         # parity jump is /fp:fast, an order test shows nothing
            g.mn in ("ucomiss", "ucomisd") and i + 1 < len(G) and G[i + 1].mn in ("je", "jne", "sete", "setne")
            for i, g in enumerate(G)) else "precise"
    if m:
        sets = [base + (["/fp:fast"] if m == "fast" and xmm else [])]
    elif comis and not parity:
        sets = [base + ["/fp:fast"]]
    elif xmm:
        sets = [base, base + ["/fp:fast"]]
    else:
        sets = [base]
    return _kit_sets(addr, sets)


def _kit_sets(addr, sets):
    """the flag sets the checker itself knows for this address, in front of the inferred ones (local/f4check
    compare.py: its lists are facts about the game, the same ones f4check.py tries after a miss):
      size_opt_functions.json  4,984 functions built favouring size (the 104-byte setting initialisers: /O2 units,
                               yet the same source gives the game's bytes only under /O1; measured 2026-12-22:
                               9 of 9 sampled exact under /O1, 7 rows each under /O2)
      ROUTES / OD_FUNCTIONS    address ranges of other flag sets (static CRT /O1 /MT /GS, /Od pockets, C files) and
                               of other compilers (VS2005 / 2008 / 2010: 1,415 functions; such a set comes first,
                               so the function is reported as `unsupported: other compiler`, not as a miss)
    Measured and left out: without /EHsc and the /Ox /Ob1 unit set change no instruction of a flat candidate
    (0 of 153 non-exact sampled functions, runs/flagalt.jsonl); the /MT /GS /fp:precise unit set only made
    candidates worse (5 of 18: it adds a stack cookie the function does not have)."""
    try:
        import compare
        out = []
        o1 = compare.size_opt(addr, sets[0])
        if o1:
            out.append(list(o1))
        for rs in compare.route_sets(addr, sets[0]):
            out.append(list(rs))
        other = [x for x in out if any(f.startswith("/compiler:") for f in x)]
        if other:
            return other[:1]
        return [x for i, x in enumerate(out + sets) if x not in (out + sets)[:i]]
    except Exception:                                      # noqa: BLE001
        return sets


def one(addr, cap=40, first_only=False, keep_text=False, mode="rows"):
    import pdbfull
    sk = pdbfull.get(addr) or {}
    va, size = int(addr, 16), rcdec._kit_size(addr) or sk.get("size")       # the kit's index describes the game
    row = {"addr": addr, "size": size}
    G = rccmp.game(va, size)
    row["n"] = len(G)
    if len(G) == 2 and G[0].mn == "sub" and G[0].ops.startswith("rcx, ") and G[1].mn == "jmp":
        # `sub rcx, N; jmp f`: an adjustor thunk. The compiler writes it for a class's vtable; no function body
        # gives it (a plain function compiles to `add rcx, -N`), so it comes with its class, not from the reader
        row.update(status="thunk")
        return row
    fls = flag_sets_of(addr, G)
    fl = fls[0]
    if any(f.startswith("/compiler:") for f in fl):
        row.update(status="unsupported", unsupported="other compiler (%s)" % [f for f in fl if f.startswith("/compiler:")][0])
        return row
    best = None
    first = None
    tried = 0
    errs = 0
    last = {}

    def check(text):
        r = rccmp.compile_and_compare(text, fl, va, size)
        if not r["ok"]:
            last["err"] = r["err"][-300:]
            return None
        last["r"] = r
        last.setdefault("all", []).append((r["rows"], text, r))
        if mode == "stream":
            return rcsearch.score(r)
        return r["rows"], r["gaddr"]
    try:
        if len(fls) > 1:                                   # the canonical reading under each flag set: best one wins
            text0 = rcdec.decompile(addr, {})[0]
            sc = []
            for n2, f2 in enumerate(fls):
                r0 = rccmp.compile_and_compare(text0, f2, va, size)
                sc.append((r0["rows"] if r0["ok"] else 1 << 30, n2))
            fl = fls[min(sc)[1]]
            row["flag_sets"] = len(fls)
        row["flags"] = " ".join(fl)
        if mode == "stream":
            res = rcsearch.search(addr, check, 1 if first_only else cap)
            row["first_stream"], row["best_stream"] = res["first_stream"], res["stream"]
        elif first_only:
            res = rcdec.search(addr, check, 1)
        else:                                              # one greedy search per structural reading (rcdec.msearch)
            res = rcdec.msearch(addr, check, cap)
            if len(res.get("starts", ())) > 1:
                row["start"] = res["start"]
                row["starts"] = res["starts"]
        tried, errs, first = res["tried"], res["errors"], res["first"]
        if first is None and last.get("err"):
            row["first_err"] = last["err"]
        if res["best"] is not None:
            rr = [x for x in last["all"] if x[1] == res["text"]][0][2]
            best = (res["best"], res["label"], res["text"] if keep_text else None, rr)
    except rcfn.Unsupported as ex:
        row.update(status="unsupported", unsupported=str(ex))
        return row
    except Exception as ex:                                # noqa: BLE001
        row.update(status="error", error="%s: %s" % (type(ex).__name__, str(ex)[:200]),
                   tb=traceback.format_exc()[-600:])
        return row
    row["tried"] = tried
    row["compile_errors"] = errs
    if best is None:
        row.update(status="nobuild")
        return row
    row.update(status="ok", first_rows=first, best_rows=best[0], best_label=best[1],
               best_opts={k: ([list(f) for f in v] if k == "flip" else v) for k, v in res["opts"].items()})
    if keep_text:
        row["text"] = best[2]
        row["diff"] = rccmp.show(best[3], 400)
    return row


def _one_safe(addr, cap, first_only, mode):
    try:
        return one(addr, cap, first_only, mode=mode)
    except Exception as e:                                    # one function never ends a whole run
        return {"addr": addr, "status": "error", "error": "%s: %s" % (type(e).__name__, str(e)[:200])}


def mksample(name, lo, hi, n, seed, matched=False, truth=False, fresh=False):
    """a seeded sample of the game's functions of lo <= size < hi from the kit's function index (every function of
    the image, matched or not: the benchmark compares against the game's bytes and needs no true source).
    matched: only functions with our own matched source; truth: only functions with at least one stored text (ours
    or the other teams', rc/rctruth.py); fresh: leave out every function of the other sample_*.txt files
    (development samples and holdouts: their addresses are read only to leave them out)."""
    import random
    F = json.load(open(ROOT / "local" / "f4check" / "function_index.json", encoding="utf-8"))["functions"]
    pool = sorted(f["address"].lower() for f in F if lo <= f["size"] < hi and f["kind"] in ("pdata", "leaf"))
    if fresh:
        taken = set()
        for p in OUT.glob("sample_*.txt"):
            if p.name != "sample_%s.txt" % name:
                taken |= {l.strip().lower() for l in p.read_text().split("\n") if l.strip()}
        pool = [a for a in pool if a not in taken]
    if truth:
        import rctruth
        pool = [a for a in pool if rctruth.has_truth(a)]
    if matched:
        import sqlite3
        c = sqlite3.connect("file:%s?mode=ro" % (ROOT / "local" / "truth" / "ours.sqlite").as_posix(), uri=True)
        ours = {r[0].lower() for r in c.execute(
            "select addr from items where state in ('submitted','taken') and source is not null and length(source) > 20")}
        pool = [a for a in pool if a in ours]
    random.Random(seed).shuffle(pool)
    pick = sorted(pool[:n])
    (OUT / ("sample_%s.txt" % name)).write_text("\n".join(pick) + "\n", encoding="utf-8")
    print("sample_%s.txt: %d of %d functions of %d <= size < %d%s%s%s" % (
        name, len(pick), len(pool), lo, hi, " (with our matched source)" if matched else "",
        " (with a stored text)" if truth else "", " (not in another sample)" if fresh else ""))


CLASSES = [(0, 32), (32, 60), (60, 120), (120, 300), (300, 900), (900, 2000), (2000, 5000), (5000, 1 << 40)]


def _wilson(k, n, z=1.96):
    """95 % interval of a share k of n (Wilson score)."""
    if not n:
        return 0.0, 0.0
    p = k / float(n)
    d = 1 + z * z / n
    c = p + z * z / (2.0 * n)
    h = z * ((p * (1 - p) / n + z * z / (4.0 * n * n)) ** 0.5)
    return max(0.0, (c - h) / d), min(1.0, (c + h) / d)


def table(names):
    """the result files of several runs as one table by size class, with the share of all the game's functions and
    bytes each class stands for, and the estimate for the whole game.
    Estimators (stratified sample, one stratum per size class; a class without a sample counts as nothing exact):
      functions: sum over classes of (class share of functions) * (exact / sampled); compiler-made thunks count
                 as exact when the reader wrote the class that makes them, else as not produced;
      bytes:     sum over classes of (functions in class / sampled) * (bytes of the exact hits) / all code bytes
                 (the hits' own sizes: inside a class the exact ones are the smaller ones).
    Both with a 95 % interval from the per-class sampling error."""
    F = json.load(open(ROOT / "local" / "f4check" / "function_index.json", encoding="utf-8"))["functions"]
    rows = {}
    for nm in names:
        p = OUT / ("rcbench_%s.jsonl" % nm)
        for l in p.read_text(encoding="utf-8").split("\n"):
            if l.strip():
                r = json.loads(l)
                rows[r["addr"]] = r
    fn = collections.Counter()
    by = collections.Counter()
    for f in F:
        for c in CLASSES:
            if c[0] <= f["size"] < c[1]:
                fn[c] += 1
                by[c] += f["size"]
    tf, tb = sum(fn.values()), sum(by.values())
    print("size class     sample thunk  read compile exact  exact%   95% interval   rows / instr   per 100 ins "
          "| share of fn  of bytes")
    wf = wb = vf = vb = cf_ = cb = 0.0
    for c in CLASSES:
        A = [r for r in rows.values() if r.get("size") is not None and c[0] <= r["size"] < c[1]]
        if not A:
            continue
        n = len(A)
        A = [dict(r, status="ok") if r["status"] == "thunk" and r.get("best_rows") == 0 else r for r in A]     # written as such
        R = [r for r in A if r["status"] != "thunk"]       # compiler-made thunks come with their class
        rd = [r for r in R if r["status"] in ("ok", "nobuild")]
        ok = [r for r in R if r["status"] == "ok"]
        ex = [r for r in ok if r["best_rows"] == 0]
        ins = sum(r["n"] for r in ok)
        dr = sum(r["best_rows"] for r in ok)
        pr = len(ex) / float(n)
        lo, hi = _wilson(len(ex), n)
        wf += pr * fn[c] / tf
        vf += (fn[c] / float(tf)) ** 2 * pr * (1 - pr) / n
        y = [r["size"] if (r["status"] == "ok" and r["best_rows"] == 0) else 0 for r in A]
        my = sum(y) / float(n)
        wb += fn[c] * my / tb
        if n > 1:
            vb += (fn[c] / float(tb)) ** 2 * (sum((v - my) ** 2 for v in y) / (n - 1.0)) / n
        cf_ += fn[c] / float(tf)
        cb += by[c] / float(tb)
        print("%5d-%-7s %6d %5d %5d %7d %5d  %5.1f %%  %4.0f - %-3.0f %%  %6d / %-6d  %6.1f      | %5.1f %%     %5.1f %%" % (
            c[0], c[1] if c[1] < (1 << 40) else "up", n, n - len(R), len(rd), len(ok), len(ex), 100.0 * pr,
            100.0 * lo, 100.0 * hi, dr, ins, 100.0 * dr / max(1, ins), 100.0 * fn[c] / tf, 100.0 * by[c] / tb))
    print("whole game (classes sampled: %.1f %% of functions, %.1f %% of bytes; the rest counted as not exact): exact "
          "for %.1f %% of functions (+- %.1f), %.1f %% of code bytes (+- %.1f)" % (
              100.0 * cf_, 100.0 * cb, 100.0 * wf, 196.0 * vf ** 0.5, 100.0 * wb, 196.0 * vb ** 0.5))


def run(name, cap=40, first_only=False, only=None, mode="rows", tag="", procs=1):
    addrs = sample(name)
    if only:
        addrs = [a for a in addrs if a in only]
    out = OUT / ("rcbench_%s%s%s.jsonl" % (Path(name).stem if "/" in name or "\\" in name else name,
                                           "_first" if first_only else "", ("_" + tag) if tag else ""))
    rows = []
    t0 = time.time()

    def say(a, r):
        st = r["status"]
        print("%s %-11s %s" % (a, st, ("first %s best %s (%s) tried %s of %s ins" % (
            r.get("first_rows"), r.get("best_rows"), r.get("best_label"), r.get("tried"), r.get("n")))
            if st == "ok" else r.get("unsupported") or r.get("error") or r.get("first_err", "")[-150:].replace("\n", " ")),
            flush=True)

    if procs > 1 and len(addrs) > 1:
        import concurrent.futures as cf
        got = {}
        with cf.ProcessPoolExecutor(procs) as ex:
            futs = {ex.submit(_one_safe, a, cap, first_only, mode): a for a in addrs}
            for f in cf.as_completed(futs):
                a = futs[f]
                got[a] = f.result()
                say(a, got[a])
        rows = [got[a] for a in addrs]
    else:
        for a in addrs:
            r = _one_safe(a, cap, first_only, mode)
            rows.append(r)
            say(a, r)
    if not only:
        out.write_text("\n".join(json.dumps(r) for r in rows) + "\n", encoding="utf-8")
    summary(rows)
    print("%.0f s" % (time.time() - t0))


def summary(rows):
    n = len(rows)
    ok = [r for r in rows if r["status"] == "ok"]
    uns = [r for r in rows if r["status"] == "unsupported"]
    err = [r for r in rows if r["status"] == "error"]
    nb = [r for r in rows if r["status"] == "nobuild"]
    print("functions %d: supported %d (compiled %d, no candidate compiles %d, internal error %d), unsupported %d" % (
        n, len(ok) + len(nb) + len(err), len(ok), len(nb), len(err), len(uns)))
    print("exact matches: first candidate %d, any candidate %d" % (
        sum(1 for r in ok if r.get("first_rows") == 0), sum(1 for r in ok if r["best_rows"] == 0)))
    print("rows of the best candidate: %d over %d instructions (first candidate: %d over %d)" % (
        sum(r["best_rows"] for r in ok), sum(r["n"] for r in ok),
        sum(r["first_rows"] for r in ok if r.get("first_rows") is not None),
        sum(r["n"] for r in ok if r.get("first_rows") is not None)))
    c = collections.Counter(r["unsupported"] for r in uns)
    if c:
        print("unsupported: " + "; ".join("%s x%d" % kv for kv in c.most_common()))
    c = collections.Counter(r["error"][:70] for r in err)
    if c:
        print("errors: " + "; ".join("%s x%d" % kv for kv in c.most_common()))


def main(argv):
    cmd = argv[0]
    if cmd == "run":
        cap = int(argv[argv.index("--cap") + 1]) if "--cap" in argv else 40
        only = set(argv[argv.index("--only") + 1].split(",")) if "--only" in argv else None
        run(argv[1], cap, "--first" in argv, only,
            mode=argv[argv.index("--search") + 1] if "--search" in argv else "rows",
            tag=argv[argv.index("--tag") + 1] if "--tag" in argv else "",
            procs=int(argv[argv.index("--procs") + 1]) if "--procs" in argv else 1)
    elif cmd == "mksample":
        def opt(k, d):
            return argv[argv.index(k) + 1] if k in argv else d
        mksample(argv[1], int(opt("--lo", "0"), 0), int(opt("--hi", "0x7fffffff"), 0), int(opt("--n", "60")),
                 int(opt("--seed", "41")), "--matched" in argv, "--truth" in argv, "--fresh" in argv)
    elif cmd == "table":
        table(argv[1:])
    elif cmd == "report":
        p = OUT / ("rcbench_%s.jsonl" % argv[1])
        summary([json.loads(l) for l in p.read_text(encoding="utf-8").split("\n") if l.strip()])
    elif cmd == "show":
        r = one(argv[2], int(argv[3]) if len(argv) > 3 else 40, "--first" in argv, keep_text=True)
        print(r.get("text") or r)
        print("== %s rows %s (%s)" % (r.get("status"), r.get("best_rows"), r.get("best_label")))
        print(r.get("diff", ""))


if __name__ == "__main__":
    main(sys.argv[1:])
