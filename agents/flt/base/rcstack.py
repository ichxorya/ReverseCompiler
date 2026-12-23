"""rcstack.py - the compiler's frame-slot decision (StackPack) recorded from the running compiler, an exact model of
it, and the inverse: what a source must change so that two locals swap their places in the frame.

The rule, read from the compiler's own code (rc_passes.md section 9), in short:
  1. every local that lives in memory is a stack element; the list is kept sorted by SIZE ascending, inside one size
     by REFERENCE COUNT descending (count = operand references in the instruction stream at that moment; an element
     moves in front of another one only when its count gets strictly larger)
  2. elements are coloured in list order: an element joins the LAST created colour it fits (size <= 2 * the colour's
     size, lifetimes do not overlap), else it opens a new colour
  3. if the locals need more than 128 bytes the colours are sorted by DENSITY = count * 1000 / size (integer),
     descending, with the compiler's own quicksort (not stable: ties depend on the whole array)
  4. frame space is handed out in that order, lowest offset first, each colour aligned

  rcstack.py ADDR|- [--src FILE] [--flags "..."] [--fn S] show            elements, colours, offsets
  rcstack.py ADDR ... check                                              model against the compiler
  rcstack.py ADDR ... swap NAME1 NAME2 [--max K]                          smallest count changes that swap the two
Records are cached in runs/stack/.
"""
import hashlib
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
from rcpath import ROOT  # noqa: E402

CACHE = ROOT / "runs" / "stack"


def record(src, flags, timeout=900):
    import rcil
    import rctrace
    t = rctrace.Tracer()
    il = rcil.IL(t)
    out = []
    depth = {}

    def bv(p):
        """sparse bit vector -> sorted list of set bit numbers"""
        res = []
        if not p:
            return res
        try:
            n = t.u32(p)
            guard = 0
            while n and guard < 4096:
                base, lo, hi, nxt = t.u32(n), t.u32(n + 4), t.u32(n + 8), t.u32(n + 0xc)
                v = lo | (hi << 32)
                for k in range(64):
                    if v >> k & 1:
                        res.append(base + k)
                n = nxt
                guard += 1
        except MemoryError:
            pass
        return sorted(res)

    def fname():
        try:
            f = t.u32(t.tls() + 0xdccc)
            return t.cstr(t.u32(t.u32(f) + 4), 300)
        except Exception:
            return "?"

    def elements(this):
        els = []
        p = t.u32(this + 0x1c)
        inter = t.u32(this + 0xc)
        guard = 0
        while p and guard < 20000:
            b = t.mem(p, 0x48)
            cls = b[8]
            d = il.sym(p)
            idx = int.from_bytes(b[0x40:0x44], "little", signed=True)
            e = {"p": p, "cls": cls, "f9": b[9], "f10": b[10], "size": int.from_bytes(b[0x24:0x28], "little"),
                 "count": int.from_bytes(b[0x3c:0x40], "little"), "idx": idx,
                 "name": d["name"] or "t%d" % d["id"], "id": d["id"], "fe": int.from_bytes(b[4:8], "little"),
                 "f44": b[0x44]}
            if inter and idx >= 0:
                try:
                    e["inter"] = bv(t.u32(inter + idx * 4))
                except MemoryError:
                    e["inter"] = []
            els.append(e)
            p = int.from_bytes(b[0x34:0x38], "little")
            guard += 1
        return els

    def colors(this):
        n = t.u32(this + 0x28)
        base = t.u32(this + 4)
        res = []
        for i in range(n):
            b = t.mem(base + i * 0x1c, 0x1c)
            w = [int.from_bytes(b[k:k + 4], "little", signed=True) for k in range(0, 0x18, 4)]
            res.append({"members": bv(w[0] & 0xffffffff), "size": w[2], "count": w[3], "pre": w[4], "align": w[5],
                        "gs": b[0x18]})
        return res

    def c_enter(t_, c):
        this = c.ecx
        rec = {"fn": fname(), "this": this, "pack": t.u8(this + 0x14), "nparam": None}
        try:
            rec["elements"] = elements(this)
        except MemoryError:
            rec["elements"] = []
        out.append(rec)
        depth[t.tid] = 0
        return this

    def c_leave(t_, c, this):
        if not out:
            return
        rec = out[-1]
        try:
            rec["nparam"] = t.u32(this + 0x2c)
            rec["final"] = colors(this)
            offs = {}
            for e in rec["elements"]:
                if e["cls"] == 4 and e["fe"]:
                    offs[e["idx"]] = t.i32(e["fe"] + 0x18)
                else:
                    offs[e["idx"]] = t.i32(e["p"] + 0x2c)
            rec["offs"] = offs
        except MemoryError:
            pass

    def q_enter(t_, c):
        d = depth.get(t.tid, 0)
        depth[t.tid] = d + 1
        if d == 0 and out:
            rec = out[-1]
            try:
                rec["presort"] = colors(c.ecx)
                rec["sort"] = [t.i32(c.esp + 4), t.i32(c.esp + 8), t.i32(c.esp + 12)]
            except MemoryError:
                pass
        return d

    def q_leave(t_, c, d):
        depth[t.tid] = d or 0

    t.on("StackPack::ColorStackElements", enter=c_enter, leave=c_leave)
    t.on("StackPack::QSortColors", enter=q_enter, leave=q_leave)
    r = t.run(src, list(flags), timeout=timeout)
    for rec in out:
        rec.pop("this", None)
        for e in rec.get("elements", []):
            e.pop("p", None)
            e.pop("fe", None)
    return {"rc": r.get("rc"), "recs": out, "err": (r.get("err") or "")[-400:] if r.get("rc") else ""}


def records(src, flags, fn=None, fresh=False):
    CACHE.mkdir(parents=True, exist_ok=True)
    h = hashlib.sha1(("s1 " + " ".join(flags) + "\0" + src).encode("utf-8", "replace")).hexdigest()[:16]
    f = CACHE / (h + ".json")
    if f.exists() and not fresh:
        d = json.loads(f.read_text(encoding="utf-8"))
    else:
        d = record(src, flags)
        f.write_text(json.dumps(d), encoding="utf-8")
    recs = d.get("recs") or []
    if fn:
        recs = [r for r in recs if fn in r.get("fn", "")]
    if not recs:
        return None, d
    return max(recs, key=lambda r: len(r.get("elements", []))), d


# ---------------------------------------------------------------- the model
def qsort(cols, lo, hi, direction=1):
    """the compiler's own quicksort over colour records (dicts with size / count / gs), in place"""
    while lo < hi:
        mid = (hi + lo) // 2 if (hi + lo) >= 0 else -((-(hi + lo)) // 2)
        cols[lo], cols[mid] = cols[mid], cols[lo]
        last = lo
        for i in range(lo + 1, hi + 1):
            piv, cand = cols[lo], cols[i]
            move = False
            if piv["gs"] == cand["gs"]:
                dc = _div(cand["count"] * 1000, cand["size"])
                dp = _div(piv["count"] * 1000, piv["size"])
                move = dp != dc and dp < dc
            elif piv["gs"] < cand["gs"]:
                move = direction == 0
            else:
                move = direction != 0
            if move:
                last += 1
                cols[last], cols[i] = cols[i], cols[last]
        cols[lo], cols[last] = cols[last], cols[lo]
        qsort(cols, lo, last - 1, direction)
        lo = last + 1


def _div(a, b):
    """C integer division (truncating)"""
    if b == 0:
        return 0
    q = abs(a) // abs(b)
    return q if (a >= 0) == (b > 0) else -q


def density(c):
    return _div(c["count"] * 1000, c["size"])


def sort_model(rec, counts=None):
    """the colour order after the sort, from the recorded pre-sort colours; counts = {colour number: new count}
    -> list of pre-sort colour numbers in final order"""
    pre = rec.get("presort")
    if pre is None:
        return None
    cols = [dict(c, n=i) for i, c in enumerate(pre)]
    for i, v in (counts or {}).items():
        cols[i]["count"] = v
    lo, hi, direction = rec["sort"]
    qsort(cols, lo, hi, direction)
    return [c["n"] for c in cols]


def order_of(cols_pre, cols_final):
    """map the recorded final colours onto the pre-sort ones by their member sets"""
    key = {}
    for i, c in enumerate(cols_pre):
        key[tuple(c["members"])] = i
    return [key.get(tuple(c["members"])) for c in cols_final]


def color_of(rec, name):
    """pre-sort colour number that holds the element called `name` (substring match on the element name)"""
    els = [e for e in rec["elements"] if name in e["name"]]
    if not els:
        return None, None
    e = min(els, key=lambda x: len(x["name"]))
    src = rec.get("presort") or rec.get("final") or []
    for i, c in enumerate(src):
        if e["idx"] in c["members"]:
            return i, e
    return None, e


def show(rec, limit=400):
    els = rec["elements"]
    by = {e["idx"]: e for e in els}
    print("function %s: %d stack elements, packing %s, %d parameter slots" % (
        rec["fn"][:80], len(els), "on" if not rec.get("pack") else "off (no lifetime sharing)", rec.get("nparam") or 0))
    offs = {int(k): v for k, v in (rec.get("offs") or {}).items()}
    fin = rec.get("final") or []
    pre = rec.get("presort")
    print("  sorted: %s" % ("yes, range %s" % rec.get("sort") if pre is not None else "no (locals <= 128 bytes)"))
    for n, c in enumerate(fin[:limit]):
        ms = [by[m] for m in c["members"] if m in by]
        o = offs.get(c["members"][0]) if c["members"] else None
        print("  colour %3d off %6s size %5d align %2d count %4d density %6d%s : %s" % (
            n, "%#x" % o if o is not None and o >= 0 else o, c["size"], c["align"], c["count"], density(c),
            " gs %d" % c["gs"] if c["gs"] else "",
            ", ".join("%s(%d B x%d)" % (m["name"][:28], m["size"], m["count"]) for m in ms)[:150]))


def check(rec):
    ok = True
    els = rec["elements"]
    # 1. list order: size ascending, inside a size count descending
    bad = 0
    for a, b in zip(els, els[1:]):
        if a["size"] > b["size"] or (a["size"] == b["size"] and a["count"] < b["count"]):
            bad += 1
    print("  element list sorted by size, then count: %s (%d of %d neighbours out of order)" % (
        "yes" if not bad else "NO", bad, max(0, len(els) - 1)))
    ok &= not bad
    # 2. quicksort
    if rec.get("presort") is not None:
        want = order_of(rec["presort"], rec["final"])
        got = sort_model(rec)
        same = want == got
        print("  colour order after the sort, model = compiler: %s (%d colours)" % ("yes" if same else "NO", len(got)))
        if not same:
            for i, (w, g) in enumerate(zip(want, got)):
                if w != g:
                    print("    first difference at position %d: compiler %s, model %s" % (i, w, g))
                    break
        ok &= same
    # 3. offsets ascending in colour order
    offs = {int(k): v for k, v in (rec.get("offs") or {}).items()}
    seq = [offs.get(c["members"][0]) for c in rec.get("final", [])[(rec.get("nparam") or 0):] if c["members"]]
    mono = all(a is not None and b is not None and a < b for a, b in zip(seq, seq[1:]))
    print("  offsets rise in colour order: %s" % ("yes" if mono else "NO"))
    ok &= mono
    return ok


def swap(rec, n1, n2, kmax=6):
    """smallest changes of the two colours' counts that put them in the other order"""
    c1, e1 = color_of(rec, n1)
    c2, e2 = color_of(rec, n2)
    if c1 is None or c2 is None:
        print("  not found:", n1 if c1 is None else n2)
        return []
    pre = rec.get("presort")
    if pre is None:
        print("  no sort in this function (locals <= 128 bytes): the order is the colour creation order")
        return []
    base = sort_model(rec)
    first = base.index(c1) < base.index(c2)
    print("  %s: colour %d (count %d, size %d, density %d), %s: colour %d (count %d, size %d, density %d); now %s first"
          % (e1["name"][:30], c1, pre[c1]["count"], pre[c1]["size"], density(pre[c1]),
             e2["name"][:30], c2, pre[c2]["count"], pre[c2]["size"], density(pre[c2]),
             e1["name"][:30] if first else e2["name"][:30]))
    res = []
    for d1 in range(-kmax, kmax + 1):
        for d2 in range(-kmax, kmax + 1):
            if not d1 and not d2:
                continue
            a, b = pre[c1]["count"] + d1, pre[c2]["count"] + d2
            if a < 1 or b < 1:
                continue
            o = sort_model(rec, {c1: a, c2: b})
            if (o.index(c1) < o.index(c2)) != first:
                moved = sum(1 for x, y in zip(o, base) if x != y)
                res.append((abs(d1) + abs(d2), moved, d1, d2))
    res.sort()
    for cost, moved, d1, d2 in res[:12]:
        print("    count %+d on %s, %+d on %s -> swapped; %d colour positions change in all" % (
            d1, e1["name"][:24], d2, e2["name"][:24], moved))
    if not res:
        print("    no count change up to +-%d swaps them" % kmax)
    return res


def main(argv):
    if len(argv) < 1:
        print(__doc__)
        return 2
    addr, src, flags, fn, fresh = argv[0], None, None, None, False
    rest, i = [], 1
    kmax = 6
    while i < len(argv):
        a = argv[i]
        if a == "--src":
            src = Path(argv[i + 1]).read_text(encoding="utf-8"); i += 1
        elif a == "--flags":
            flags = argv[i + 1].split(); i += 1
        elif a == "--fn":
            fn = argv[i + 1]; i += 1
        elif a == "--max":
            kmax = int(argv[i + 1]); i += 1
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
    rec, d = records(src, flags, fn, fresh)
    if d.get("rc"):
        print("compile failed:", d.get("err"))
    if rec is None:
        print("no stack packing recorded (%d functions)" % len(d.get("recs") or []))
        return 1
    cmd = rest[0] if rest else "show"
    if cmd == "show":
        show(rec)
    elif cmd == "check":
        print("function %s" % rec["fn"][:90])
        return 0 if check(rec) else 1
    elif cmd == "swap":
        swap(rec, rest[1], rest[2], kmax)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
