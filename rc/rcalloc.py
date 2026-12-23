"""rcalloc.py - the compiler's symbol-number timeline for one function: every SymAlloc / SymFree of the running
compiler with the pass that asked for it.

Why: the optimizer orders the operands of commutative operations (scalar chains and SSE intrinsics) by a key whose
tie-break is a hash of SYMBOL NUMBERS (rcchain.py, rc_passes.md section 8). A number is a slot in a pool of 32 that
its class took when the pool was created, and freed register-class temporaries are handed out again, so a number
says how many symbols of which class were asked for before - by the reader, by each inline expansion, by each
optimizer pass. This tool records that history, so an operand-order difference can be traced to the allocation
that would have to move.

  rcalloc.py ADDR|- [--src FILE] [--flags "..."] [--fn S] sum            events per pass and class, pools
  rcalloc.py ADDR ... who N [N ...]                                       who asked for these symbol numbers, when
  rcalloc.py ADDR ... range LO HI                                         the allocations of a number range
Records are cached in runs/alloc/ (key: flags + source).
"""
import hashlib
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
from rcpath import ROOT  # noqa: E402

CACHE = ROOT / "runs" / "alloc"
# passes whose entry and exit bracket the allocations (innermost wins); 0x.. = names that are not unique
PASSES = ["ReadFunction", "InlineInlinee", "GlobalOptimize", "0x10065b40", "0x1008b970", "OptFuncExpr",
          "GoptSingleUseCopyProp", "GoptReverseCopyProp", "GoptCanonicalize", "HshBuildTable", "GoptRebuildSdsu",
          "GoptDeadStores", "GoptLocalCopyPropagation", "Vectorize_Finish", "Lower", "Peeps", "NColor", "Schedule",
          "LateGlobalOptimize", "dop2_PreLowerGlobalOpts", "dop2_InitialOptsAndSetup"]
ALIAS = {"0x10065b40": "SsaOptimize", "0x1008b970": "SsaOptimize2"}


def record(src, flags, timeout=1800):
    import rctrace
    t = rctrace.Tracer()
    ev, names = [], {}
    stack, group, seq, inl = {}, {}, [0], {}
    pend, symname = {}, {}                  # symbols whose name is read when their pass ends; event index -> name

    def flush(tid):
        for i, sp in pend.pop(tid, []):
            try:
                fe = t.u32(sp + 4)
                if fe:
                    x = t.cstr(t.u32(fe + 4), 120)
                    if x and all(32 < ord(ch) < 127 for ch in x):
                        symname[i] = x
            except MemoryError:
                pass

    def fname():
        try:
            f = t.u32(t.tls() + 0xdccc)
            return t.cstr(t.u32(t.u32(f) + 4), 300)
        except Exception:
            return "?"

    def mk(name, idx):
        def enter(t_, c):
            st = stack.setdefault(t.tid, [])
            if name == "ReadFunction" and not any(x[0] == 0 for x in st):
                seq[0] += 1
                group[t.tid] = seq[0]
                inl[t.tid] = 0
            n = 0
            if name == "InlineInlinee":
                inl[t.tid] = inl.get(t.tid, 0) + 1
                n = inl[t.tid]
            st.append((idx, n))
            return len(st)

        def leave(t_, c, saved):
            st = stack.get(t.tid) or []
            while len(st) >= (saved or 1):
                st.pop()
            if t.tid in pend:
                flush(t.tid)
            if name == "ReadFunction" and not any(x[0] == 0 for x in st):
                names[group.get(t.tid, 0)] = fname()
        return enter, leave

    for i, nm in enumerate(PASSES):
        try:
            e, l = mk(nm, i)
            t.on(int(nm, 16) if nm.startswith("0x") else nm, enter=e, leave=l)
        except Exception as x:                                # a name this build does not have
            sys.stderr.write("no hook %s: %s\n" % (nm, x))

    def a_enter(t_, c):
        return c.ecx & 0xff

    def a_leave(t_, c, cls):
        try:
            num = t.u32(c.eax + 0x20)
        except MemoryError:
            return
        st = stack.get(t.tid) or []
        ph = st[-1][0] if st else -1
        n = 0
        for idx, k in reversed(st):
            if k:
                n = k
                break
        if st and cls in (4, 5, 7):             # named symbols (locals, parameters, globals): name read at pass end
            pend.setdefault(t.tid, []).append((len(ev), c.eax))
        ev.append((group.get(t.tid, 0), "A", cls, num, ph, n))

    def f_enter(t_, c):
        try:
            b = t.mem(c.ecx, 0x24)
        except MemoryError:
            return None
        st = stack.get(t.tid) or []
        ev.append((group.get(t.tid, 0), "F", b[8], int.from_bytes(b[0x20:0x24], "little"), st[-1][0] if st else -1, 0))
        return None

    t.on("SymAlloc", enter=a_enter, leave=a_leave)
    t.on("SymFree", enter=f_enter)
    r = t.run(src, list(flags), timeout=timeout)
    for tid in list(pend):
        flush(tid)
    return {"rc": r.get("rc"), "ev": ev, "names": {str(k): v for k, v in names.items()},
            "nm": {str(k): v for k, v in symname.items()},
            "err": (r.get("err") or "")[-400:] if r.get("rc") else ""}


def records(src, flags, fn=None, fresh=False):
    """-> (name, events of that function [(kind, class, number, pass, inline ordinal)], whole record)"""
    CACHE.mkdir(parents=True, exist_ok=True)
    h = hashlib.sha1(("a3 " + " ".join(flags) + "\0" + src).encode("utf-8", "replace")).hexdigest()[:16]
    f = CACHE / (h + ".json")
    if f.exists() and not fresh:
        d = json.loads(f.read_text(encoding="utf-8"))
    else:
        d = record(src, flags)
        f.write_text(json.dumps(d), encoding="utf-8")
    by = {}
    for g, k, cls, num, ph, n in d["ev"]:
        by.setdefault(g, []).append((k, cls, num, ph, n))
    if not by:
        return None, [], d
    if fn:
        gs = [g for g in by if fn in d["names"].get(str(g), "")]
        g = max(gs, key=lambda x: len(by[x])) if gs else None
    else:
        g = max(by, key=lambda x: len(by[x]))
    return (d["names"].get(str(g), "?") if g is not None else None), by.get(g, []), d


def records_named(src, flags, fn=None, fresh=False):
    """records() plus the names of the reader's / inliner's symbols -> (name, events, [name or None per event], d)"""
    name, ev, d = records(src, flags, fn, fresh)
    if name is None:
        return None, [], [], d
    g0 = next((int(g) for g, v in d["names"].items() if v == name and
               sum(1 for e in d["ev"] if e[0] == int(g)) == len(ev)), None)
    nm = d.get("nm") or {}
    out = [nm.get(str(i)) for i, e in enumerate(d["ev"]) if e[0] == g0]
    return name, ev, out, d


def pname(i):
    if i < 0:
        return "-"
    return ALIAS.get(PASSES[i], PASSES[i])


def first_alloc(ev):
    """{number: (event index, class, pass, inline ordinal)} of the FIRST allocation of each number"""
    out = {}
    for i, (k, cls, num, ph, n) in enumerate(ev):
        if k == "A" and num not in out:
            out[num] = (i, cls, ph, n)
    return out


def summary(ev):
    cnt, re_, pools = {}, {}, {}
    seen = set()
    for k, cls, num, ph, n in ev:
        if k != "A":
            continue
        key = (pname(ph), cls)
        if num in seen:
            re_[key] = re_.get(key, 0) + 1
        else:
            cnt[key] = cnt.get(key, 0) + 1
            seen.add(num)
            pools.setdefault(cls, []).append(num & ~31)
    print("  %-26s %5s %9s %9s" % ("pass", "class", "new", "reused"))
    for key in sorted(set(cnt) | set(re_)):
        print("  %-26s %5d %9d %9d" % (key[0], key[1], cnt.get(key, 0), re_.get(key, 0)))
    for cls in sorted(pools):
        b = []
        for x in pools[cls]:
            if not b or b[-1] != x:
                b.append(x)
        print("  class %d: %d pools, numbers %d..%d" % (cls, len(b), min(b), max(b) + 31))


def main(argv):
    if len(argv) < 2:
        print(__doc__)
        return 2
    addr, src, flags, fn, fresh = argv[0], None, None, None, False
    rest, i = [], 1
    while i < len(argv):
        a = argv[i]
        if a == "--src":
            src = Path(argv[i + 1]).read_text(encoding="utf-8"); i += 1
        elif a == "--flags":
            flags = argv[i + 1].split(); i += 1
        elif a == "--fn":
            fn = argv[i + 1]; i += 1
        elif a == "--fresh":
            fresh = True
        else:
            rest.append(a)
        i += 1
    if addr != "-":
        import rcwhy
        dsrc, dfl = rcwhy.draft_of("0x%x" % int(addr, 16))
        src, flags = src or dsrc, flags or dfl
    flags = flags or ["/O2"]
    name, ev, d = records(src, flags, fn, fresh)
    if d.get("rc"):
        print("compile failed:", d.get("err"))
    print("function %s: %d events (%d in the whole file)" % ((name or "?")[:90], len(ev), len(d["ev"])))
    cmd = rest[0] if rest else "sum"
    if cmd == "sum":
        summary(ev)
    elif cmd == "who":
        fa = first_alloc(ev)
        for s in rest[1:]:
            n = int(s)
            hits = [(i, e) for i, e in enumerate(ev) if e[2] == n]
            print("  %d: %s" % (n, "; ".join("#%d %s cls %d %s%s" % (
                i, e[0], e[1], pname(e[3]), " inline %d" % e[4] if e[4] else "") for i, e in hits[:6]) or "never"))
    elif cmd == "range":
        lo, hi = int(rest[1]), int(rest[2])
        fa = first_alloc(ev)
        for n in range(lo, hi + 1):
            if n in fa:
                i, cls, ph, k = fa[n]
                print("  %d: #%d cls %d %s%s" % (n, i, cls, pname(ph), " inline %d" % k if k else ""))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
