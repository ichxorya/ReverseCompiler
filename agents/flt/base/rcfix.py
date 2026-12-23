#!/usr/bin/env python3
"""rcfix: stage B of the reverse compiler: the fixed-point test.

The optimizer is many-to-one: many first lists give one optimized list, and the reverse compiler needs only one of them.
So the list the compiler has at a later point (default: at the return of GlobalOptimize) is printed as C++ and compiled;
where the compiler comes to the same list and the same code again, that list is its own source and no inverse is needed.
Where it does not, the first pass whose results part names a routine that is not idempotent: only those need an inverse.

  rcfix.py rt SAMPLE.. [--point P] [--n N]    P: opt (GlobalOptimize:leave), first (GlobalOptimize:enter) or ROUTINE:leave
  rcfix.py table SAMPLE.. [--point P]
  rcfix.py show ADDR [--point P]
  rcfix.py cmp SAMPLE.. [--point P]           what changed between the last two runs
  rcfix.py passes SAMPLE.. | ADDR..           which pass takes a wanted line away (or that the text never gave it)
"""
import collections
import concurrent.futures
import difflib
import json
import pickle
import re
import sys
import time
from pathlib import Path

import rcil0  # noqa: E402
import rcprint  # noqa: E402
import rcun  # noqa: E402
from rcil2c import FORMS, Printer, Unsupported  # noqa: E402

OUT = rcprint.RT.parent / "fix"
POINTS = {"opt": "GlobalOptimize:leave", "first": "GlobalOptimize:enter"}


def where(point):
    return POINTS.get(point, point), OUT / re.sub(r"\W+", "_", POINTS.get(point, point))


def truth(addr, point="opt", force=False):
    """the true source's capture at the point: {"F", "flags", "name", "code", ...} (cached)"""
    pt, d = where(point)
    p = d / ("%s.pkl" % addr)
    if p.exists() and not force:
        return pickle.load(open(p, "rb"))
    b = rcprint.truth_cap(addr)
    if not b or not b.get("F") or not b.get("ins"):
        return None
    if "code" not in b:
        b["code"], _e = rcprint.objcode(b["text"], b["flags"], b["name"])
    F = rcil0.capture(b["text"], b["flags"], point=pt)["funcs"].get(b["name"])
    r = {"addr": addr, "flags": b["flags"], "name": b["name"], "code": b["code"], "ins": b["ins"], "F": F}
    d.mkdir(parents=True, exist_ok=True)
    pickle.dump(r, open(p, "wb"))
    return r


def source(F, point):
    """the list to print: the compiler's changes up to the point undone"""
    return rcun.undo(F) if point == "opt" else F


def table(F):
    """symbol -> rows that define it, symbol -> rows that read it (a store through it reads it)"""
    D, U = collections.defaultdict(list), collections.defaultdict(list)

    def walk(x, i, d):
        if not isinstance(x, dict):
            return
        if x.get("sym"):
            (D if d and x["k"] in (1, 2) else U)[x["sym"]].append(i)
        for k in ("base", "index"):
            walk(x.get(k), i, False)
    for i, r in enumerate(F["rows"]):
        if r["fl"] & 1:
            for x in r.get("src") or []:
                walk(x, i, False)
            for x in r.get("dst") or []:
                walk(x, i, True)
    return D, U


def singles(F):
    """[(definition without numbers, symbol)] of the scalar variables with one definition and one use"""
    D, U = table(F)
    c, out = rcprint.Canon(F), []
    for x, (_k, _t, r) in zip(c.lines, c.out):
        d = (r.get("dst") or [None])[0] if r else None
        s = d.get("sym") if d and d["k"] in (1, 2) else None
        q = F["syms"].get(s) or {}
        if q.get("kind") in (3, 4) and len(D[s]) == 1 and len(U[s]) == 1 and d["cls"] in (1, 2, 5) and d["size"] in (1, 2, 4, 8):
            out.append((re.sub(r"\b[PG]\d+", lambda m: m.group()[0], bare(x)), s))
    return out


def pairs(F):
    """[(definition without numbers, ("row", number))] of the values that go into a variable, or a part of one, are read once
    and are replaced in the same block: `x = x & C; x = x | D`"""
    c, out, open_, made = rcprint.Canon(F), [], {}, {}
    text = {r["i"]: re.sub(r"\b[PG]\d+", lambda m: m.group()[0], bare(x)) for x, (_k, _t, r) in zip(c.lines, c.out) if r}

    def reads(x, top=True):
        if isinstance(x, dict):
            if x.get("sym") and not (top and x.get("k") == 3):
                yield x["sym"]
            for k in ("base", "index"):
                yield from reads(x.get(k), False)
    for r in F["rows"]:
        if r["kind"] == 0x19:
            open_ = {}
        if not r["fl"] & 1:
            continue
        for x in r.get("src") or []:
            for s in reads(x):
                if s in open_:
                    open_[s][1] += 1
        for x in r.get("dst") or []:
            if x["k"] == 6:
                for s in reads(x):
                    if s in open_:
                        open_[s][1] += 1
                continue
            s = x.get("sym")
            if s in open_ and open_[s][1] == 1 and open_[s][0] in text:
                out.append((text[open_[s][0]], ("row", open_[s][0])))
            open_.pop(s, None)
            q = (r.get("src") or [{}])[0]
            op = made.get(q.get("sym")) if r["op"] == 0x510 and q.get("k") == 1 else r["op"]
            made[s] = r["op"]
            if x["k"] == 2 and x["cls"] in (1, 2, 5) and x["size"] in (1, 2, 4, 8) and op not in (None, 0x545, 0x510, 0x511):
                open_[s] = [r["i"], 0]
    return out


def lost(F, G):
    """variables of the list F with one definition and one use that the list G, compiled from its text, no longer has.
    GoptSingleUseCopyProp moves such a value to its use, but its candidates are collected once, before its first run:
    where the variable had a second reading or definition then, or did not exist yet, it stays"""
    have, out = collections.Counter(x for x, _s in singles(G)), set()
    for x, s in singles(F):
        if have[x]:
            have[x] -= 1
        else:
            out.add(s)
    have = collections.Counter(x for x, _s in pairs(G))
    for x, s in pairs(F):
        if have[x]:
            have[x] -= 1
        else:
            out.add(s)
    return out


def trip(addr, point="opt"):
    """one round trip; after the optimizer every form of the flow is tried, the first that gives the code is kept,
    else the one with the fewest different instructions; values the compiler moved to their only use are kept apart in a
    second text"""
    d = truth(addr, point)
    if not d or not d["F"]:
        return None
    best, seen = None, set()

    def better(r):
        nonlocal best
        if best is None or (r.get("code") or False, -r.get("rows", 1 << 20)) > (best.get("code") or False, -best.get("rows", 1 << 20)):
            best = r
    for form in FORMS if point != "first" else FORMS[:1]:
        keep = set()
        for _n in range(4):
            r = one_form(addr, d, point, form, seen, keep)
            if r is None:
                break
            G = r.pop("list", None)
            better(r)
            more = lost(d["F"], G) - keep if G and point == "opt" and not r.get("code") else set()
            if not more:
                break
            keep = keep | more
        if best and (best.get("code") or r and r.get("unsup")):
            break
    return best


def one_form(addr, d, point, form, seen, keep=()):
    pt, dr = where(point)
    res = {"addr": addr, "nstm": len(rcprint.Canon(d["F"]).lines), "form": form}
    try:
        R = [dict(r, keep=1) if ("row", r["i"]) in keep else r for r in d["F"]["rows"]] if keep else d["F"]["rows"]
        S = source(dict(d["F"], rows=R, keep=keep), point)
        if keep:
            S, res["keep"] = dict(S, keep=keep), len(keep)
        text = Printer(S, form=form).text()
    except Unsupported as e:
        res["unsup"] = str(e)
        return res
    if text in seen:
        return None
    seen.add(text)
    res["text"] = text
    c = rcil0.capture(text, d["flags"], point=pt)
    G = c["funcs"].get("rt_fn")
    if G is None:
        out = [x for x in (c["out"] or "").splitlines() if "error" in x]
        res["err"] = (out or [(c["out"] or "")[-200:]])[0][-200:]
        return res
    res["list"] = G
    A, B = rcprint.Canon(d["F"]).lines, rcprint.Canon(G).lines
    res["stm"] = A == B
    if A != B:
        res["diff"] = [x for x in difflib.unified_diff(A, B, lineterm="", n=0) if x[:3] not in ("---", "+++") and x[:2] != "@@"][:60]
    code, _e = rcprint.objcode(text, d["flags"], "rt_fn")
    res["code"] = rcprint.same_code(d["code"], code)
    if not res["code"] and code and d["code"]:
        x, y = rcprint.dis(d["code"]), rcprint.dis(code)
        dl = [z for z in difflib.unified_diff(x, y, lineterm="", n=0) if z[:3] not in ("---", "+++") and z[:2] != "@@"]
        res["rows"], res["asm"] = len(dl), dl[:30]
    return res


def bare(x):
    """a statement without the numbers of variables / labels and without 0x512, the wrapper the optimizer puts around
    loads while it works (Canonicalize .. CleanUp)"""
    while "op_512(" in x:
        i = x.index("op_512(")
        j, n = i + 7, 1
        while j < len(x) and n:
            n += {"(": 1, ")": -1}.get(x[j], 0)
            j += 1
        x = x[:i] + x[i + 7:j - 1] + x[j:]
    return re.sub(r"\b[VL]\d+", lambda m: m.group()[0], x)


def passes(addr):
    """for every line of the wanted (optimized) list that the printed text does not end with: the pass that took it away.
    -> [(pass or "text", wanted line, [new lines of that step])]"""
    import rcfork
    d = truth(addr, "opt")
    p = where("opt")[1] / ("%s.json" % addr)
    r = json.loads(p.read_text(encoding="utf-8"))
    if not r.get("text") or r.get("err"):
        return []
    want = rcprint.Canon(d["F"]).lines
    skip = re.compile(r"memset|freemem|InDPStub|BvAlloc|HshInit|GoptList|security|IsHuge|WorthIt|WorthGlob|SearchCmovs|GrInit")
    pts, names = rcfork.callees("GlobalOptimize")
    S = [(names.get(w, w), F) for w, F in rcfork.steps(r["text"], d["flags"], "rt_fn",
                                                       routines=[x for x in pts if not skip.search(x)])]
    cnt = [collections.Counter(bare(x) for x in rcprint.Canon(F).lines) for _w, F in S]
    if not cnt:
        return []
    need, out = collections.Counter(bare(x) for x in want), []
    for w, n in need.items():
        if cnt[-1][w] >= n:
            continue
        i = max((i for i in range(len(cnt)) if cnt[i][w] >= n), default=None)
        if i is None:
            new = cnt[0] - need
            out.append(("text", w, [x for x in new][:3]))
        else:
            out.append((S[i + 1][0], w, [x for x in (cnt[i + 1] - cnt[i])][:3]))
    return out


def one_passes(addr):
    try:
        return addr, passes(addr)
    except Exception as e:                                       # noqa: BLE001
        return addr, [("bug", "%s: %s" % (type(e).__name__, str(e)[:120]), [])]


def cmd_passes(a):
    names, _pt, _n = args(a)
    A = []
    for nm in names:
        if nm.startswith("0x"):
            A.append(nm)
            continue
        for q in rcprint.sample(nm):
            p = where("opt")[1] / ("%s.json" % q)
            if p.exists() and json.loads(p.read_text(encoding="utf-8")).get("diff"):
                A.append(q)
    fn, ln, t0 = collections.Counter(), collections.Counter(), time.time()
    with concurrent.futures.ProcessPoolExecutor(2) as ex, open(where("opt")[1] / "passes.txt", "w", encoding="utf-8") as h:
        for addr, L in ex.map(one_passes, A):
            for w, x, new in L:
                h.write("%s | %s | %s | %s\n" % (addr, w, x, " ;; ".join(new)))
                ln[w] += 1
            for w in {w for w, _x, _n in L}:
                fn[w] += 1
            h.flush()
    print("%d functions, %.0f s" % (len(A), time.time() - t0))
    for w, n in fn.most_common(40):
        print("%4d functions %5d lines  %s" % (n, ln[w], w))


def one(a):
    addr, point = a
    try:
        return trip(addr, point)
    except Exception as e:                                       # a printer bug must not stop the run
        return {"addr": addr, "bug": "%s: %s" % (type(e).__name__, str(e)[:160])}


def args(a):
    point, n, names = "opt", None, []
    it = iter(a)
    for x in it:
        if x == "--point":
            point = next(it)
        elif x == "--n":
            n = int(next(it))
        else:
            names.append(x)
    return names, point, n


def cmd_rt(a):
    names, point, n = args(a)
    _pt, dr = where(point)
    dr.mkdir(parents=True, exist_ok=True)
    run, t0 = time.strftime("%m-%d %H:%M:%S"), time.time()
    with concurrent.futures.ProcessPoolExecutor(2) as ex, open(dr / "hist.jsonl", "a", encoding="utf-8") as h:
        for nm in names:
            for r in ex.map(one, [(x, point) for x in rcprint.sample(nm)[:n]]):
                if r is not None:
                    (dr / ("%s.json" % r["addr"])).write_text(json.dumps(r), encoding="utf-8")
                    h.write(json.dumps({"run": run, "s": nm, "a": r["addr"],
                                        "r": "".join(k[0] if r.get(k) else "-" for k in ("stm", "code"))}) + "\n")
    print("done, %.0f s" % (time.time() - t0), flush=True)
    cmd_table(a)
    cmd_cmp(a)


def cmd_cmp(a):
    names, point, _n = args(a)
    runs = {}
    for l in open(where(point)[1] / "hist.jsonl", encoding="utf-8"):
        d = json.loads(l)
        if d["s"] in names:
            runs.setdefault(d["run"], {})[d["a"]] = d["r"]
    if len(runs) < 2:
        return
    y = runs.popitem()[1]
    x = {}
    for d in runs.values():
        x.update(d)
    for k, w in ((1, "code"), (0, "list")):
        for nm, f in (("lost", lambda p, q: p != "-" and q == "-"), ("gained", lambda p, q: p == "-" and q != "-")):
            z = [q for q in y if q in x and f(x[q][k], y[q][k])]
            print("%s %s %d: %s" % (w, nm, len(z), " ".join(z[:14])))


def cmd_table(a):
    names, point, _n = args(a)
    tot, why, ex = collections.Counter(), collections.Counter(), {}
    for nm in names:
        c = collections.Counter()
        for q in rcprint.sample(nm):
            p = where(point)[1] / ("%s.json" % q)
            if not p.exists():
                continue
            r = json.loads(p.read_text(encoding="utf-8"))
            c["n"] += 1
            for k in ("unsup", "err", "bug"):
                if r.get(k):
                    c[k] += 1
                    w = k + ": " + re.sub(r"^.*?error", "error", r[k])[:110]
                    why[w] += 1
                    ex.setdefault(w, q)
            c["stm"] += bool(r.get("stm"))
            c["code"] += bool(r.get("code"))
            c["code_not_stm"] += bool(r.get("code") and not r.get("stm"))
            c["stm_not_code"] += bool(r.get("stm") and not r.get("code"))
        tot.update(c)
        print(nm, dict(c))
    print("total", dict(tot))
    for w, n in why.most_common(40):
        print("%4d  %s  e.g. %s" % (n, w, ex[w]))


def cmd_show(a):
    names, point, _n = args(a)
    d = truth(names[0], point)
    print("\n".join(rcprint.Canon(d["F"]).lines))
    r = trip(names[0], point)
    print(r.get("text", ""))
    for k in ("unsup", "err", "stm", "code", "rows"):
        if k in r:
            print(k, "=", r[k])
    print("\n".join(r.get("diff", [])))
    print("\n".join(r.get("asm", [])))


if __name__ == "__main__":
    a = sys.argv[1:]
    if not a:
        print(__doc__)
    else:
        {"rt": cmd_rt, "table": cmd_table, "show": cmd_show, "cmp": cmd_cmp, "passes": cmd_passes}[a[0]](a[1:])
