"""themecensus.py SAMPLE...: per non-exact function, the themes of its differing places (after dropping register
renamings, saves / frame and alignment padding): in how many functions a theme occurs, and for how many it is the
SOLE blocker (all remaining places belong to it): the direct gain estimate of fixing that theme."""
from rcpath import in_project  # noqa: E402
import sys, json, re, collections
import rcdec, rcbench, rccmp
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
samples = [a for a in sys.argv[1:] if not a.startswith("--")]
THEMES = [("const in register", re.compile(r"^(xor [EBRW], [EBRW]|mov [EBRW], (0|1|2|4|8|I|0x\w+)|or [ER], 0xffffffff\w*|xorps X, X)$")),
          ("register copy", re.compile(r"^(mov [ERBW], [ERBW]|movaps X, X|movss X, X|movsd X, X)$")),
          ("address (lea)", re.compile(r"^lea ")),
          ("load", re.compile(r"^(mov|movss|movsd|movaps|movups|movzx|movsx|movsxd|movdqa|movdqu|movq|movd) [ERBWX], .*\[[MG]\]$")),
          ("store", re.compile(r"^(mov|movss|movsd|movaps|movups|movdqa|movdqu|movq|movd|and|or|add|sub|inc|dec|xor) .*\[[MG]\], ")),
          ("stack slot", re.compile(r"\[S\]")),
          ("call", re.compile(r"^call ")),
          ("flow", re.compile(r"^(j\w+ |ret|cmov\w+ |set\w+ )")),
          ("compare", re.compile(r"^(cmp|test|comiss|ucomiss|comisd|ucomisd|bt) ")),
          ("width (movzx/movsx)", re.compile(r"^(movzx|movsx|movsxd|cdqe|cwde|cdq|cqo) ")),
          ("padding", re.compile(r"^(nop|int3)"))]
def theme(k):
    for name, rx in THEMES:
        if rx.search(k):
            return name
    return "arith/other"
occ = collections.Counter(); sole = collections.Counter(); pair = collections.Counter(); nf = 0; solefn = collections.defaultdict(list)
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
        th = set()
        for tag, g, o in res["diff"]:
            ga = [ab(x.key) for x in g]; oa = [ab(x.key) for x in o]
            if all(SAVE.match(k) for k in ga + oa) or ga == oa:
                continue
            if tag == "target":
                th.add("flow"); continue
            gc = collections.Counter(ga); oc = collections.Counter(oa)
            for k in list((gc - oc).elements()) + list((oc - gc).elements()):
                th.add(theme(k))
            if not (gc - oc) and not (oc - gc):
                th.add("order")
        th.discard("padding")
        if not th:
            th = {"registers / frame only"}
        for x in th: occ[x] += 1
        if len(th) == 1:
            x = next(iter(th)); sole[x] += 1; solefn[x].append("%s(%d)" % (a, r["best_rows"]))
        elif len(th) == 2:
            pair[tuple(sorted(th))] += 1
print("non-exact functions:", nf)
print("%-26s %6s %6s" % ("theme", "occurs", "sole"))
for k, v in occ.most_common(): print("%-26s %6d %6d   %s" % (k, v, sole[k], " ".join(solefn[k][:7])))
print("pairs:", pair.most_common(12))
