"""vocab.py ADDR.. | @LIST.json  from=FILE.jsonl [out=NAME] [rounds=10] [procs=1]
Is the true form already in the reader's vocabulary?  (Gemini's test, hub 3741.)
The reader's alternatives are applied to its best text, judged NOT by the bytes but by the distance of the optimizer's
result list to that of the TRUE source.  That distance adds up over the places, so two changes that only help together are
found one by one.  Distance 0 / exact code reached = the forms exist and the search misses them (coupled changes);
stuck above 0 = the lines left over are forms no alternative makes.  A test, never a source of rules."""
import os as _o, sys as _s; _s.path.insert(0, _o.path.join(_o.path.dirname(_o.path.dirname(_o.path.abspath(__file__))), _o.environ.get("RC_CODE", "rc"))); from rcpath import in_project; _here = _o.path.dirname(_o.path.abspath(__file__))  # noqa: E401,E402,E702
import sys, re, json, time, collections, difflib
from pathlib import Path
R = Path(__file__).resolve().parents[1] / "rc"
import rcil0, rcprint, rcfix, rcread, rcbatch, rclow  # noqa: E402

_T = re.compile(r":[suf]?(\d+)\b")
_O = re.compile(r"([-+*&|^]|<<|>>)[us][1248]\b")


def through(lines):
    """`q = p + c` with one definition: the accesses are written with p and the sum, marked as going through a named
    base; at which byte of the object q stands is not in the code"""
    D = collections.Counter(m.group(1) for x in lines for m in [re.match(r"(V\d+):\w+ = ", x)] if m)
    B = {}
    for x in lines:
        m = re.match(r"(V\d+):[su]8 = \(([PV]\d+):[su]8 \+ #(\d+)\)$", x)
        if m and D[m.group(1)] == 1 and D[m.group(2)] <= 1:
            B[m.group(1)] = (m.group(2), int(m.group(3)))
    if not B:
        return lines
    out = []
    for x in lines:
        m = re.match(r"(V\d+):[su]8 = \(([PV]\d+):[su]8 \+ #(\d+)\)$", x)
        if m and m.group(1) in B:
            out.append("base = %s" % m.group(2))
            continue
        for v, (q, c) in B.items():
            x = re.sub(r"\(%s:[su]8 \+ #(\d+)\)" % v, lambda m: "(%s~ + #%d)" % (q, c + int(m.group(1))), x)
            x = re.sub(r"\[%s:[su]8\]" % v, "[(%s~ + #%d)]" % (q, c), x)
        out.append(x)
    return out


def norm(lines):
    """statement texts without names, signs that do not count, and spelling of a constant subtraction"""
    out = []
    lines = through(lines)
    for x in lines:
        if x.endswith(":") and x[:1] == "L":
            continue
        if "cmpf" not in x:
            x = re.sub(r"ifN?\s*\(", "if (", x)
        x = _O.sub(r"\1", x)
        if "==" in x or "!=" in x:
            x = x.replace("cmpu(", "cmp(").replace("cmps(", "cmp(")
        x = re.sub(r":[su](\d)\b", r":\1", x)
        x = re.sub(r"- #(\d+)", r"+ #-\1", x)
        x = re.sub(r"\bV\d+(\+\d+)?", "V", x)
        x = re.sub(r"@\d+", "@", x)
        x = re.sub(r"\bG\d+", "G", x)
        x = re.sub(r"\bL\d+", "L", x)
        out.append(x)
    return out


def dist(T, G):
    """lines only one of the two has, then the order"""
    a, b = collections.Counter(T), collections.Counter(G)
    m = sum((a - b).values()) + sum((b - a).values())
    s = sum(j2 - j1 + i2 - i1 for t, i1, i2, j1, j2 in difflib.SequenceMatcher(None, T, G, autojunk=False).get_opcodes() if t != "equal")
    return (m, s)


def lists(texts, flags, per=40):
    """normal lists of many texts, compiled together"""
    res = [None] * len(texts)
    for k in range(0, len(texts), per):
        part = list(enumerate(texts[k:k + per]))
        while part:
            head, seen, P = [], set(), []
            for _n, x in part:
                h, b = rcbatch.parts(x)
                for ln in h:
                    if ln not in seen:
                        seen.add(ln)
                        head.append(ln)
                P.append(rcbatch._EXT.sub(lambda m, b=b: "extern " if ";" in b[m.end():].split("\n", 1)[0] else "", b))
            buf = ["\n".join(head)]
            at, line = [], buf[0].count("\n") + 2
            for n, b in enumerate(P):
                s = "namespace N%d_ {\n%s\n}" % (n, b)
                at.append((line, line + s.count("\n")))
                line += s.count("\n") + 1
                buf.append(s)
            c = rcil0.capture("\n".join(buf) + "\n", flags, point="GlobalOptimize:leave", only=lambda nm: "rt_fn@N" in nm)
            got = 0
            for nm, F in c["funcs"].items():
                m = re.search(r"rt_fn@N(\d+)_@", nm if isinstance(nm, str) else nm[0])
                if m and F:
                    got += 1
                    try:
                        res[k + part[int(m.group(1))][0]] = norm(rcprint.Canon(F).lines)
                    except Exception:
                        pass
            if got:
                break
            bad = set()
            for ln in (c["out"] or "").splitlines():
                m = re.search(r"\((\d+)\) : (?:fatal )?error", ln)
                if m:
                    q = int(m.group(1))
                    bad |= {i for i, (lo, hi) in enumerate(at) if lo <= q <= hi}
            if not bad:
                break
            part = [p for i, p in enumerate(part) if i not in bad]
    return res


def axes(addr, T, flags):
    """the lifter's open points, judged by the true list -> (distance, text, choices, texts tried)"""
    L0 = rclow.Lift(addr, {})
    A = {k: list(v) for k, v in rclow.axes(L0).items()}
    A["whole"], A["known"] = ["", "1"], ["", "1"]
    cur = {k: v[0] for k, v in A.items()}
    seen = {}

    def judge(Q):
        todo = {}
        for q in Q:
            k = json.dumps(q, sort_keys=True)
            if k not in seen:
                try:
                    todo[k] = rcread.made(addr, q, A, L0)
                except Exception:
                    seen[k] = ((1 << 20, 0), None, q)
        X = sorted(set(todo.values()))
        D = dict(zip(X, [dist(T, g) if g is not None else (1 << 20, 0) for g in lists(X, flags)]))
        for k, t in todo.items():
            seen[k] = (D[t], t, json.loads(k))
        return [seen[json.dumps(q, sort_keys=True)] for q in Q]
    best = judge([cur])[0]
    for _ in range(3):
        R = judge([dict(cur, **{k: v}) for k in A for v in A[k] if v != cur[k]])
        good = sorted([r for r in R if r[0] < best[0]], key=lambda r: r[0])
        if not good:
            break
        new = dict(good[0][2])
        for r in good[1:]:
            d = {k: v for k, v in r[2].items() if v != cur[k]}
            if all(new[k] == cur[k] for k in d):
                new.update(d)
        best = min([judge([new])[0], good[0]], key=lambda r: r[0])
        cur = dict(best[2])
    return best[0], best[1], {k: v for k, v in best[2].items() if v != A[k][0]}, len(seen)


def reach(a):
    addr, text, size, rounds = a
    t0 = time.time()
    d = rcfix.truth(addr, "opt")
    if not d or not d["F"]:
        return {"addr": addr, "err": "no true list"}
    flags, va = d["flags"], int(addr, 16)
    T = norm(rcprint.Canon(d["F"]).lines)
    G = lists([text], flags)[0]
    if G is None:
        return {"addr": addr, "err": "no list of the text"}
    first, how, tried, seen = dist(T, G), [], 0, {text}
    cur, st = first, rcread.Src(text)
    try:
        c2, t2, q2, n2 = axes(addr, T, flags)
        tried += n2
        if c2 < cur:
            cur, st, how = c2, rcread.Src(t2), ["lifter " + " ".join("%s=%s" % kv for kv in q2.items())]
    except rclow.Unsupported:
        pass
    for _r in range(rounds):
        if cur[0] == 0 and cur[1] == 0:
            break
        C = []
        for kind, name, f in rcread.alternatives(st):
            try:
                o = f(st)
            except Exception:
                continue
            if o is not None and o.text() not in seen and not rcbatch.grown(o.text()):      # repeated "inline all": lines without end
                seen.add(o.text())
                C.append((kind, name, f, o))
        L = lists([c[3].text() for c in C], flags)
        tried += len(C)
        D = [dist(T, x) if x is not None else (1 << 20, 0) for x in L]
        good = sorted([i for i in range(len(C)) if D[i] < cur], key=lambda i: D[i])
        if not good:
            break
        best, bs, bh = D[good[0]], C[good[0]][3], [C[good[0]][1]]
        J, x, nm = [], st, []
        for i in good[:12]:                                 # the places add up: take all that help, one behind the other
            try:
                o = C[i][2](x)
            except Exception:
                continue
            if o is not None:
                x, nm = o, nm + [C[i][1]]
                J.append((x, list(nm)))
        for (o, n), g in zip(J, lists([j[0].text() for j in J], flags)):
            if g is not None and dist(T, g) < best:
                best, bs, bh = dist(T, g), o, n
        cur, st, how = best, bs, how + bh
    G = lists([st.text()], flags)[0] or []
    r = rcbatch.run([(1, st.text(), va, size)], flags)[1]
    a, b = collections.Counter(T), collections.Counter(G)
    return {"addr": addr, "size": size, "first": first, "last": cur, "rows": r.get("rows"), "ok": bool(r.get("ok")), "how": how, "tried": tried,
            "want": list((a - b).elements()), "have": list((b - a).elements()), "text": st.text(), "flags": flags, "sec": round(time.time() - t0, 1)}


def safe(a):
    try:
        return reach(a)
    except Exception as e:
        return {"addr": a[0], "err": "%s: %s" % (type(e).__name__, str(e)[:200])}


def main(a):
    o = dict(x.split("=", 1) for x in a if "=" in x)
    A = [x for x in a if "=" not in x and x[0] != "@"]
    for x in a:
        if x[0] == "@":
            A += json.load(open(x[1:]))
    B = {}
    for l in open(o["from"], encoding="utf-8"):
        r = json.loads(l)
        if r.get("text"):
            B[r["addr"]] = r
    J = [(x, B[x]["text"], B[x]["size"], int(o.get("rounds", 10))) for x in (A or B) if x in B and (A or (B[x].get("rows", B[x].get("best_rows")) or 0) > 0)]
    if "out" in o and Path(in_project("runs/low/%s.jsonl") % o["out"]).exists():     # goes on where it was stopped
        D = {json.loads(l)["addr"] for l in open(in_project("runs/low/%s.jsonl") % o["out"], encoding="utf-8")}
        J = [j for j in J if j[0] not in D]
    import heavy
    from concurrent.futures import ProcessPoolExecutor
    if len(J) > 20:
        heavy.turn()
    out = open(in_project("runs/low/%s.jsonl") % o["out"], "a", encoding="utf-8", newline="\n") if "out" in o else None
    with ProcessPoolExecutor(int(o.get("procs", 1))) as ex:
        for r in ex.map(safe, J, chunksize=1):
            if out:
                out.write(json.dumps(r) + "\n"); out.flush()
            if "err" in r:
                print(r["addr"], r["err"]); continue
            print("%s %4d B  distance %s -> %s  rows %s  %d texts %.0f s  %s" % (r["addr"], r["size"], tuple(r["first"]), tuple(r["last"]), r["rows"], r["tried"], r["sec"], "; ".join(r["how"])[:160]), flush=True)
            if len(J) <= 6 or "full" in o:
                for x in r["want"][:14]:
                    print("     want", x[:150])
                for x in r["have"][:14]:
                    print("     have", x[:150])


if __name__ == "__main__":
    main(sys.argv[1:])
