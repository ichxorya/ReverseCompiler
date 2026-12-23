"""tt.py ADDR [FILE.jsonl] [rows] [true] [text]: what the vocabulary test left: want / have, the text it ended with (without its head), the flat text of the
true list, the rows of both.  No walk: it reads the stored result."""
import sys as _s, pathlib as _p; _R = _p.Path(__file__).resolve().parents[3]; _s.path[:0] = [str(_R / "rc"), str(_R / "scripts")]; from rcpath import in_project; _here = str(_R / "scripts")  # noqa: E401,E402,E702
import sys, json, re
from pathlib import Path
import rcfix, rcbatch
W = in_project("runs/low/")
def body(t):
    return t[t.index("rt_fn(") - 20:]
def rows(t, va, size, fl):
    q = rcbatch.run([(1, t, va, size)], fl)[1]
    s = lambda i: "%x %-7s %s" % (i.addr & 0xffff, i.mn, i.ops)
    for tag, G, O in q.get("diff", []):
        for g in G: print("  G ", s(g)[:100])
        for o in O: print("  O ", s(o)[:100])
    print("rows", q.get("rows"), (q.get("err") or "")[:300])
if __name__ == "__main__":
    A = sys.argv[1:]
    f = next((x for x in A if x.endswith(".jsonl")), "voc1.jsonl")
    opt = [x for x in A if x in ("rows", "true", "text", "first")] or ["rows", "true", "text"]
    B = [json.loads(l) for l in open(f if "/" in f else W + f, encoding="utf-8")]
    for a in [x for x in A if x.startswith("0x")]:
        r = [r for r in B if r["addr"] == a and r.get("text")][-1]
        print("=" * 20, a, r["size"], "B  first", r["first"], "last", r["last"], "rows", r["rows"], "flags", " ".join(r["flags"]))
        print("how:", "; ".join(r["how"]))
        for x in r["want"]: print("   want", x[:170])
        for x in r["have"]: print("   have", x[:170])
        if "text" in opt: print(body(r["text"]))
        if "rows" in opt: rows(r["text"], int(a, 16), r["size"], r["flags"])
        if "true" in opt:
            T = rcfix.trip(a, "opt")
            if T and T.get("text"):
                print("---- from the true list: code equal", T.get("code")); print(body(T["text"]))
