#!/usr/bin/env python3
"""rcprov: the provenance record.  For every emitted instruction of a compiled source: which routines of the real
compiler created its tuple and rewrote it, in order.  This is the forward walk of the compiler's decision tree for
one source; collected over many sources it is the backward index  emitted form <- derivation chains.

How (own tracer, no third-party code):
  - enter / leave hooks on the optimizer, lowering and peephole routines (rcfire.names) keep a routine stack per
    thread; a routine that got an instruction tuple in ecx or edx is checked at its return: opcode changed ->
    event "op" by that routine (inner routines report first, so the innermost holder of the tuple gets it);
  - enter hooks on the list primitives (Tuple::InsertBefore, Remove, ReplaceSrc, AppendSrc, SwapSrcs ...) give an
    event with the innermost active routine;
  - the instruction list is read (rcil) at pass boundaries: a tuple first seen there, or an opcode change no
    routine reported, is charged to the pass ("in:PASS");
  - the list at EncEmitFunc:enter is the emitted function; each of its tuples gets its chain.

    rec = record(text, flags)  ->  {"rc", "funcs": {decorated name: {"final": [(line text, [chain items])], ...}}}
    chain item: "first GlobalOptimize:enter op_52d" | "BuildAddr 52d>114" | "AppendSrc@BuildAddr" | "in:Peeps 29e>114"

CLI:  rcprov.py FILE.cpp [--flags "..."] [--name SUBSTR] [--prims] [--stack N] [--json OUT]
      rcprov.py batch SAMPLE [--limit N] [--part K/N]   true sources of a sample -> runs/prov/<addr>.json
      rcprov.py agg OUT.json [OUT2.json ...]      emitted form <- chains, with counts
      rcprov.py diff ADDR --bench NAME            true source against the reader's best candidate of a benchmark
                                                  run (runs/rcbench_NAME.jsonl): which routine went the other way
      rcprov.py census SAMPLE --bench NAME [--limit N]   the same for every non-exact function -> runs/provdiff
      rcprov.py table NAME                        the census as a table: routines on one side only, derivations
(Git Bash: prefix MSYS_NO_PATHCONV=1 when --flags is given.)
"""
import bisect
import collections
import json
import re
import sys
from pathlib import Path

import rcfire  # noqa: E402
import rcil  # noqa: E402
import rctrace  # noqa: E402

PASSES = ["GlobalOptimize", "AddrModes", "Lower", "Peeps", "Globregs", "NColor", "LoFinalLower",
          "LateGlobalOptimize", "Schedule", "LoFinalRunAtEnd"]
MUT = ["Free", "FreeList", "Unlink", "InsertBefore", "InsertAfter", "Remove", "RemoveEx", "Replace", "MoveAfter", "MoveBefore", "ReplaceSrc",
       "ReplaceDst", "ReplaceSrcMemOpt", "ReplaceDstMemOpt", "ReplaceAndUnlinkSrc", "ReplaceAndUnlinkDst", "SwapSrcs",
       "AppendSrc", "AppendDst", "PrependSrc", "PrependDst", "InsertSrc1", "InsertSrc2", "RemoveSrc", "RemoveDst",
       "InvertCBranch", "ReverseCBranch", "ChangeMbOpToOp", "ChangeToCall", "TransferSrcs", "TransferDsts"]
INSTR = {0xc, 0xe, 0xf, 0x10, 0x11, 0x12, 0x13}
FLAGS = ["/O2", "/GS-", "/MD", "/EHsc", "/GR"]
STACK = 0          # > 0: a rewriting routine is shown with that many of its callers (--stack N)


_FN = None


def caller(va):
    """name of the compiler routine whose code contains image address va (decompile index); hex when unknown"""
    global _FN
    if _FN is None:
        rows = []
        for ln in (rcfire.ROOT / "local" / "c2decomp" / "functions.tsv").read_text(encoding="utf-8").splitlines()[1:]:
            q = ln.split("\t")
            try:
                rows.append((int(q[0], 16), int(q[1]), q[2]))
            except (ValueError, IndexError):
                pass
        rows.sort()
        _FN = ([r[0] for r in rows], rows)
    i = bisect.bisect_right(_FN[0], va) - 1
    if i >= 0 and va < _FN[1][i][0] + _FN[1][i][1]:
        return _FN[1][i][2]
    return "%x" % va


def record(text, flags=None, fam=None, max_hits=6000, prims=True):
    t = rctrace.Tracer()
    il = rcil.IL(t)
    S, out, seq, last = {}, {}, [0], {}

    def fname():
        try:
            f = t.u32(t.tls() + 0xdccc)
            return f, t.cstr(t.u32(t.u32(f) + 4), 400)
        except MemoryError:
            return 0, ""

    def rec():
        f, nm = fname()
        return out.setdefault(nm, {"ev": [], "cur": {}, "first": {}, "final": None, "lines": None,
                                   "gs": {}, "removed": set(), "prev": set(), "prev_seq": 0})

    def op_of(a):
        if not a or a < 0x10000:
            return None
        try:
            b = t.mem(a + 8, 6)
        except MemoryError:
            return None
        op = int.from_bytes(b[0:4], "little")
        return op if (b[5] & 1) and b[4] in INSTR and op < 0x1000 else None

    def ev(r, *item):
        seq[0] += 1
        r["ev"].append((seq[0],) + item)

    hits = collections.Counter()
    acted = set()

    def mk(n):
        def enter(t_, c):
            stk = S.setdefault(t.tid, [])
            hits[n] += 1
            if hits[n] > max_hits and n not in acted:
                try:
                    t.disarm(n)
                except Exception:
                    pass
            held = []
            for p in (c.ecx, c.edx):
                o = op_of(p)
                if o is not None:
                    r = rec()
                    if p in r["cur"] and r["cur"][p] != o:          # changed while nobody held it
                        ev(r, "op", p, r["cur"][p], o, "?" + (" < ".join(stk[::-1][:max(1, STACK)]) if stk else ""))
                    r["cur"][p] = o
                    held.append(p)
            stk.append(n)
            return held

        def leave(t_, c, held):
            stk = S.setdefault(t.tid, [])
            while stk:
                if stk.pop() == n:
                    break
            for p in held or ():
                now = op_of(p)
                if now is None:
                    continue
                r = rec()
                if r["cur"].get(p, now) != now:
                    who = n if not STACK else " < ".join([n] + stk[::-1][:STACK])
                    ev(r, "op", p, r["cur"][p], now, who)
                    acted.add(n)
                r["cur"][p] = now
        return enter, leave

    def mkmut(short):
        def enter(t_, c):
            stk = S.get(t.tid) or []
            r = rec()
            p = c.ecx
            if short in ("Free", "FreeList"):                 # the address may come back as another tuple
                r["cur"].pop(p, None)
                r["removed"].discard(p)
                r["gs"][p] = seq[0] + 1
                return
            if short in ("Remove", "RemoveEx", "Unlink"):
                r["removed"].add(p)
            elif short in ("InsertBefore", "InsertAfter"):
                if p in r["removed"]:
                    r["removed"].discard(p)                   # a move: same tuple
                elif p not in r["prev"]:
                    r["cur"].pop(p, None)                     # enters the list: a new tuple starts here
                    r["gs"][p] = seq[0] + 1
            if stk:
                who = stk[-1]
            else:                                             # no armed routine on the stack: the primitive's caller
                try:                                          # by its return address ("~" marks this kind of name)
                    who = "~" + caller(t.u32(c.esp) - t.delta)
                except Exception:                             # noqa: BLE001
                    who = ""
            ev(r, "mut", p, short, who, c.edx)
            if stk:
                acted.add(stk[-1])
        return enter

    def snap(point, final=False):
        def h(t_, c, saved=None):
            f, nm = fname()
            if last.get(t.tid) != (f, nm):
                last[t.tid] = (f, nm)
                il.reset()
            try:
                rows = il.read(f)
            except MemoryError:
                return None
            r = rec()
            now = set()
            for row in rows:
                if not row["fl"] & 1:
                    continue
                p, o = row["p"], row["op"]
                now.add(p)
                if p not in r["prev"] and r["gs"].get(p, -1) <= r["prev_seq"]:
                    r["gs"][p] = r["prev_seq"] + 1            # appeared in this pass, no insert seen
                    r["cur"].pop(p, None)
                seq[0] += 1
                r["first"].setdefault(p, []).append((seq[0], point, o))
                if p in r["cur"] and r["cur"][p] != o:
                    ev(r, "op", p, r["cur"][p], o, "in:" + point.split(":")[0])
                r["cur"][p] = o
            r["prev"], r["prev_seq"] = now, seq[0]
            if final:
                r["final"] = rows
                r["lines"] = il.text(rows)
            return None
        return h

    armed = 0
    for n in rcfire.names(fam):
        if n in PASSES or n == "EncEmitFunc":
            continue
        try:
            e, lv = mk(n)
            t.on(n, enter=e, leave=lv)
            armed += 1
        except Exception:
            pass
    if prims:
        for m in MUT:
            try:
                t.on("Tuple::" + m, enter=mkmut(m))
            except Exception:
                pass
    t.on("GlobalOptimize", enter=snap("GlobalOptimize:enter"), leave=snap("GlobalOptimize:leave"))
    for pn in PASSES[1:]:
        e, lv = mk(pn)
        t.on(pn, enter=e, leave=lv)
        t.on(pn, enter=lambda t_, c: 1, leave=snap(pn + ":leave"))
    t.on("EncEmitFunc", enter=snap("EncEmitFunc:enter", final=True))
    res = t.run(text, flags or FLAGS)
    funcs = {}
    for nm, r in out.items():
        if not r["final"]:
            continue
        by_p = collections.defaultdict(list)
        for e in r["ev"]:
            by_p[e[2]].append(e)
        ilines = [ln for ln in r["lines"] if ln.startswith("  ") and not ln.startswith("  -- ")]
        irows = [row for row in r["final"] if row["fl"] & 1]
        fin = []
        for row, ln in zip(irows, ilines):
            p = row["p"]
            g0 = r["gs"].get(p, 0)
            chain, f0 = [], None
            for s0, point, o in r["first"].get(p, ()):
                if s0 >= g0:
                    f0 = (s0, o)
                    chain.append((s0, "first %s op_%03x" % (point, o)))
                    break
            # opcode changes before the first sighting count only while they lead to the opcode seen there
            # (a tuple address is reused: an older tuple's changes must not be charged to this one)
            pre = sorted((e for e in by_p.get(p, ()) if e[1] == "op" and e[0] >= g0 and f0 and e[0] < f0[0]),
                         reverse=True)
            want, cut = (f0[1] if f0 else None), g0
            for e in pre:
                if e[4] != want:
                    cut = e[0] + 1
                    break
                want = e[3]
            for e in by_p.get(p, ()):
                if e[0] < cut:
                    continue
                if e[1] == "op":
                    chain.append((e[0], "%s %03x>%03x" % (e[5], e[3], e[4])))
                else:
                    chain.append((e[0], "%s@%s" % (e[3], e[4])))
            chain.sort()
            fin.append((ln.strip(), [c[1] for c in chain]))
        prof = collections.Counter()
        for e in r["ev"]:
            if e[1] == "op":
                prof["%s %03x>%03x" % (e[5], e[3], e[4])] += 1
            else:
                prof["%s@%s" % (e[3], e[4])] += 1
        funcs[nm] = {"final": fin, "events": len(r["ev"]), "profile": dict(prof)}
    return {"rc": res.get("rc"), "out": res.get("out"), "armed": armed, "hits": sum(hits.values()), "funcs": funcs}


def form(line):
    """emitted form of an rcil text line: opcode + operand shapes (register r, memory m, constant sign)"""
    ln = line.split("    ; line")[0]
    op, _, rest = ln.partition(" ")

    def shape(x):
        x = x.strip()
        if not x:
            return ""
        if x.startswith("#"):
            v = x[1:]
            return "#0" if v == "0" else ("#-" if v.startswith("-") else "#+")
        if x.startswith("lea["):
            inner = x[4:x.index("]")]
            return "lea[" + "+".join("C" if re.fullmatch(r"-?\d+", q) else ("r*" if "*" in q else "r")
                                     for q in inner.split("+") if q) + "]"
        if x.startswith("["):
            return "m"
        if x.startswith("@"):
            return "@"
        return "r"
    d, _, s = rest.partition("<-")
    return "%s %s <- %s" % (op, ",".join(shape(q) for q in d.split(", ") if q.strip()),
                            ",".join(shape(q) for q in s.split(", ") if q.strip()))


def brief(chain, prims=False):
    out = []
    for c in chain:
        if "@" in c and not prims:
            continue
        if c.startswith("first "):
            c = "first:" + c.split()[1].split(":")[0] + " " + c.split()[2]
        if not out or out[-1] != c:
            out.append(c)
    return out


def batch(sample, limit=None, part=None):
    """provenance of the TRUE sources of a sample (compiler input only; nothing of the reader is involved):
    runs/prov/<addr>.json, one per function with a verified text"""
    import time
    import rcbench
    import rctruth
    out = rcfire.ROOT / "runs" / "prov"
    out.mkdir(exist_ok=True)
    addrs = rcbench.sample(sample)
    if part:
        addrs = addrs[part[0]::part[1]]
    done = 0
    for a in addrs:
        f = out / (a + ".json")
        if f.exists():
            continue
        if limit is not None and done >= limit:
            break
        t0 = time.time()
        v = rctruth.verified(a)
        if not v:
            print(a, "no verified text", flush=True)
            continue
        try:
            r = record(v["text"], [x for x in v["flags"] if x != "/w"] + ["/w"])
        except Exception as e:                                 # noqa: BLE001
            print(a, "error", str(e)[:120], flush=True)
            continue
        fr = r["funcs"].get(v["name"])
        if fr is None:
            print(a, "target not in the record (rc %s)" % r["rc"], flush=True)
            continue
        f.write_text(json.dumps({"addr": a, "name": v["name"], "hits": r["hits"], "funcs": {v["name"]: fr}}),
                     encoding="utf-8")
        done += 1
        print(a, "%d instructions, %d hits, %.1f s" % (len(fr["final"]), r["hits"], time.time() - t0), flush=True)
    return done


def asm_key(line):
    """an rcil line as assembler-like text: physical registers, no symbol names, no build addresses"""
    ln = line.split("    ; line")[0]
    ln = re.sub(r"[^\s,\[\]+*]+=([a-z0-9]+)", r"\1", ln)
    ln = re.sub(r"@[0-9a-f]+", "@", ln)
    return re.sub(r"\s+", " ", ln).strip()


def sig(chain):
    """a chain without the in-place opcodes: where the tuple came from and who touched it"""
    out = []
    for c in brief(chain):
        w = c.split()
        x = w[0] + (" " + w[1] if w[0].startswith("first:") else "")
        if not out or out[-1] != x:
            out.append(x)
    return " | ".join(out)


def candidate(addr, bench):
    """the reader's best candidate of a benchmark run: (text, flags)"""
    import rcbench
    import rcdec
    row = None
    for ln in (rcfire.ROOT / "runs" / ("rcbench_%s.jsonl" % bench)).read_text(encoding="utf-8").splitlines():
        if ln.strip() and json.loads(ln)["addr"] == addr:
            row = json.loads(ln)
    if row is None or row.get("status") != "ok":
        return None
    opts = json.loads(row["best_opts"]) if isinstance(row["best_opts"], str) else dict(row["best_opts"])
    if "flip" in opts:
        opts["flip"] = [tuple(f) for f in opts["flip"]]
    text, _d = rcdec.decompile(addr, opts)
    return text, row["flags"].split(), row.get("best_rows")


def diff(addr, bench):
    """true source against the reader's candidate, per emitted instruction: the same form with another register
    (the allocator's choice), or another derivation (which routine went the other way)"""
    import difflib
    import rctruth
    tf = rcfire.ROOT / "runs" / "prov" / (addr + ".json")
    TP = None
    if tf.exists():
        fr0 = list(json.loads(tf.read_text(encoding="utf-8"))["funcs"].values())[0]
        T, TP = fr0["final"], fr0.get("profile")
    if TP is None:
        v = rctruth.verified(addr)
        if not v:
            return {"addr": addr, "err": "no verified text"}
        r = record(v["text"], [x for x in v["flags"] if x != "/w"] + ["/w"])
        if v["name"] not in r["funcs"]:
            return {"addr": addr, "err": "truth: target not recorded"}
        T, TP = r["funcs"][v["name"]]["final"], r["funcs"][v["name"]]["profile"]
        tf.parent.mkdir(exist_ok=True)
        tf.write_text(json.dumps({"addr": addr, "name": v["name"], "hits": r["hits"],
                                  "funcs": {v["name"]: r["funcs"][v["name"]]}}), encoding="utf-8")
    cand = candidate(addr, bench)
    if cand is None:
        return {"addr": addr, "err": "no candidate"}
    r = record(cand[0], [x for x in cand[1] if x != "/w"] + ["/w"])
    if not r["funcs"]:
        return {"addr": addr, "err": "candidate: nothing recorded (rc %s)" % r["rc"]}
    frc = max(r["funcs"].values(), key=lambda fr: len(fr["final"]))
    C, CP = frc["final"], frc["profile"]
    fT, fC = [form(ln) for ln, _c in T], [form(ln) for ln, _c in C]
    out = {"addr": addr, "rows": cand[2], "nT": len(T), "nC": len(C), "same": 0, "reg": [], "deriv": [], "struct": [],
           "prof": sorted((k, TP.get(k, 0), CP.get(k, 0)) for k in set(TP) | set(CP) if TP.get(k, 0) != CP.get(k, 0))}
    for tag, i1, i2, j1, j2 in difflib.SequenceMatcher(None, fT, fC, autojunk=False).get_opcodes():
        if tag == "equal":
            for i, j in zip(range(i1, i2), range(j1, j2)):
                kt, kc = asm_key(T[i][0]), asm_key(C[j][0])
                st, sc = sig(T[i][1]), sig(C[j][1])
                if st != sc:
                    out["deriv"].append((kt, st, kc, sc))
                elif kt != kc:
                    out["reg"].append((kt, kc, st))
                else:
                    out["same"] += 1
        else:
            out["struct"].append(([(asm_key(T[i][0]), sig(T[i][1])) for i in range(i1, i2)],
                                  [(asm_key(C[j][0]), sig(C[j][1])) for j in range(j1, j2)]))
    return out


def census(sample, bench, limit=None):
    import rcbench
    import time
    out = rcfire.ROOT / "runs" / "provdiff"
    out.mkdir(exist_ok=True)
    res = {}
    for ln in (rcfire.ROOT / "runs" / ("rcbench_%s.jsonl" % bench)).read_text(encoding="utf-8").splitlines():
        if ln.strip():
            r = json.loads(ln)
            res[r["addr"]] = r
    done = 0
    for a in rcbench.sample(sample):
        r = res.get(a)
        if not r or r.get("status") != "ok" or not r.get("best_rows"):
            continue
        f = out / ("%s_%s.json" % (a, bench))
        if f.exists():
            continue
        if limit is not None and done >= limit:
            break
        t0 = time.time()
        try:
            d = diff(a, bench)
        except Exception as e:                                 # noqa: BLE001
            d = {"addr": a, "err": str(e)[:200]}
        f.write_text(json.dumps(d), encoding="utf-8")
        done += 1
        print(a, d.get("err") or "rows %s: same %d, register %d, derivation %d, structural %d" % (
            d["rows"], d["same"], len(d["reg"]), len(d["deriv"]), len(d["struct"])), "%.0f s" % (time.time() - t0),
            flush=True)


def census_table(bench, top=40):
    files = sorted((rcfire.ROOT / "runs" / "provdiff").glob("*_%s.json" % bench))
    n = same = 0
    reg, deriv, struct, rout = collections.Counter(), collections.Counter(), collections.Counter(), collections.Counter()
    for f in files:
        d = json.loads(f.read_text(encoding="utf-8"))
        if d.get("err"):
            continue
        n += 1
        same += d["same"]
        for kt, kc, st in d["reg"]:
            reg[st] += 1
        for kt, st, kc, sc in d["deriv"]:
            deriv[(form_of_key(kt), st, sc)] += 1
            for x in set(st.split(" | ")) ^ set(sc.split(" | ")):
                rout[x] += 1
        for tt, cc in d["struct"]:
            st = " ; ".join(sorted(set(s for _k, s in tt)))
            sc = " ; ".join(sorted(set(s for _k, s in cc)))
            struct[(len(tt), len(cc), st[:150], sc[:150])] += 1
            for x in set(q for _k, s in tt for q in s.split(" | ")) ^ set(q for _k, s in cc for q in s.split(" | ")):
                rout[x] += 1
    print("%d functions; rows the same %d; register only %d; other derivation %d; structural blocks %d" % (
        n, same, sum(reg.values()), sum(deriv.values()), sum(struct.values())))
    more, less, tot = collections.Counter(), collections.Counter(), collections.Counter()
    for f in files:
        d = json.loads(f.read_text(encoding="utf-8"))
        for k, a, b in d.get("prof") or ():
            (more if a > b else less)[k] += 1
            tot[k] += abs(a - b)
    if tot:
        print("== events of the whole function (also on deleted tuples): functions where the TRUE source has more / "
              "fewer, and the summed difference")
        for k, c in sorted(tot.items(), key=lambda kv: -(more[kv[0]] + less[kv[0]]))[:top]:
            print("  %3d more %3d fewer  %5d  %s" % (more[k], less[k], c, k))
    print("== routines on one side only (true source xor candidate), by rows / blocks")
    for x, c in rout.most_common(top):
        print("  %5d  %s" % (c, x))
    print("== same form, other derivation (form | true | candidate)")
    for (fm, st, sc), c in deriv.most_common(top):
        print("  %4d  %s\n          true: %s\n          ours: %s" % (c, fm, st, sc))
    print("== register only, by derivation")
    for st, c in reg.most_common(15):
        print("  %5d  %s" % (c, st))
    print("== structural blocks (true rows, our rows)")
    for (a, b, st, sc), c in struct.most_common(top):
        print("  %4d  %d vs %d\n          true: %s\n          ours: %s" % (c, a, b, st, sc))


def form_of_key(k):
    return k.split(" ")[0]


def main(argv):
    if not argv or argv[0] in ("-h", "--help"):
        print(__doc__)
        return 0
    if argv[0] == "diff":
        d = diff(argv[1], argv[argv.index("--bench") + 1])
        print(json.dumps(d, indent=1)[:6000])
        return 0
    if argv[0] == "census":
        lim = int(argv[argv.index("--limit") + 1]) if "--limit" in argv else None
        census(argv[1], argv[argv.index("--bench") + 1], lim)
        return 0
    if argv[0] == "table":
        census_table(argv[1])
        return 0
    if argv[0] == "batch":
        lim = int(argv[argv.index("--limit") + 1]) if "--limit" in argv else None
        part = tuple(int(x) for x in argv[argv.index("--part") + 1].split("/")) if "--part" in argv else None
        batch(argv[1], lim, part)
        return 0
    if argv[0] == "agg":
        tab = collections.defaultdict(collections.Counter)
        for f in argv[1:]:
            d = json.loads(Path(f).read_text(encoding="utf-8"))
            for nm, fr in d["funcs"].items():
                for ln, chain in fr["final"]:
                    tab[form(ln)][" | ".join(brief(chain))] += 1
        for fm, cs in sorted(tab.items(), key=lambda kv: -sum(kv[1].values())):
            print("%5d  %s" % (sum(cs.values()), fm))
            for ch, n in cs.most_common(6):
                print("        %4d  %s" % (n, ch))
        return 0
    f, flags, name, prims, js = argv[0], None, None, False, None
    i = 1
    while i < len(argv):
        a = argv[i]
        if a == "--flags":
            flags = argv[i + 1].split()
            i += 1
        elif a == "--name":
            name = argv[i + 1]
            i += 1
        elif a == "--json":
            js = argv[i + 1]
            i += 1
        elif a == "--prims":
            prims = True
        elif a == "--stack":
            globals()["STACK"] = int(argv[i + 1])
            i += 1
        i += 1
    r = record(Path(f).read_text(encoding="utf-8"), flags)
    print("rc %s, %d routines armed, %d hook hits, %d functions" % (r["rc"], r["armed"], r["hits"], len(r["funcs"])))
    if js:
        Path(js).write_text(json.dumps(r), encoding="utf-8")
    for nm, fr in r["funcs"].items():
        if name and name not in nm:
            continue
        print("== %s (%d events)" % (nm, fr["events"]))
        for ln, chain in fr["final"]:
            print("  %s" % ln.split("    ; line")[0])
            print("        <= %s" % " | ".join(brief(chain, prims)))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
