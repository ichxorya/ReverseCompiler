#!/usr/bin/env python3
"""rcdefects: what still differs in the non-exact functions of a benchmark sample, grouped into classes.

Works on any function (no true source needed; for matched functions rccat gives more: the true source line at each
place).  For every non-exact function of the result files the best candidate is produced again (rcdec with the stored
options), compiled with the stored flags and aligned with the game's instructions.  Every differing run is recorded
with a kind and a signature, and the report counts rows and functions per signature, largest first.

    kinds   reg       same instructions, only register names differ           (register allocation)
            frame     same instructions, only stack offsets / frame size differ (frame layout)
            target    same jumps or calls, only the target differs             (a consequence of other differences)
            operand   same mnemonics, another operand shape                    (width, addressing mode, constant)
            stream    other instructions                                        (the source makes other code)
    signature   the mnemonics on both sides with the operands reduced to their class: r8 r16 r32 r64 xmm,
                [stk] for a stack slot, [mem] for other memory, imm, sym for a relocated target

    python rc/rcdefects.py run SAMPLE[,SAMPLE...] [--procs 2]     -> runs/defects_<first sample>.jsonl
    python rc/rcdefects.py report SAMPLE [--top 40] [--kind stream] [--ex 2]
    python rc/rcdefects.py show SAMPLE ADDR                      the candidate text and its differing places
"""
import collections
import concurrent.futures
import json
import re
import sys
from pathlib import Path

from rcpath import ROOT  # noqa: E402
OUT = ROOT / "runs"

R64 = "rax rbx rcx rdx rsi rdi rbp rsp r8 r9 r10 r11 r12 r13 r14 r15".split()
R32 = "eax ebx ecx edx esi edi ebp esp r8d r9d r10d r11d r12d r13d r14d r15d".split()
R16 = "ax bx cx dx si di bp sp r8w r9w r10w r11w r12w r13w r14w r15w".split()
R8 = "al bl cl dl sil dil bpl spl r8b r9b r10b r11b r12b r13b r14b r15b ah bh ch dh".split()
REGCLASS = {}
for _n, _l in (("r64", R64), ("r32", R32), ("r16", R16), ("r8", R8)):
    for _r in _l:
        REGCLASS[_r] = _n
_TOK = re.compile(r"[A-Za-z_?@$][A-Za-z0-9_?@$.]*|0x[0-9a-fA-F]+|\d+")


def opclass(ops):
    """the operand text with every operand reduced to its class"""
    out = []
    for o in [x.strip() for x in ops.split(",")] if ops else []:
        m = re.search(r"\[(.*)\]", o)
        if m:
            inner = m.group(1)
            sz = o.split("ptr")[0].strip() + " " if "ptr" in o else ""
            if re.search(r"\brsp\b", inner):
                out.append(sz + "[stk]")
            elif re.search(r"\brip\b", inner) or not any(t in REGCLASS for t in _TOK.findall(inner)):
                out.append(sz + "[glob]")
            else:
                n = sum(1 for t in _TOK.findall(inner) if t in REGCLASS)
                sc = "*" if "*" in inner else ""
                out.append(sz + "[mem%d%s]" % (n, sc))
            continue
        if o in REGCLASS:
            out.append(REGCLASS[o])
        elif re.fullmatch(r"[xy]mm\d+", o):
            out.append("xmm")
        elif re.fullmatch(r"-?(0x[0-9a-fA-F]+|\d+)", o):
            out.append("imm")
        else:
            out.append("sym")
    return ", ".join(out)


def _blank(text, what):
    if what == "reg":
        return _TOK.sub(lambda m: REGCLASS.get(m.group(0), "xmm" if re.fullmatch(r"[xy]mm\d+", m.group(0))
                                               else m.group(0)), text)
    if what == "frame":
        t = re.sub(r"\[rsp[^\]]*\]", "[stk]", text)
        return re.sub(r"^(sub|add) rsp, .*$", r"\1 rsp, N", t)
    return text


def kind_of(G, O):
    """kind of one differing run (game instructions, ours)"""
    gt = ["%s %s" % (g.mn, g.ops) for g in G]
    ot = ["%s %s" % (o.mn, o.ops) for o in O]
    if [g.mn for g in G] != [o.mn for o in O]:
        return "stream"
    if all(g.mn.startswith("j") or g.mn == "call" for g in G):
        return "target"
    if [_blank(t, "frame") for t in gt] == [_blank(t, "frame") for t in ot]:
        return "frame"
    if [_blank(t, "reg") for t in gt] == [_blank(t, "reg") for t in ot]:
        return "reg"
    if [_blank(_blank(t, "frame"), "reg") for t in gt] == [_blank(_blank(t, "frame"), "reg") for t in ot]:
        return "reg+frame"
    return "operand"


def _job(r):
    import rccmp
    import rcdec
    a = r["addr"]
    o = dict(r.get("best_opts") or {})
    if "flip" in o:
        o["flip"] = [tuple(f) for f in o["flip"]]
    try:
        text = rcdec.decompile(a, o)[0]
        res = rccmp.compile_and_compare(text, r["flags"].split(), int(a, 16), r["size"])
    except Exception as e:                                   # noqa: BLE001
        return {"addr": a, "size": r["size"], "err": "%s %s" % (type(e).__name__, e)}
    if not res["ok"]:
        return {"addr": a, "size": r["size"], "err": "nobuild"}
    runs = []
    for _tag, G, O in res["diff"]:
        runs.append({"kind": kind_of(G, O),
                     "g": ["%s %s" % (g.mn, g.ops) for g in G], "o": ["%s %s" % (x.mn, x.ops) for x in O],
                     "sg": ["%s %s" % (g.mn, opclass(g.ops)) for g in G],
                     "so": ["%s %s" % (x.mn, opclass(x.ops)) for x in O],
                     "at": ("%#x" % G[0].addr) if G else None})
    return {"addr": a, "size": r["size"], "rows": res["rows"], "n": r.get("n"), "runs": runs, "text": text}


def run(samples, procs=2):
    R = []
    for s in samples:
        R += [json.loads(l) for l in (OUT / ("rcbench_%s.jsonl" % s)).read_text(encoding="utf-8").split("\n")
              if l.strip()]
    R = [r for r in R if r["status"] == "ok" and r["best_rows"] > 0]
    out = OUT / ("defects_%s.jsonl" % samples[0])
    with open(out, "w", encoding="utf-8") as f, concurrent.futures.ProcessPoolExecutor(procs) as ex:
        for d in ex.map(_job, R):
            f.write(json.dumps(d) + "\n")
    print("functions %d -> %s" % (len(R), out))


def load(sample):
    return [json.loads(l) for l in (OUT / ("defects_%s.jsonl" % sample)).read_text(encoding="utf-8").split("\n")
            if l.strip()]


def report(sample, top=40, kind=None, ex=2):
    D = [d for d in load(sample) if "runs" in d]
    kr, kf = collections.Counter(), collections.Counter()
    for d in D:
        seen = set()
        for r in d["runs"]:
            n = max(len(r["g"]), len(r["o"]))
            kr[r["kind"]] += n
            seen.add(r["kind"])
        for k in seen:
            kf[k] += 1
    print("%d non-exact functions, %d differing rows" % (len(D), sum(kr.values())))
    for k, n in kr.most_common():
        print("  %-10s %6d rows in %4d functions" % (k, n, kf[k]))
    mix = collections.Counter(" + ".join(sorted({r["kind"] for r in d["runs"]})) for d in D)
    print("functions by the kinds they still have: " + "; ".join("%s: %d" % kv for kv in mix.most_common(8)))
    sig = collections.Counter()
    fns = collections.defaultdict(set)
    exa = collections.defaultdict(list)
    for d in D:
        for r in d["runs"]:
            if kind and r["kind"] != kind:
                continue
            key = (r["kind"], " ; ".join(r["sg"][:5]), " ; ".join(r["so"][:5]))
            sig[key] += max(len(r["g"]), len(r["o"]))
            fns[key].add(d["addr"])
            if len(exa[key]) < ex:
                exa[key].append((d["addr"], " ; ".join(r["g"][:5])[:110], " ; ".join(r["o"][:5])[:110]))
    print("signatures (rows, functions): game | ours")
    for key, n in sorted(sig.items(), key=lambda kv: (-len(fns[kv[0]]), -kv[1]))[:top]:
        print("%4d rows %3d fn  %-8s %s  |  %s" % (n, len(fns[key]), key[0], key[1][:90] or "-", key[2][:90] or "-"))
        for a, g, o in exa[key]:
            print("        %s  %s  |  %s" % (a, g or "-", o or "-"))


def show(sample, addr):
    for d in load(sample):
        if d["addr"] == addr:
            print(d.get("text") or d.get("err"))
            for r in d.get("runs", []):
                print("-- %s at %s" % (r["kind"], r["at"]))
                for t in r["g"]:
                    print("   game  " + t)
                for t in r["o"]:
                    print("   ours  " + t)
            return
    print("not in the result file (exact, or not in the sample)")


def main(argv):
    def opt(k, d=None):
        return argv[argv.index(k) + 1] if k in argv else d
    if len(argv) >= 2 and argv[0] == "run":
        run(argv[1].split(","), int(opt("--procs", 2)))
    elif len(argv) >= 2 and argv[0] == "report":
        report(argv[1], int(opt("--top", 40)), opt("--kind"), int(opt("--ex", 2)))
    elif len(argv) >= 3 and argv[0] == "show":
        show(argv[1], argv[2])
    else:
        print(__doc__)


if __name__ == "__main__":
    main(sys.argv[1:])
