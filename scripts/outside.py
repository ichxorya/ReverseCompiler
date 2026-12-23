"""outside.py ADDR.. : the frame offset a refusal 'frame address outside every object' is about, the objects next to it and the
instructions that touch its neighbourhood"""
import os as _o, sys as _s; _s.path.insert(0, _o.path.join(_o.path.dirname(_o.path.dirname(_o.path.abspath(__file__))), _o.environ.get("RC_CODE", "rc"))); from rcpath import in_project; _here = _o.path.dirname(_o.path.abspath(__file__))  # noqa: E401,E402,E702
import sys

import rclow
import rcread

inobj = rclow.Lift.inobj
for a in sys.argv[1:]:
    seen = {}

    def look(self, off):
        r = inobj(self, off)
        if r is None:
            seen[off] = self
        return r
    rclow.Lift.inobj = look
    try:
        rcread.start(a)
        print(a, "has a text")
        continue
    except Exception as e:
        print("=====", a, str(e)[:80])
    finally:
        rclow.Lift.inobj = inobj
    if not seen:
        continue
    off, L = list(seen.items())[-1]
    print("  offset %d, frame %d, near objects %s, acc %s, saves %s, params %s" % (
        off, L.fn.frame, {e: n for e, n in sorted(L.objs.items()) if abs(e - off) < 160},
        {o: sorted(v) for o, v in sorted(L.acc.items()) if abs(o - off) < 64}, sorted(L.saves), [p[0] for p in L.params]))
    n = 0
    for b in L.fn.blocks:
        for k in range(b.start, b.end):
            for o in L.ins[k].ops:
                if o.k == "m":
                    s = L.soff(o, k)
                    if s is None and o.index and L.fn.rsp.get(k) is not None and o.base == "rsp":
                        s = L.fn.rsp[k] + (o.disp or 0)
                    if s is not None and abs(s - off) < 40 and n < 14:
                        n += 1
                        print("    %s  %s   [%d]" % (hex(L.ins[k].addr), L.ins[k].text.split(";")[0].strip()[:60], s))
