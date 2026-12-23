"""headcen.py ADDR..: what FgDoHeadMerge 101a8480 moves when the TRUE source is compiled: the instructions of the range, in front of the compare or
between compare and jump"""
import os as _o, sys as _s; _s.path.insert(0, _o.path.join(_o.path.dirname(_o.path.dirname(_o.path.abspath(__file__))), _o.environ.get("RC_CODE", "rc"))); from rcpath import in_project; _here = _o.path.dirname(_o.path.abspath(__file__))  # noqa: E401,E402,E702
import sys, json
import rctrace, rcil, rcprint


def heads(text, flags, name):
    t = rctrace.Tracer(); il = rcil.IL(t); out = []

    def enter(t, c):
        try: nm = t.cstr(t.u32(t.u32(il.func()) + 4), 400)
        except MemoryError: return None
        if nm != name: return None
        a, jcc, at = c.ecx, t.arg(c, 0), t.arg(c, 2)
        F = il.read(); K = {r["p"]: n for n, r in enumerate(F)}
        last = t.u32(a + 0x38)
        def tx(lo, hi): return [x.split(";")[0].rstrip() for x in il.text(F[lo:hi])]
        out.append({"between": at == jcc, "cmp": "".join(tx(K[jcc] - 1, K[jcc])).strip(), "jcc": "".join(tx(K[jcc], K[jcc] + 1)).strip(),
                    "moved": tx(K[jcc] + 1, K[last] + 1), "before": tx(max(0, K[jcc] - 6), K[jcc] - 1)})
        return None
    t.on("FgDoHeadMerge", enter=enter)
    t.run(text, flags)
    return out


if __name__ == "__main__":
    for a in sys.argv[1:]:
        q = rcprint.truth_cap(a)
        print("=====", a, q.get("name"))
        for h in heads(q["text"], q["flags"], q["name"]): print("  ", "between" if h["between"] else "in front", "|", h["cmp"], "|", h["jcc"]); [print("       ", x) for x in h["moved"]]
