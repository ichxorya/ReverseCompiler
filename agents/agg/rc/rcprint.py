"""rcprint: stage A of the reverse compiler: the compiler's first instruction list (IL0, rcil0.capture) -> flat C++.

IL0 is what c2 works on after inline expansion and the setup phase's block reorder, before any optimization.  When every
IL0 can be printed as C++ that compiles back to the same IL0, the reverse compiler's target is IL0 and not source text:
the passes behind it are what has to be inverted.

  rcprint.py cap SAMPLE...           capture IL0 + instruction texts of the true sources (runs/il0cap/<addr>.pkl)
  rcprint.py ops SAMPLE...           which opcodes / leaf kinds / symbol kinds occur (functions, occurrences)
  rcprint.py show ADDR [--stmts]     statements, printed C++ and the round-trip difference
  rcprint.py rt SAMPLE... [--n N]    round trip: printed C++ -> IL0' and machine code, compared with the true source
  rcprint.py table SAMPLE...         summary of the stored round trips (runs/il0rt/<addr>.json)
  rcprint.py fields SAMPLE...        record fields that differ where the statements agree, ranked (needs a fresh rt)
"""
import sys, json, re, pickle, struct, time, difflib, collections, concurrent.futures
from pathlib import Path

from rcpath import ROOT  # noqa: E402
for p in (ROOT / "rc", ROOT / "rc"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))
import rccl, rcil0
from rcil2c import Printer, Unsupported, FLAG

CAP = ROOT / "runs" / "il0cap"
RT = ROOT / "runs" / "il0rt"


def sample(name):
    import rcbench
    return [x if isinstance(x, str) else "0x%x" % x for x in rcbench.sample(name)]


def instrs(text, flags, name):
    r = rccl.compile_text(text, list(flags))
    f = (r.get("funcs") or {}).get(name)
    if f is None:
        return None, (r.get("out") or "")[:600]
    return [" ".join(i.text.split()) for i in f["ins"]], ""


def truth_cap(addr, force=False):
    """IL0 and instruction texts of a function's true source (cached)"""
    import rcpe
    if rcpe.EXT is not None:
        import rcext
        return rcext.truth_cap(addr)
    p = CAP / ("%s.pkl" % addr)
    old = pickle.load(open(p, "rb")) if p.exists() and not force else None
    if old is not None and (not old.get("F") or all("whole" in s for s in old["F"].get("scopes", [{}])) and
                            "cfg" in old["F"]):
        return old
    import rctruth
    v = rctruth.verified(addr)
    if not v:
        return None
    fl = [x for x in v["flags"] if x != "/w"] + ["/w"]
    c = rcil0.capture(v["text"], fl)
    F = c["funcs"].get(v["name"])
    ins, err = instrs(v["text"], fl, v["name"])
    d = {"addr": addr, "flags": fl, "name": v["name"], "F": F, "ins": ins, "text": v["text"], "err": err if ins is None else ""}
    CAP.mkdir(parents=True, exist_ok=True)
    pickle.dump(d, open(p, "wb"))
    return d


def cmd_cap(names):
    for nm in names:
        n = ok = 0
        t0 = time.time()
        for a in sample(nm):
            n += 1
            d = truth_cap(a)
            if d and d["F"] and d["ins"]:
                ok += 1
            elif d:
                print(a, "F", bool(d["F"]), "ins", bool(d["ins"]), d["err"][:100].replace("\n", " "))
        print("%s: %d functions, %d captured, %.0f s" % (nm, n, ok, time.time() - t0), flush=True)


def caps(names):
    for nm in names:
        for a in sample(nm):
            p = CAP / ("%s.pkl" % a)
            if p.exists():
                d = pickle.load(open(p, "rb"))
                if d["F"] and d["ins"]:
                    yield d


def cmd_ops(names):
    fn, oc, ex = collections.Counter(), collections.Counter(), {}
    tot = 0
    for d in caps(names):
        tot += 1
        seen = set()
        F = d["F"]
        for r in F["rows"]:
            ks = []
            if r["fl"] & 1:
                ks.append("op %03x kind %x cls %d size %d" % (r["op"], r["kind"], r["ty"] >> 12 & 0x1f, r["ty"] & 0xfff))
            else:
                ks.append("noninstr kind %x op %03x" % (r["kind"], r["op"]))
            for o in r.get("src", []) + r.get("dst", []):
                ks.append("leaf %x cls %d%s" % (o["k"], o["cls"], " size %d" % o["size"] if o["cls"] not in (1, 2) else ""))
                if o["k"] in (1, 2, 3) and o.get("sym"):
                    s = F["syms"].get(o["sym"], {})
                    ks.append("sym kind %s cls %s%s" % (s.get("kind"), s.get("cls"), " named" if s.get("name") else ""))
            for k in ks:
                oc[k] += 1
                if k not in seen:
                    seen.add(k)
                    fn[k] += 1
                    ex.setdefault(k, d["addr"])
    print("functions", tot)
    for k, n in fn.most_common():
        print("%5d fns %6d  %-40s %s" % (n, oc[k], k, ex[k]))


# ---------------------------------------------------------------------------------------------------- comparison
class Canon(rcil0.Stmts):
    """statement texts for comparing two lists: objects numbered by first use (locals and compiler temporaries alike),
    callees and globals numbered, the inversion bit kept only for float compares (it changes nothing for integers)"""

    def __init__(self, F):
        self.fnn, self.lb = {}, {}
        super().__init__(F)
        self.lines = []
        for k, x, _r in self.out:
            if k == "if" and x.startswith("ifN") and "cmpf" not in x:
                x = "if" + x[3:]
            elif k == "goto":
                x = x.replace(" (jmp)", "")
            elif k == "label":
                x = "L%d:" % self.lb.setdefault(int(x[1:-1]), len(self.lb) + 1)
            self.lines.append(x)

    def symname(self, o):
        s = o.get("sym")
        d = self.syms.get(s, {})
        k = self.key(s)
        if k not in self.names:
            c = {3: "V", 4: "V", 5: "H"}.get(d.get("kind"), "G")
            self.cnt[c] = self.cnt.get(c, 0) + 1
            self.names[k] = "%s%d" % (c, self.cnt[c])
        off = d.get("off", 0) if (d.get("base") or s) != s else 0
        return self.names[k] + ("+%d" % off if off else "")

    def leaf(self, o, by_p, depth=0):
        if o["k"] == 4:
            if "label" in o:
                return "L%d" % self.lb.setdefault(o["label"], len(self.lb) + 1)
            return "@%d" % self.fnn.setdefault(o.get("callee"), len(self.fnn) + 1)
        t = super().leaf(o, by_p, depth)
        return "!" + t if o["k"] == 1 and o.get("lfl", 0) & FLAG else t      # member access that may be a union's

    def expr(self, r, depth=0):
        t = super().expr(r, depth)
        return t.replace("op_553(", "in_%x(" % (r.get("intr") or 0), 1) if r["op"] == 0x553 else t


def codebytes(obj, name):
    """machine code of a function's own section with relocated fields zeroed, and its relocations as
    (offset, type, addend, symbol name or own offset)"""
    loc = obj.func(name)
    if not loc:
        return None
    sec, base = loc
    b = bytearray(sec.data[base:])
    rel = []
    for rva, sidx, typ in sorted(sec.relocs):
        o = rva - base
        n = 8 if typ == 1 else 4
        if o < 0 or o + n > len(b):
            continue
        add = int.from_bytes(b[o:o + n], "little", signed=True)
        b[o:o + n] = bytes(n)
        y = obj.syms.get(sidx)
        rel.append((o, typ, add, ("self", y.value - base) if y is not None and y.sec == sec.index else ("sym", y.name if y else "?")))
    return bytes(b), rel


def same_code(a, b):
    """byte equality with a one-to-one mapping of the referenced symbols"""
    if a is None or b is None or a[0] != b[0] or len(a[1]) != len(b[1]):
        return False
    m, w = {}, {}
    for x, y in zip(a[1], b[1]):
        if x[:3] != y[:3] or x[3][0] != y[3][0]:
            return False
        if x[3][0] == "self":
            if x[3][1] != y[3][1]:
                return False
        elif m.setdefault(x[3][1], y[3][1]) != y[3][1] or w.setdefault(y[3][1], x[3][1]) != x[3][1]:
            return False
    return True


def dis(cb):
    """instruction lines for a diff: branch targets and relocated names numbered"""
    import capstone
    md = capstone.Cs(capstone.CS_ARCH_X86, capstone.CS_MODE_64)
    code, rel = cb
    names, out = {}, []
    rl = {o: y for o, _t, _a, y in rel}
    for i in md.disasm(code, 0):
        t = (i.mnemonic + " " + i.op_str).strip()
        if i.mnemonic.startswith("j") and i.op_str.startswith("0x"):
            t = i.mnemonic + " L"
        for k in range(i.size):
            if i.address + k in rl:
                y = rl[i.address + k]
                t += " {%s}" % (names.setdefault(y, "S%d" % (len(names) + 1)) if y[0] == "sym" else "L")
        out.append(t)
    return out


def objcode(text, flags, name):
    import rccoff
    r = rccl.compile_text(text, list(flags), want_obj=True)
    if not r.get("obj"):
        return None, (r.get("out") or "")[-900:]
    return codebytes(rccoff.Obj(r["obj"]), name), ""


def oplist(F):
    return [(r["op"] if r["op"] != 0x103 else 0x547, r["ty"]) for r in F["rows"] if r["fl"] & 1]


def aliaspat(F):
    """alias classes of the memory operands, numbered by first occurrence"""
    n = {}
    return [n.setdefault(o.get("al"), len(n)) for r in F["rows"] if r["fl"] & 1 for o in r["src"] + r["dst"] if o["k"] == 6]


def words(h):
    b = bytes.fromhex(h)
    return struct.unpack("<%dI" % (len(b) // 4), b[:len(b) // 4 * 4])


def worddiff(a, b, skip=()):
    """differing words of two records; words that hold addresses in both are left out"""
    p = lambda x: 0x10000 < x < 0xf0000000
    return ["+%x %x|%x" % (i * 4, x, y) for i, (x, y) in enumerate(zip(words(a), words(b)))
            if x != y and i * 4 not in skip and not (p(x) and p(y))]


def fielddiff(F1, F2):
    """everything that differs between two lists beyond the statement texts: Counter of descriptions"""
    out = collections.Counter()
    ia, ib = ([r for r in F["rows"] if r["fl"] & 1] for F in (F1, F2))
    na, nb = ([r for r in F["rows"] if not r["fl"] & 1 and r["kind"] != 0x19] for F in (F1, F2))
    ka, kb = (collections.Counter("%x/%x" % (r["kind"], r["op"]) for r in n) for n in (na, nb))
    for k in ka.keys() | kb.keys():
        if ka[k] != kb[k]:
            out["count of non-instruction %s %+d" % (k, max(-3, min(3, kb[k] - ka[k])))] += 1
    if len(ia) != len(ib):
        out["instruction count"] += 1
        return out
    pair, back = {}, {}
    for x, y in zip(ia, ib):
        for z in worddiff(x["hex"], y["hex"], (0x20, 0x34, 0x38)):
            out["tuple %03x %s" % (x["op"], z)] += 1
        for la, lb in ((x["src"], y["src"]), (x["dst"], y["dst"])):
            for m, n in zip(la, lb):
                if "hex" in m and "hex" in n:
                    a, b = ((m["hex"], n["hex"]) if m["k"] in (5, 6) else (m["hex"][:0x58], n["hex"][:0x58]))
                    for z in worddiff(a, b, (0x28,) if m["k"] == 6 else ()):         # other leaves end at +0x2c
                        out["leaf kind %x %s" % (m["k"], z)] += 1
                for f in ("sym", "msym"):
                    if m.get(f) and n.get(f):
                        pair.setdefault(m[f], n[f])
                        back.setdefault(n[f], m[f])
    for u, v in pair.items():
        a, b = F1["syms"].get(u, {}), F2["syms"].get(v, {})
        if a.get("hex") and b.get("hex"):
            for z in worddiff(a["hex"], b["hex"], (0x20, 0x34, 0x38, 0x3c, 0x40)):
                out["symbol kind %s %s" % (a.get("kind"), z)] += 1
            if a.get("kind") != b.get("kind"):
                out["symbol kind %s|%s" % (a.get("kind"), b.get("kind"))] += 1
    for k in (3, 4, 5):                                       # order of the ids of the same objects
        l = sorted((F1["syms"][u]["id"], F2["syms"][v]["id"]) for u, v in pair.items()
                   if F1["syms"].get(u, {}).get("kind") == k and v in F2["syms"] and
                   F1["syms"][u].get("base") in (0, u, None))
        if [x[1] for x in l] != sorted(x[1] for x in l):
            out["order of kind %d ids" % k] += 1
    return out


def cmd_fields(names):
    """which record fields differ, functions with equal statements only: different code against equal code"""
    n = {True: 0, False: 0}
    c = {True: collections.Counter(), False: collections.Counter()}
    ex = {}
    for nm in names:
        for a in sample(nm):
            p, q = RT / ("%s.json" % a), RT / ("%s.pkl" % a)
            if not p.exists() or not q.exists():
                continue
            r = json.loads(p.read_text(encoding="utf-8"))
            if not r.get("stm"):
                continue
            k = bool(r.get("code"))
            n[k] += 1
            for w in fielddiff(truth_cap(a)["F"], pickle.load(open(q, "rb"))):
                c[k][w] += 1
                if not k:
                    ex.setdefault(w, a)
    print("functions with equal statements: code differs %d, code equal %d" % (n[False], n[True]))
    rank = sorted(c[False], key=lambda w: (-(c[False][w] / max(1, n[False]) - c[True][w] / max(1, n[True])), w))
    for w in rank[:60]:
        print("%4d of differing %4d of equal  %-62s %s" % (c[False][w], c[True][w], w[:62], ex[w]))


def compare(d, text, name="rt_fn"):
    """printed text against the true source's list and machine code -> result fields"""
    res = {}
    c = rcil0.capture(text, d["flags"])
    F2 = c["funcs"].get(name)
    if F2 is None:
        out = [x for x in (c["out"] or "").splitlines() if "error" in x]
        res["err"] = (out or [(c["out"] or "")[-200:]])[0][-200:]
        return res
    pickle.dump(F2, open(RT / ("%s.pkl" % d["addr"]), "wb"))
    A, B = Canon(d["F"]).lines, Canon(F2).lines
    res["stm"] = A == B
    if A != B:
        res["diff"] = [x for x in difflib.unified_diff(A, B, lineterm="", n=0) if not x.startswith(("---", "+++", "@@"))][:40]
    res["ops"] = oplist(d["F"]) == oplist(F2)
    res["al"] = aliaspat(d["F"]) == aliaspat(F2)
    res["cfg"] = [g[1:] for g in d["F"].get("cfg") or []] == [g[1:] for g in F2.get("cfg") or []]
    code, _err = objcode(text, d["flags"], name)
    res["code"] = same_code(d["code"], code)
    if not res["code"] and code and d["code"]:
        x, y = dis(d["code"]), dis(code)
        dl = [z for z in difflib.unified_diff(x, y, lineterm="", n=0) if not z.startswith(("---", "+++", "@@"))]
        res["rows"], res["asm"] = len(dl), dl[:24]
    return res


def roundtrip(addr):
    d = truth_cap(addr)
    if not d or not d["F"] or not d["ins"]:
        return None
    if "code" not in d:
        d["code"], _e = objcode(d["text"], d["flags"], d["name"])
        pickle.dump(d, open(CAP / ("%s.pkl" % addr), "wb"))
    res = {"addr": addr, "nstm": len(Canon(d["F"]).lines), "nins": len(d["ins"])}
    try:
        text = Printer(d["F"]).text()
    except Unsupported as e:
        res["unsup"] = str(e)
        return res
    res["text"] = text
    res.update(compare(d, text))
    return res


def one(a):
    try:
        return roundtrip(a)
    except Exception as e:                                       # a printer bug must not stop the run
        return {"addr": a, "bug": "%s: %s" % (type(e).__name__, str(e)[:160])}


HIST = RT.parent / "rt_hist.jsonl"


def cmd_rt(a):
    n = int(a[a.index("--n") + 1]) if "--n" in a else None
    names = [x for i, x in enumerate(a) if not x.startswith("--") and (i == 0 or a[i - 1] != "--n")]
    RT.mkdir(parents=True, exist_ok=True)
    run, t0 = time.strftime("%m-%d %H:%M:%S"), time.time()
    with concurrent.futures.ProcessPoolExecutor(2) as ex, open(HIST, "a", encoding="utf-8") as h:
        for nm in names:
            for r in ex.map(one, sample(nm)[:n]):
                if r is not None:
                    (RT / ("%s.json" % r["addr"])).write_text(json.dumps(r), encoding="utf-8")
                    h.write(json.dumps({"run": run, "s": nm, "a": r["addr"], "r": "".join(
                        k[0] if r.get(k) else "-" for k in ("stm", "ops", "al", "code", "cfg"))}) + "\n")
    print("done, %.0f s" % (time.time() - t0), flush=True)
    cmd_table(names)
    cmd_cmp(names)


def cmd_cmp(names):
    """functions that changed between the last two runs of the samples (s list, o operation order, a alias, c code)"""
    runs = {}
    for l in open(HIST, encoding="utf-8"):
        d = json.loads(l)
        if d["s"] in names:
            runs.setdefault(d["run"], {})[d["a"]] = d["r"]
    if len(runs) < 2:
        return
    y = runs.popitem()[1]
    x = {}
    for d in runs.values():                                      # the newest earlier result of each function
        x.update(d)
    for k, w in ((3, "code"), (0, "list"), (4, "flow")):
        for nm, f in (("lost", lambda p, q: p != "-" and q == "-"), ("gained", lambda p, q: p == "-" and q != "-")):
            z = [a for a in y if a in x and min(len(x[a]), len(y[a])) > k and f(x[a][k], y[a][k])]
            print("%s %s %d: %s" % (w, nm, len(z), " ".join(z[:14])))


def cmd_table(names):
    tot, why, ex = collections.Counter(), collections.Counter(), {}
    for nm in names:
        c = collections.Counter()
        for a in sample(nm):
            p = RT / ("%s.json" % a)
            if not p.exists():
                continue
            r = json.loads(p.read_text(encoding="utf-8"))
            c["n"] += 1
            for k in ("unsup", "err", "bug"):
                if r.get(k):
                    c[k] += 1
                    w = k + ": " + re.sub(r"^.*?error", "error", r[k])[:110]
                    why[w] += 1
                    ex.setdefault(w, a)
            for k in ("stm", "ops", "al", "cfg", "code"):
                c[k] += bool(r.get(k))
            c["stm_not_code"] += bool(r.get("stm") and not r.get("code"))
            c["code_not_stm"] += bool(r.get("code") and not r.get("stm"))
        tot.update(c)
        print(nm, dict(c))
    print("total", dict(tot))
    for w, n in why.most_common(30):
        print("%4d  %s  e.g. %s" % (n, w, ex[w]))


def cmd_show(a):
    d = truth_cap(a[0])
    if "--stmts" in a:
        print("\n".join(rcil0.Stmts(d["F"]).text()))
    r = roundtrip(a[0])
    print(r.get("text", ""))
    for k in ("unsup", "err", "stm", "ops", "al", "cfg", "code", "rows"):
        if k in r:
            print(k, "=", r[k])
    print("\n".join(r.get("diff", [])))
    print("\n".join(r.get("asm", [])))


if __name__ == "__main__":
    a = sys.argv[1:]
    if not a:
        print(__doc__)
    else:
        {"cap": cmd_cap, "ops": cmd_ops, "rt": cmd_rt, "table": cmd_table, "show": cmd_show,
         "fields": cmd_fields, "cmp": cmd_cmp}[a[0]](a[1:])
