"""placecensus.py SAMPLE... [--top N]: over the best candidates of all non-exact functions, every differing place
that is neither a register save nor a pure register renaming, reduced to a signature (registers by width class,
memory operands by size, small immediates kept): which micro-differences are the most frequent, in how many
functions. Picks the next class rules by frequency."""
from rcpath import in_project  # noqa: E402
import sys, json, re, collections
import rcdec, rcbench, rccmp
args = [a for a in sys.argv[1:] if not a.startswith("--")]
top = int(sys.argv[sys.argv.index("--top") + 1]) if "--top" in sys.argv else 45
samples = [a for a in args if a != str(top)]
R64 = r"r(?:[abcd]x|[sd]i|[sb]p|8|9|1[0-5])"; R32 = r"e(?:[abcd]x|[sd]i|[sb]p)|r(?:8|9|1[0-5])d"
R16 = r"[abcd]x|[sd]i|[sb]p|r(?:8|9|1[0-5])w"; R8 = r"[abcd][lh]|[sd]il|[sb]pl|r(?:8|9|1[0-5])b"
REGS = [(re.compile(r"\b(?:%s)\b" % R32), "E"), (re.compile(r"\b(?:%s)\b" % R8), "B"), (re.compile(r"\bxmm\d+\b"), "X"),
        (re.compile(r"\b(?:%s)\b" % R64), "R"), (re.compile(r"\b(?:%s)\b" % R16), "W")]
MEM = re.compile(r"\[[^\]]*\]")
IMM = re.compile(r"\b0x[0-9a-f]+\b|\b\d+\b")
def ab(k):
    k = k.replace("rsp", "\0")
    k = MEM.sub(lambda m: "[S]" if "\0" in m.group(0) else ("[G]" if "rip" in m.group(0) else "[M]"), k)
    for rx, t in REGS: k = rx.sub(t, k)
    k = k.replace("\0", "rsp")
    def imm(m):
        v = int(m.group(0), 0)
        return m.group(0) if v in (0, 1, 2, 4, 8, 0xff, 0xffffffff, 0xffffffffffffffff, 0xfffffffffffffffe) else "I"
    return IMM.sub(imm, k)
SAVE = re.compile(r"^(push R|pop R|mov (qword ptr )?\[S\], R|mov R, (qword ptr )?\[S\]|movaps (xmmword ptr )?\[S\], X|"
                  r"movaps X, (xmmword ptr )?\[S\]|sub rsp, \w+|add rsp, \w+|lea R, \[S\]|mov rsp, R|mov R, rsp)$")
sig = collections.Counter(); fns = collections.defaultdict(set); nplaces = collections.Counter(); ex = {}
nf = 0
for s in samples:
    for l in open(in_project("runs/rcbench_%s.jsonl") % s, encoding="utf-8"):
        r = json.loads(l)
        if r.get("status") != "ok" or not r.get("best_rows"):
            continue
        a = r["addr"]; opts = dict(r.get("best_opts") or {})
        if "flip" in opts: opts["flip"] = [tuple(x) for x in opts["flip"]]
        try:
            t, d = rcdec.decompile(a, opts)
            G = rccmp.game(d.va, d.fn.size)
            res = rccmp.compile_and_compare(t, rcbench.flag_sets_of(a, G)[0], d.va, d.fn.size)
        except Exception:
            continue
        if not res.get("ok"):
            continue
        nf += 1
        for tag, g, o in res["diff"]:
            ga = [ab(x.key) for x in g]; oa = [ab(x.key) for x in o]
            if all(SAVE.match(k) for k in ga + oa):
                nplaces["save/frame"] += 1; continue
            if ga == oa:
                nplaces["register only"] += 1; continue
            if tag == "target":
                nplaces["jump target"] += 1; continue
            gc = collections.Counter(ga); oc = collections.Counter(oa)
            go = sorted((gc - oc).elements()); oo = sorted((oc - gc).elements())
            if not go and not oo:
                nplaces["order only"] += 1; key = ("ORDER", tuple(sorted(set(ga)))[:3] if len(ga) <= 3 else ("...",))
                sig[("order only", "")] += 1; fns[("order only", "")].add(a); continue
            nplaces["stream"] += 1
            if len(go) > 3 or len(oo) > 3:
                key = ("(%d instructions)" % len(go) if len(go) > 3 else "; ".join(go), "(%d instructions)" % len(oo) if len(oo) > 3 else "; ".join(oo))
                if len(go) > 3 and len(oo) > 3: key = ("(large)", "(large)")
            else:
                key = ("; ".join(go), "; ".join(oo))
            sig[key] += 1; fns[key].add(a); ex.setdefault(key, a)
print("functions %d; places by kind: %s" % (nf, dict(nplaces.most_common())))
print("%4s %3s  %-58s | %s" % ("n", "fn", "game only", "ours only"))
for key, n in sorted(sig.items(), key=lambda kv: (-len(fns[kv[0]]), -kv[1]))[:top]:
    print("%4d %3d  %-58s | %-50s %s" % (n, len(fns[key]), key[0][:58], key[1][:50], ex.get(key, "")))
