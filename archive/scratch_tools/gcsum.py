"""summary of gotocause output: python gcsum.py FILE... ; tables class x sample for the canonical and best readings"""
import sys, json, collections
recs = []
for p in sys.argv[1:]:
    recs += [json.loads(l) for l in open(p, encoding="utf-8")]
S = ["g41a", "g41b", "g41c", "g41d", "g41e", "11", "23"]
CL = ["1exit", "2thread", "3shortc", "4loop", "5shared", "6switch", "7other", "8gotoread"]
for rd in ("canon", "best"):
    rs = [r for r in recs if r["rd"] == rd]
    print("== reading %s: gotos by class (functions with one or more in brackets)" % rd)
    print("%-10s" % "class" + "".join("%11s" % s for s in S) + "%11s" % "ALL" + "%11s" % "notexact")
    for c in CL:
        row = []
        tg = tf = ng = 0
        for s in S:
            g = f = 0
            for r in rs:
                if r["s"] != s or "gotos" not in r:
                    continue
                k = sum(1 for x in r["gotos"] if x["cls"] == c)
                g += k
                f += k > 0
                if k and r["rows"] != 0:
                    ng += k
            row.append("%5d (%3d)" % (g, f))
            tg += g
            tf += f
        print("%-10s" % c + "".join("%11s" % x for x in row) + "%11s" % ("%d (%d)" % (tg, tf)) + "%11d" % ng)
    mism = [(r["addr"], r["ntext"], len(r["gotos"])) for r in rs if "gotos" in r and r["ntext"] != len(r["gotos"])]
    err = [r["addr"] for r in rs if "err" in r]
    fx = collections.Counter()
    for r in rs:
        if "gotos" not in r:
            continue
        has = len(r["gotos"]) > 0
        fx[("exact" if r["rows"] == 0 else "not", "goto" if has else "clean")] += 1
    print("functions:", dict(fx), "errors", len(err), "text/edge count mismatches", len(mism), mism[:5])
    sub = collections.Counter()
    for r in rs:
        for x in r.get("gotos", ()):
            for f in x["flags"]:
                sub[(x["cls"], f)] += 1
    print("flags per class:", sorted(sub.items()))
    print("examples:")
    for c in CL:
        ex = []
        for r in sorted(rs, key=lambda r: r["size"]):
            for x in r.get("gotos", ()):
                if x["cls"] == c:
                    ex.append("%s(%s,%dB,b%s->%s)" % (r["addr"], r["s"], r["size"], x["baddr"][-4:], x["taddr"][-4:]))
                    break
        print("  %-9s %s" % (c, " ".join(ex[:6])))
