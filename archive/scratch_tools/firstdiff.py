"""firstdiff.py SAMPLE... [--ver SUFFIX] [--show N] [--only CLASS]: for each non-exact function of the benchmark
results, the first differing place of the best candidate that is not a register save / restore, with a crude class.
The first place in instruction order is the best single hint at the root cause: later places are often its cascade."""
from rcpath import in_project  # noqa: E402
import sys, json, re, collections
import rcdec, rcbench, rccmp
args = [a for a in sys.argv[1:] if not a.startswith("--")]
opt = lambda k, d: sys.argv[sys.argv.index(k) + 1] if k in sys.argv else d
ver = opt("--ver", ""); show = int(opt("--show", "1")); only = opt("--only", None)
samples = [a for a in args if a not in (ver, str(show), only)]
REG = re.compile(r"\b(r(?:[abcd]x|[sd]i|[sb]p|8|9|1[0-5])[dwb]?|e(?:[abcd]x|[sd]i|[sb]p)|[abcd][xlh]|[sd]il?|[sb]pl?|xmm\d+)\b")
SAVE = re.compile(r"^(push R|pop R|mov (qword ptr )?\[rsp[^\]]*\], R|mov R, (qword ptr )?\[rsp[^\]]*\]|movaps (xmmword ptr )?\[rsp[^\]]*\], R|"
                  r"movaps R, (xmmword ptr )?\[rsp[^\]]*\]|sub rsp, \w+|add rsp, \w+|lea R, \[rsp[^\]]*\]|mov rsp, R|mov R, rsp)$")
nr = lambda k: REG.sub("R", k.replace("rsp", "\0")).replace("\0", "rsp")
def is_save(g, o):
    return all(SAVE.match(nr(x.key)) for x in list(g) + list(o))
def cls(tag, g, o):
    if tag == "target": return "target"
    if not g: return "only_ours"
    if not o: return "only_game"
    gk = [x.key for x in g]; ok = [x.key for x in o]
    if len(g) == len(o):
        if [nr(k) for k in gk] == [nr(k) for k in ok]: return "reg"
        if [x.mn for x in g] == [x.mn for x in o]: return "operand"
    if sorted(gk) == sorted(ok): return "order"
    if sorted(nr(k) for k in gk) == sorted(nr(k) for k in ok): return "order+reg"
    gm = collections.Counter(x.mn for x in g); om = collections.Counter(x.mn for x in o)
    if not (gm - om): return "ours_more"
    if not (om - gm): return "game_more"
    return "stream"
tot = collections.Counter(); by = collections.defaultdict(collections.Counter); lines = []
for s in samples:
    for l in open(in_project("runs/rcbench_%s%s.jsonl") % (s, ("_" + ver) if ver else ""), encoding="utf-8"):
        r = json.loads(l)
        if r.get("status") != "ok" or not r.get("best_rows"):
            continue
        a = r["addr"]; opts = dict(r.get("best_opts") or {})
        if "flip" in opts: opts["flip"] = [tuple(x) for x in opts["flip"]]
        try:
            t, d = rcdec.decompile(a, opts)
            G = rccmp.game(d.va, d.fn.size)
            res = rccmp.compile_and_compare(t, rcbench.flag_sets_of(a, G)[0], d.va, d.fn.size)
        except Exception as e:
            tot["error"] += 1; continue
        if not res.get("ok"):
            tot["compile"] += 1; continue
        idx = {x.addr: k for k, x in enumerate(res["G"])}
        places = [(tag, g, o) for tag, g, o in res["diff"]]
        real = [p for p in places if not is_save(p[1], p[2])]
        nsave = len(places) - len(real)
        if not real:
            c = "save_only"; tot[c] += 1; by[s][c] += 1
            lines.append((s, a, r["size"], res["rows"], len(places), nsave, c, -1, "", "")); continue
        if "--noreg" in sys.argv:
            # a register difference at one place is the effect of a different instruction stream elsewhere (the
            # allocator's priorities follow the whole lifetime): classify by the first place that is not one
            nreg = [p for p in real if cls(*p) != "reg"]
            if not nreg:
                c = "reg_only"; tot[c] += 1; by[s][c] += 1
                tag, g, o = real[0]
                lines.append((s, a, r["size"], res["rows"], len(places), nsave, c, idx.get(g[0].addr, -1) if g else -1,
                              "; ".join(x.key for x in g[:5])[:110], "; ".join(x.key for x in o[:5])[:110])); continue
            real = nreg
        for j, (tag, g, o) in enumerate(real[:max(show, 1)]):
            c = cls(tag, g, o)
            if j == 0:
                tot[c] += 1; by[s][c] += 1
            pos = idx.get(g[0].addr, -1) if g else -1
            lines.append((s, a, r["size"], res["rows"], len(places), nsave, c, pos,
                          "; ".join(x.key for x in g[:5])[:110], "; ".join(x.key for x in o[:5])[:110]))
print("first non-save place, class counts:", dict(tot.most_common()))
for s in samples: print("  %-5s %s" % (s, dict(by[s].most_common())))
for (s, a, size, rows, np_, ns, c, pos, g, o) in lines:
    if only and c != only: continue
    print("%-4s %s %4dB rows %3d places %2d (save %d) %-9s @%d | G: %s | O: %s" % (s, a, size, rows, np_, ns, c, pos, g, o))
