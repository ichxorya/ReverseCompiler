"""latecen.py @LIST.json|ADDR.. [out=NAME] [text=FILE.jsonl]: which flow routines of the compiler change something in the target
function when its TRUE source is compiled (routine: calls that returned non-zero); with text= the same for our best text.
One traced compile per text; writes runs/low/NAME.jsonl"""
import os as _o, sys as _s; _s.path.insert(0, _o.path.join(_o.path.dirname(_o.path.dirname(_o.path.abspath(__file__))), _o.environ.get("RC_CODE", "rc"))); from rcpath import in_project; _here = _o.path.dirname(_o.path.abspath(__file__))  # noqa: E401,E402,E702
import sys, json, collections, os
import rctrace, rcil, rcprint, rcfix, rcread
R = ("FgTryHeadMerge FgTryTailMerge FgTryCommonTailMerge FgTryCommonHeadMerge FgCrossJumpRemove FgCompareMerge FgTryLoopInversion "
     "FgRemoveRedundantJcc FgFixJccToJcc FgAdjustJumpToExitGoto FgFixInvertedBranches FgDoHeadMerge FgCanMoveCode FgTryEpilogMerge "
     "FgCheckConditionalInversion FgBlockHasOnlyFlow FgRemoveChainCondUncondBranches FgOptimizeLabelBranch FgInvertConditional "
     "FgJumpInvert FgTailMergeWithoutCheck FgConvertTailRecursionToLoop").split()


def census(text, flags, last=True):
    t = rctrace.Tracer(); il = rcil.IL(t); C = collections.defaultdict(collections.Counter)
    def mk(n):
        def lv(t, c, saved=None):
            try: nm = t.cstr(t.u32(t.u32(il.func()) + 4), 400)
            except MemoryError: return
            C[nm][n] += (c.eax & 0xff if n in ("FgCanRemoveLabel",) else c.eax) != 0
        return lv
    for n in R: t.on(n, leave=mk(n))
    t.run(text, flags)
    return C


if __name__ == "__main__":
    A = [a for a in sys.argv[1:] if "=" not in a]; o = dict(a.split("=", 1) for a in sys.argv[1:] if "=" in a)
    A = [x for a in A for x in (json.load(open(a[1:])) if a[0] == "@" else [a])]
    out = open(in_project("runs/low/%s.jsonl") % o.get("out", "latecen"), "a", encoding="utf-8")
    for a in A:
        try:
            q = rcprint.truth_cap(a)
            C = census(q["text"], q["flags"] if "flags" in q else list(rcread.L0_flags(a)[0]))
            nm = q.get("fn") or q.get("name")
            r = {"addr": a, "all": {k: dict((x, y) for x, y in v.items() if y) for k, v in C.items()}, "name": nm}
        except Exception as e:
            r = {"addr": a, "err": "%s: %s" % (type(e).__name__, str(e)[:120])}
        out.write(json.dumps(r) + "\n"); out.flush()
        if len(A) < 9: print(json.dumps(r)[:900])
