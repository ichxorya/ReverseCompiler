"""rcpairs: the place catalogue. Where, and why, the reader's text compiles to other instructions than the game's.

For one function with a verified stored truth (rc/rctruth.py verified(): a text that compiles to the game's
bytes under a flag set F):
  T = the truth text, compiled under F: byte-identical to the game, so T's instruction i IS the game's instruction i
      and carries T's source line (the /FAsc listing of rc/rccl.py names the line of every instruction);
  R = the reader's best text (the benchmark record's best_opts re-decompiled by rcdec), compiled under F.
The game's instructions and R's are aligned by the exact comparer (rc/rccmp.py); every differing row is
classified, and runs of differing rows form PLACES.

ROWS (one per row the comparer counts; inside an unaligned run the shorter side is paired with the longer one by
a small dynamic programme that prefers similar instructions, so the row count equals the comparer's):
  same     identical instruction text (an unaligned run paired it; its bytes are equal)
  reg      same instruction shape, only register names differ (register sizes equal)
  frame    same shape, only an rsp- / rbp-relative displacement differs (registers may differ too)
  const    same shape, an immediate or displacement differs, or the same instruction refers to another target
           (call / jump / global)
  kind     different instruction
  game     game-only instruction;  ours   ours-only instruction
PLACE = maximal run of differing rows (one equal row bridged). Classes, first that applies:
  reg      all rows reg / same                                           (ripple)
  frame    all rows reg / same / frame, at least one frame               (ripple)
  prolog   every row is a prologue / epilogue instruction (saved registers, frame size, homes), or reg / frame;
           all prolog places of a function count as ONE root place of their own kind
  order    the multisets of the game's and ours' instruction texts are equal (pure reordering)
  commute  equal up to the operands of a commutative instruction or base and index of an address (+ reg rows)
  root     every other place;  `structural` = a root place with more than 12 rows or more than 2 distinct source
           lines on either side (counted and listed by size, not clustered)
SIGNATURES of a root place:
  primary  the machine-level difference: the multiset difference of `mnemonic operand-classes` tokens, game side
           minus ours | ours minus game (operand classes r8 r16 r32 r64 x (xmm) i (immediate) L (branch inside)
           T (call / jump target) and memory m / g (rip global) / s (stack) with the access size)
  coarse   roll-up into 14 kinds (stack store, stack load, copy, memory load, memory store, lea, arithmetic,
           compare, jump, setcc / cmov, call, zero, constant, other): multisets game side | ours side
  source   T lines | R lines (the distinct source lines of the place), identifiers -> I, numbers -> N; a line of
           another function of the same text (an inlined helper) is marked
PLACE DENSITY = root places per 1,000 instructions over the measurable functions of a sample (exact ones, at 0
places, plus the analysed ones): the progress measure for classes where exact counts are near 0.

  python rc/rcpairs.py one ADDR [--show] [--sample S]   one function (record from rcbench_<S>.jsonl, else the
                                                             first current benchmark file that holds the address)
  python rc/rcpairs.py run SAMPLE.. [--procs 2] [--tag T] [--bench B]
                              every non-exact function (status ok) of rcbench_<SAMPLE>[_B].jsonl whose truth
                              verifies; output runs/pairs[_T]/<addr>.json
  python rc/rcpairs.py table SAMPLE.. [--tag T] [--bench B] [--summary] [--top 25]
                              the summary per sample, then the signature lists over all given samples
                              (--summary: counts only, no places: the only use allowed on validation pools)
  python rc/rcpairs.py catalogue OUT.md GROUP=S1,S2 .. [--tag T] [--bench B]   one markdown section per group
"""
import collections
import difflib
import json
import re
import statistics
import sys
import time
import traceback
from pathlib import Path

from rcpath import ROOT  # noqa: E402
OUT = ROOT / "runs"

# ---------------------------------------------------------------- instruction text helpers
_REGS = {}
for _q, _d, _w, _b in (("rax", "eax", "ax", "al"), ("rbx", "ebx", "bx", "bl"), ("rcx", "ecx", "cx", "cl"),
                       ("rdx", "edx", "dx", "dl"), ("rsi", "esi", "si", "sil"), ("rdi", "edi", "di", "dil"),
                       ("rbp", "ebp", "bp", "bpl"), ("rsp", "esp", "sp", "spl")):
    _REGS.update({_q: "r64", _d: "r32", _w: "r16", _b: "r8"})
for _n in range(8, 16):
    _REGS.update({"r%d" % _n: "r64", "r%dd" % _n: "r32", "r%dw" % _n: "r16", "r%db" % _n: "r8"})
for _h in ("ah", "bh", "ch", "dh"):
    _REGS[_h] = "r8"
for _n in range(16):
    _REGS["xmm%d" % _n] = "x"
    _REGS["ymm%d" % _n] = "y"
_REG_RE = re.compile(r"\b(" + "|".join(sorted(_REGS, key=len, reverse=True)) + r")\b")
_NUM_RE = re.compile(r"(?<![\w$])-?(?:0x[0-9a-f]+|\d+)\b")
_SIZE = {"byte": "8", "word": "16", "dword": "32", "qword": "64", "xmmword": "128", "tbyte": "80", "ymmword": "256"}
CALLEE = {"rbx", "rbp", "rsi", "rdi", "r12", "r13", "r14", "r15"}
HOMES = {"rcx", "rdx", "r8", "r9", "ecx", "edx", "r8d", "r9d"}
COMMUT = {"add", "imul", "and", "or", "xor", "test", "addss", "addsd", "mulss", "mulsd", "andps", "orps", "xorps",
          "andpd", "orpd", "xorpd", "addps", "mulps", "minss", "maxss", "pand", "por", "pxor", "paddd", "adc"}
ARITH = {"add", "sub", "imul", "mul", "idiv", "div", "and", "or", "xor", "shl", "shr", "sar", "rol", "ror", "neg",
         "not", "inc", "dec", "adc", "sbb", "cdq", "cqo", "cdqe", "cwde", "bswap", "btr", "bts", "btc", "andn"}


def _ops(s):
    return [x.strip() for x in s.split(",")] if s.strip() else []


def _is_stack(op):
    return bool(re.search(r"\[(rsp|rbp)\b", op))


def opclass(op, g=None):
    """operand class token: r8 / r16 / r32 / r64 / x / i / L / T / m<size> / g<size> (rip) / s<size> (stack)"""
    op = op.strip()
    if op in _REGS:
        return _REGS[op]
    if "[" in op:
        m = re.match(r"(\w+) ptr", op)
        sz = _SIZE.get(m.group(1), m.group(1)) if m else ""
        if "rip" in op:
            return "g" + sz
        return ("s" if _is_stack(op) else "m") + sz
    if g is not None and g.kind in ("jin",):
        return "L"
    if g is not None and g.kind == "ext":
        return "T"
    return "i"


def token(g):
    """mnemonic + operand classes; `xor r, r` (same register) is the zero idiom `zero`"""
    ops = _ops(g.ops)
    if g.mn in ("xor", "xorps", "xorpd", "pxor") and len(ops) == 2 and ops[0] == ops[1]:
        return "zero " + opclass(ops[0])
    if g.kind in ("jin", "ext") and g.mn.startswith(("j", "call")):
        return "%s %s" % (g.mn, "L" if g.kind == "jin" else "T")
    return (g.mn + " " + ",".join(opclass(o, g) for o in ops)).strip()


def coarse(g):
    mn, ops = g.mn, _ops(g.ops)
    if mn in ("xor", "xorps", "xorpd", "pxor") and len(ops) == 2 and ops[0] == ops[1]:
        return "zero"
    if mn == "call":
        return "call"
    if mn.startswith("j"):
        return "jump"
    if mn.startswith(("set", "cmov")):
        return "setcc/cmov"
    if mn in ("cmp", "test", "comiss", "comisd", "ucomiss", "ucomisd", "bt"):
        return "compare"
    if mn == "lea":
        return "lea"
    movs = mn.startswith("mov") or mn in ("cvtsi2ss", "cvtsi2sd", "cvttss2si", "cvtss2sd", "cvtsd2ss")
    if movs and len(ops) == 2:
        d, s = ops
        if "[" in d:
            return "stack store" if _is_stack(d) else "memory store"
        if "[" in s:
            return "stack load" if _is_stack(s) else "memory load"
        if s in _REGS:
            return "copy"
        return "constant"
    if mn in ARITH or mn.endswith(("ss", "sd", "ps", "pd")) and mn[:3] in ("add", "sub", "mul", "div", "min", "max",
                                                                         "sqr", "and", "xor"):
        return "arithmetic"
    return "other"


def _abs_regs(s):
    return _REG_RE.sub(lambda m: _REGS[m.group(1)], s)


def _abs_nums(s):
    return _NUM_RE.sub("N", s)


def _abs_stack(s):
    """rsp / rbp-relative displacements blanked (on the raw text, before registers are abstracted)"""
    return re.sub(r"\[(rsp|rbp)( [+-] (?:0x[0-9a-f]+|\d+))?\]", "[STK]", s)


def _norm_commute(g):
    """key with the operands of a commutative instruction sorted and base / index of an address sorted"""
    ops = _ops(g.ops)
    ops2 = []
    for o in ops:
        m = re.match(r"^(.*\[)([^\]]*)(\].*)$", o)
        if m:
            parts = [p.strip() for p in m.group(2).split("+")]
            regs = [p for p in parts if p in _REGS]
            rest = [p for p in parts if p not in _REGS]
            o = m.group(1) + " + ".join(sorted(regs) + rest) + m.group(3)
        ops2.append(o)
    if g.mn in COMMUT and len(ops2) == 2:
        ops2 = sorted(ops2)
    return g.mn + " " + ", ".join(ops2)


RIPPLE = {"reg", "same", "frame", "jtarget"}


def pair_kind(g, o, target=False):
    if g.key == o.key:
        if g.kind == "jin" and o.kind == "jin":
            return "jtarget"
        return "const" if target else "same"
    if g.mn != o.mn:
        return "kind"
    a, b = g.mn + " " + g.ops, o.mn + " " + o.ops
    if g.kind == "rip" or o.kind == "rip":
        a, b = g.key, o.key
    ra, rb = _abs_regs(a), _abs_regs(b)
    if ra == rb:
        return "reg"
    if _abs_nums(ra) != _abs_nums(rb):
        return "kind"
    if _abs_regs(_abs_stack(a)) == _abs_regs(_abs_stack(b)):
        return "frame"
    return "const"


def _sim(g, o):
    if g.key == o.key:
        return 8
    k = pair_kind(g, o)
    if k in ("reg", "frame"):
        return 6
    if k == "const":
        return 5
    if g.mn == o.mn:
        return 3
    if coarse(g) == coarse(o):
        return 2
    return 0


def _pairup(gs, os_, gm=(), om=()):
    """pair the shorter run with the longer one (order kept, exactly min(len) pairs): [(g or None, o or None)];
    a prologue / epilogue instruction prefers a partner of the same role (gm / om: ids of those of each side)"""
    if not gs:
        return [(None, o) for o in os_]
    if not os_:
        return [(g, None) for g in gs]
    flip = len(os_) > len(gs)
    L, S = (os_, gs) if flip else (gs, os_)
    nl, ns = len(L), len(S)
    NEG = -1 << 30
    f = [[NEG] * (ns + 1) for _ in range(nl + 1)]
    bk = [[0] * (ns + 1) for _ in range(nl + 1)]
    f[0][0] = 0
    for i in range(1, nl + 1):
        for j in range(0, min(i, ns) + 1):
            if i - j > nl - ns:
                continue
            best, how = NEG, 0
            if f[i - 1][j] > NEG and (i - 1) - j <= nl - ns:
                best, how = f[i - 1][j], 1                       # long side alone
            if j and f[i - 1][j - 1] > NEG:
                g, o = (L[i - 1], S[j - 1]) if not flip else (S[j - 1], L[i - 1])
                s = f[i - 1][j - 1] + 2 * _sim(g, o) + ((id(g) in gm) == (id(o) in om))
                if s >= best:
                    best, how = s, 2
            f[i][j], bk[i][j] = best, how
    out = []
    i, j = nl, ns
    while i > 0:
        if bk[i][j] == 2:
            out.append((S[j - 1], L[i - 1]) if flip else (L[i - 1], S[j - 1]))
            i, j = i - 1, j - 1
        else:
            out.append((None, L[i - 1]) if flip else (L[i - 1], None))
            i -= 1
    return out[::-1]


def _marks(I):
    """ids of the prologue and epilogue instructions of one side"""
    out = set()
    based = {"rsp"}
    targets = {x.target for x in I if x.kind == "jin"}
    for n, x in enumerate(I):                                # prologue: the saves of the entry block
        mn, ops = x.mn, _ops(x.ops)
        if n and x.addr in targets:
            break
        if mn.startswith("j") or mn in ("call", "ret"):
            break
        ok = False
        if mn == "push" and ops and ops[0] in _REGS:
            ok = True
        elif mn == "sub" and ops and ops[0] == "rsp":
            ok = True
        elif mn == "mov" and len(ops) == 2 and ops[1] == "rsp" and ops[0] in ("rax", "r11"):
            based.add(ops[0])
            ok = True
        elif mn in ("mov", "movaps", "movdqa") and len(ops) == 2 and "[" in ops[0] and \
                re.search(r"\[(%s)\b" % "|".join(based), ops[0]) and \
                (ops[1] in CALLEE or ops[1] in HOMES or re.match(r"xmm([6-9]|1[0-5])$", ops[1]) or ops[1] in ("-2", "0xfffffffffffffffe")):
            ok = True
        elif mn == "lea" and ops and ops[0] == "rbp":
            ok = True
        if ok:
            out.add(id(x))
    for x in I:                                              # saves placed later (shrink-wrapped): callee-saved
        ops = _ops(x.ops)                                    # register stored to an rsp-based slot
        if x.mn == "mov" and len(ops) == 2 and ops[1] in CALLEE and re.match(r"qword ptr \[rsp\b", ops[0]):
            out.add(id(x))
    for k, x in enumerate(I):                                # epilogues: the tail block of each ret / external jump
        if not (x.mn == "ret" or (x.mn == "jmp" and x.kind == "ext")):
            continue
        n = k - 1
        while n >= 0:
            y = I[n]
            ops = _ops(y.ops)
            if y.mn.startswith("j") or y.mn in ("call", "ret"):
                break
            if y.mn == "pop" or (y.mn == "add" and ops and ops[0] == "rsp") or \
                    (y.mn in ("lea", "mov") and len(ops) == 2 and ops[0] in ("rsp", "r11") and
                     re.search(r"\b(rsp|r11)\b", ops[1])) or \
                    (y.mn in ("mov", "movaps", "movdqa") and len(ops) == 2 and
                     (ops[0] in CALLEE or re.match(r"xmm([6-9]|1[0-5])$", ops[0])) and
                     re.search(r"\[(rsp|rbp|r11)\b", ops[1])):
                out.add(id(y))
            if y.addr in targets:
                break
            n -= 1
    return out


# ---------------------------------------------------------------- source side
_KW = set("""if else for while do return switch case default break continue goto sizeof static_cast reinterpret_cast
const_cast dynamic_cast new delete this true false nullptr const volatile unsigned signed int char short long float
double bool void auto struct class union enum typedef static inline extern operator template typename __int64
__int8 __int16 __int32 virtual public private protected namespace using throw try catch""".split())


def src_norm(s):
    s = re.sub(r'"(?:\\.|[^"\\])*"', "S", s)
    s = re.sub(r"'(?:\\.|[^'\\])*'", "N", s)
    s = re.sub(r"\b(?:0x[0-9a-fA-F]+|\d+\.?\d*(?:[eE][-+]?\d+)?)[uUlLfF]*\b", "N", s)
    s = re.sub(r"\b[A-Za-z_]\w*\b", lambda m: m.group(0) if m.group(0) in _KW else "I", s)
    s = re.sub(r"\bI(?:\s*::\s*I)+\b", "I", s)
    return re.sub(r"\s+", " ", s).strip()


def _clean_code(text):
    """comments and literals blanked (newlines kept)"""
    out = []
    i, n = 0, len(text)
    while i < n:
        c = text[i]
        if text.startswith("//", i):
            j = text.find("\n", i)
            j = n if j < 0 else j
            out.append(" " * (j - i))
            i = j
        elif text.startswith("/*", i):
            j = text.find("*/", i + 2)
            j = n if j < 0 else j + 2
            out.append("".join(ch if ch == "\n" else " " for ch in text[i:j]))
            i = j
        elif c in "\"'":
            j = i + 1
            while j < n and text[j] != c:
                j += 2 if text[j] == "\\" else 1
            j = min(n, j + 1)
            out.append("".join(ch if ch == "\n" else " " for ch in text[i:j]))
            i = j
        else:
            out.append(c)
            i += 1
    return "".join(out)


def functions_of(text):
    """[(first line, last line, name)] of the function bodies of a text (1-based lines)"""
    t = _clean_code(text)
    res = []
    depth = 0
    infn = None
    stack = []
    last_stmt = 0
    i = 0
    while i < len(t):
        c = t[i]
        if c == "{":
            if infn is None:
                head = t[last_stmt:i]
                h = re.sub(r"\s+", " ", head).strip()
                if re.search(r"\)\s*(const|override|noexcept|throw\s*\(\s*\)|volatile|\s)*$", h) and "(" in h \
                        and not re.match(r"^(namespace|struct|class|union|enum|extern)\b", h):
                    hh = re.sub(r"\s*:\s*[^:].*$", "", h) if re.search(r"\)\s*:\s*\w", h) else h
                    m = None
                    hh = re.sub(r"<[^<>()]*>", "", re.sub(r"<[^<>()]*>", "", hh))   # template arguments
                    for m in re.finditer(r"((?:[A-Za-z_~]\w*\s*::\s*)*(?:operator\s*\S+?|~?[A-Za-z_]\w*))\s*\(", hh):
                        break
                    nm = re.sub(r"\s+", "", m.group(1)) if m else "?"
                    infn = (t.count("\n", 0, last_stmt + len(head) - len(head.lstrip())) + 1, nm, depth)
            stack.append(c)
            depth += 1
            last_stmt = i + 1
        elif c == "}":
            depth -= 1
            if stack:
                stack.pop()
            if infn is not None and depth == infn[2]:
                res.append((infn[0], t.count("\n", 0, i) + 1, infn[1]))
                infn = None
            last_stmt = i + 1
        elif c == ";" and infn is None:
            last_stmt = i + 1
        elif c == "#" and infn is None:
            j = t.find("\n", i)
            j = len(t) if j < 0 else j
            last_stmt = j
            i = j
            continue
        i += 1
    return res


def _fn_at(fns, line):
    for a, b, nm in fns:
        if a <= line <= b:
            return (a, b, nm)
    return None


# ---------------------------------------------------------------- one function
def _bench_record(addr, sample=None, bench=""):
    names = [sample] if sample else sorted(p.name[len("sample_"):-4] for p in (ROOT / "data" / "samples").glob("sample_*.txt"))
    for s in names:
        p = OUT / ("rcbench_%s%s.jsonl" % (s, ("_" + bench) if bench else ""))
        if not p.exists():
            continue
        for l in p.read_text(encoding="utf-8").split("\n"):
            if l.strip() and ('"%s"' % addr) in l:
                r = json.loads(l)
                if r.get("addr") == addr:
                    return s, r
    return None, None


def _compile_listing(text, flags, va, size, name=None, G=None):
    """compile, pick the function, compare: -> (res with G / O / name, {our address: listing file}) or (err, None)"""
    import rccl
    import rccmp
    import rccoff
    import rcwhy
    r = rccl.compile_text(text, [f for f in flags if f != "/w"] + ["/w"], want_obj=True)
    if r["rc"] or not r.get("obj"):
        return {"ok": False, "err": (r["out"] or "")[-400:]}, None
    if G is None:
        G = rccmp.game(va, size)
    cands = []
    if name:
        cands.append(name if name in r["funcs"] else rccl.pick(r["funcs"], name))
    cands.append(rccl.pick(r["funcs"], "FUN_%x" % va))
    cands.append(rcwhy.pick_target(r["funcs"], G, va))
    obj = rccoff.Obj(r["obj"])
    best = None
    for nm in cands:
        if not nm:
            continue
        O = rccmp.ours(r["funcs"][nm], obj, nm, va)
        res = rccmp.compare(G, O, obj)
        if best is None or res["rows"] < best[0]["rows"]:
            res.update(ok=True, G=G, O=O, name=nm)
            best = (res, {va + x.off: x.file for x in r["funcs"][nm]["ins"]})
        if name and nm == cands[0] and res["rows"] == 0:
            break
    if best is None:
        return {"ok": False, "err": "function not in the listing"}, None
    return best


def analyse(G, O, res, tline=None, rline=None):
    """rows and places of one comparison. tline(g) / rline(o) -> (line, text, where) or None"""
    a = [g.key for g in G]
    b = [o.key for o in O]
    ops = difflib.SequenceMatcher(None, a, b, autojunk=False).get_opcodes()
    targets = set()
    for tag, gs, os_ in res["diff"]:
        if tag == "target":
            targets.update(id(g) for g in gs)
    rows = []                                               # (kind, g, o)
    gm, om = _marks(G), _marks(O)
    for tag, i1, i2, j1, j2 in ops:
        if tag == "equal":
            for k in range(i2 - i1):
                g, o = G[i1 + k], O[j1 + k]
                if id(g) not in targets:
                    rows.append(("eq", g, o))
                else:
                    rows.append(("jtarget" if g.kind == "jin" and o.kind == "jin" else "const", g, o))
        else:
            for g, o in _pairup(G[i1:i2], O[j1:j2], gm, om):
                if g is None:
                    rows.append(("ours", None, o))
                elif o is None:
                    rows.append(("game", g, None))
                else:
                    rows.append((pair_kind(g, o), g, o))
    nrows = sum(1 for r in rows if r[0] != "eq")
    idx = [k for k, r in enumerate(rows) if r[0] != "eq"]
    groups = []
    for k in idx:
        if groups and k - groups[-1][-1] <= 2:
            groups[-1].append(k)
        else:
            groups.append([k])
    places = []
    for grp in groups:
        R0 = [rows[k] for k in grp]
        kinds = [r[0] for r in R0]
        pro = [r for r in R0 if r[0] not in RIPPLE and (r[1] is None or id(r[1]) in gm) and
               (r[2] is None or id(r[2]) in om)]
        R = [r for r in R0 if not any(r is q for q in pro)]          # the rest is classified
        gs = [r[1] for r in R if r[1] is not None]
        os_ = [r[2] for r in R if r[2] is not None]
        ks = set(r[0] for r in R)
        if ks <= {"reg", "same", "jtarget"}:
            cls = "prolog" if pro else "reg"
        elif ks <= RIPPLE:
            cls = "prolog" if pro else "frame"
        elif len(R) >= 2 and collections.Counter(g.key for g in gs) == collections.Counter(o.key for o in os_):
            cls = "order"
        elif all(r[1] is not None and r[2] is not None and
                 (r[0] in RIPPLE or _norm_commute(r[1]) == _norm_commute(r[2])) for r in R) and \
                any(r[0] not in RIPPLE for r in R):
            cls = "commute"
        else:
            cls = "root"
        if cls == "prolog":                                 # signatures of the prologue / epilogue rows
            gs = [r[1] for r in pro if r[1] is not None]
            os_ = [r[2] for r in pro if r[2] is not None]
        all_g = [r[1] for r in R0 if r[1] is not None]
        all_o = [r[2] for r in R0 if r[2] is not None]
        # the address window: the game's instructions of the place, else the next game instruction
        nxt_g = next((rows[k][1] for k in range(grp[-1] + 1, len(rows)) if rows[k][1] is not None), None)
        nxt_o = next((rows[k][2] for k in range(grp[-1] + 1, len(rows)) if rows[k][2] is not None), None)
        win = [all_g[0].addr, all_g[-1].addr] if all_g else ([nxt_g.addr, nxt_g.addr] if nxt_g else [0, 0])
        tl, rl = [], []
        for x in (gs or ([nxt_g] if nxt_g else [])):
            v = tline(x) if tline else None
            if v and v not in tl:
                tl.append(v)
        for x in (os_ or ([nxt_o] if nxt_o else [])):
            v = rline(x) if rline else None
            if v and v not in rl:
                rl.append(v)
        tl.sort(key=lambda v: (v[2] != "own", v[0]))
        rl.sort(key=lambda v: (v[2] != "own", v[0]))
        cg = collections.Counter(token(g) for g in gs)
        co = collections.Counter(token(o) for o in os_)
        dg, do = cg - co, co - cg
        if dg or do:
            prim = "%s | %s" % (" + ".join(sorted(dg.elements())) or "-", " + ".join(sorted(do.elements())) or "-")
        else:                                              # same tokens: the values (or order) differ
            vk = sorted("%s (%s)" % (token(r[1]), r[0]) for r in R if r[0] in ("const", "kind") and r[1] is not None)
            prim = "= " + (" + ".join(vk) if vk else "order of " + " + ".join(sorted(cg.elements())))
        kg = collections.Counter(coarse(g) for g in gs)
        ko = collections.Counter(coarse(o) for o in os_)
        csig = "%s | %s" % (", ".join("%s%s" % (k, ("*%d" % v) if v > 1 else "") for k, v in sorted(kg.items())) or "-",
                            ", ".join("%s%s" % (k, ("*%d" % v) if v > 1 else "") for k, v in sorted(ko.items())) or "-")
        ssig = "%s | %s" % (" ; ".join(("^" if w != "own" else "") + src_norm(t) for _l, t, w in tl) or "-",
                            " ; ".join(("^" if w != "own" else "") + src_norm(t) for _l, t, w in rl) or "-")
        structural = cls == "root" and (len(R) > 12 or len(tl) > 2 or len(rl) > 2)
        places.append({"cls": cls, "structural": structural, "rows": kinds, "prolog_rows": len(pro), "win": ["0x%x" % w for w in win],
                       "g": ["%x %s %s" % (g.addr, g.mn, g.ops) for g in all_g],
                       "o": ["%s %s" % (o.mn, o.ops) for o in all_o],
                       "pr": [[("%x %s %s" % (r[1].addr, r[1].mn, r[1].ops)) if r[1] is not None else "",
                               ("%s %s" % (r[2].mn, r[2].ops)) if r[2] is not None else "", r[0]] for r in R0],
                       "tl": tl, "rl": rl, "prim": prim, "coarse": csig, "ssig": ssig,
                       "ctx": not gs or not os_})
    return {"nrows": nrows, "places": places,
            "row_kinds": dict(collections.Counter(r[0] for r in rows if r[0] != "eq"))}


def summarise(places):
    root = [p for p in places if p["cls"] == "root"]
    n_root = len(root) + (1 if any(p["cls"] == "prolog" or p.get("prolog_rows") for p in places) else 0)
    return {"root_places": n_root, "prolog": any(p["cls"] == "prolog" or p.get("prolog_rows") for p in places),
            "rows_root": sum(len(p["rows"]) for p in places if p["cls"] in ("root", "prolog")),
            "rows_ripple": sum(len(p["rows"]) for p in places if p["cls"] not in ("root", "prolog")),
            "classes": dict(collections.Counter(p["cls"] for p in places))}


def one(addr, rec=None, sample=None, bench=""):
    import rccmp
    import rcdec
    import rctruth
    t0 = time.time()
    addr = "0x%x" % int(addr, 16)
    if rec is None:
        sample, rec = _bench_record(addr, sample, bench)
    if rec is None:
        return {"addr": addr, "status": "norecord"}
    out = {"addr": addr, "sample": sample, "size": rec.get("size"), "n": rec.get("n"), "bench_rows": rec.get("best_rows"),
           "bench_flags": rec.get("flags"), "best_opts": rec.get("best_opts"), "best_label": rec.get("best_label")}
    if rec.get("status") != "ok":
        out["status"] = "noreader"
        return out
    v = rctruth.verified(addr)
    if not v:
        out["status"] = "notruth"
        return out
    fl = list(v["flags"])
    out.update(flags=" ".join(fl), origin=v["origin"], tname=v.get("name"))
    out["same_flags"] = out["flags"] == rec.get("flags")
    va, size = int(addr, 16), rec.get("size")
    G = rccmp.game(va, size)
    tres, tfiles = _compile_listing(v["text"], fl, va, size, v.get("name"), G)
    if not tres.get("ok") or tres["rows"] != 0:
        out.update(status="truthfail", err=tres.get("err") or "truth at %s rows" % tres.get("rows"))
        return out
    o = dict(rec.get("best_opts") or {})
    if o.get("flip"):
        o["flip"] = [tuple(f) for f in o["flip"]]
    try:
        rtext = rcdec.decompile(addr, o)[0]
    except Exception as ex:                                # noqa: BLE001
        out.update(status="readerfail", err="%s: %s" % (type(ex).__name__, str(ex)[:200]))
        return out
    rres, rfiles = _compile_listing(rtext, fl, va, size, "FUN_%x" % va, G)
    if not rres.get("ok"):
        out.update(status="nobuild", err=rres.get("err"))
        return out
    T_lines = v["text"].replace("\r\n", "\n").split("\n")
    R_lines = rtext.replace("\r\n", "\n").split("\n")
    tf, rf = functions_of(v["text"]), functions_of(rtext)
    TO = tres["O"]
    gline = {id(g): (TO[i].line, tfiles.get(TO[i].addr)) for i, g in enumerate(G)}
    first = next((ln for ln, _f in (gline[id(g)] for g in G) if ln), None)
    own_t = _fn_at(tf, first) if first else None
    firsto = next((x.line for x in rres["O"] if x.line), None)
    own_r = _fn_at(rf, firsto) if firsto else None
    main_file_t = tfiles.get(TO[0].addr) if TO else None
    main_file_r = rfiles.get(rres["O"][0].addr) if rres["O"] else None

    def where(fns, own, ln, fl_, main, lines):
        """own / inl:NAME (the line lies in another function of the text) / call:NAME (a line of the function that
        calls a helper defined in the text: the listing gives an inlined helper's instructions the CALL's line) /
        hdr:FILE"""
        if fl_ and main and fl_ != main:
            return "hdr:" + Path(fl_.replace("\\", "/")).name
        f = _fn_at(fns, ln)
        if own and f and f != own:
            return "inl:" + f[2]
        txt = lines[ln - 1] if 0 < ln <= len(lines) else ""
        for nm in sorted({re.split(r"::", x[2])[-1] for x in fns if x != own}, key=len, reverse=True):
            if nm and not nm.startswith("operator") and nm != "?" and re.search(r"\b%s\s*(<[^;]*?>)?\s*\(" % re.escape(nm), txt):
                return "call:" + nm
        return "own"

    def tline(g):
        ln, f = gline.get(id(g), (None, None))
        if not ln:
            return None
        w = where(tf, own_t, ln, f, main_file_t, T_lines)
        txt = T_lines[ln - 1].strip() if not w.startswith("hdr:") and 0 < ln <= len(T_lines) else \
            _hdr_line(f, ln)
        return (ln, txt, w)

    def rline(x):
        if not x.line:
            return None
        w = where(rf, own_r, x.line, rfiles.get(x.addr), main_file_r, R_lines)
        txt = R_lines[x.line - 1].strip() if 0 < x.line <= len(R_lines) and not w.startswith("hdr") else \
            _hdr_line(rfiles.get(x.addr), x.line)
        return (x.line, txt, w)

    an = analyse(G, rres["O"], rres, tline, rline)
    out.update(status="ok", rows=rres["rows"], nrows=an["nrows"], places=an["places"], row_kinds=an["row_kinds"],
               tfunc=own_t[2] if own_t else None, secs=round(time.time() - t0, 1))
    out.update(summarise(an["places"]))
    return out


_HDR = {}


def _hdr_line(f, ln):
    if not f:
        return ""
    if f not in _HDR:
        try:
            _HDR[f] = Path(f).read_text(encoding="utf-8", errors="replace").split("\n")
        except OSError:
            _HDR[f] = []
    L = _HDR[f]
    return L[ln - 1].strip() if 0 < ln <= len(L) else ""


def _one_safe(a, rec, sample, outdir):
    try:
        r = one(a, rec, sample)
    except Exception as ex:                                # noqa: BLE001
        r = {"addr": a, "sample": sample, "status": "error", "err": "%s: %s" % (type(ex).__name__, str(ex)[:200]),
             "tb": traceback.format_exc()[-800:]}
    (outdir / ("%s.json" % a)).write_text(json.dumps(r), encoding="utf-8")
    return r


def _bench_rows(s, bench=""):
    p = OUT / ("rcbench_%s%s.jsonl" % (s, ("_" + bench) if bench else ""))
    return [json.loads(l) for l in p.read_text(encoding="utf-8").split("\n") if l.strip()]


def _outdir(tag):
    d = OUT / ("pairs_%s" % tag if tag else "pairs")
    d.mkdir(parents=True, exist_ok=True)
    return d


def run(samples, procs=2, tag="", bench=""):
    d = _outdir(tag)
    jobs = []
    for s in samples:
        for r in _bench_rows(s, bench):
            if r.get("status") == "ok" and r.get("best_rows", 0) > 0:
                jobs.append((r["addr"], r, s))
    t0 = time.time()
    print("%d non-exact functions with a reader text in %s" % (len(jobs), " ".join(samples)), flush=True)
    res = []

    def say(r):
        print("%s %-10s %s" % (r["addr"], r.get("status"), ("rows %s (bench %s) root places %s classes %s %.0fs" % (
            r.get("rows"), r.get("bench_rows"), r.get("root_places"), r.get("classes"), r.get("secs", 0)))
            if r.get("status") == "ok" else (r.get("err") or "")[:120].replace("\n", " ")), flush=True)
    if procs > 1:
        import concurrent.futures as cf
        with cf.ProcessPoolExecutor(procs) as ex:
            futs = [ex.submit(_one_safe, a, r, s, d) for a, r, s in jobs]
            for f in cf.as_completed(futs):
                res.append(f.result())
                say(res[-1])
    else:
        for a, r, s in jobs:
            res.append(_one_safe(a, r, s, d))
            say(res[-1])
    st = collections.Counter(r.get("status") for r in res)
    print("done %.0f s: %s" % (time.time() - t0, dict(st)), flush=True)


# ---------------------------------------------------------------- tables
def load(samples, tag="", bench=""):
    """-> {sample: (bench rows, {addr: pairs record})}"""
    d = _outdir(tag)
    out = {}
    for s in samples:
        B = _bench_rows(s, bench)
        P = {}
        for r in B:
            if r.get("status") == "ok" and r.get("best_rows", 0) > 0:
                p = d / ("%s.json" % r["addr"])
                if p.exists():
                    x = json.loads(p.read_text(encoding="utf-8"))
                    if x.get("best_opts") == r.get("best_opts") and x.get("bench_rows") == r.get("best_rows"):
                        P[r["addr"]] = x
                    else:
                        P[r["addr"]] = {"addr": r["addr"], "status": "stale"}
        out[s] = (B, P)
    return out


BINS = [(0, 0, "0"), (1, 1, "1"), (2, 3, "2-3"), (4, 10, "4-10"), (11, 1 << 30, ">10")]


def stats(B, P):
    ok = [r for r in B if r.get("status") == "ok"]
    exact = [r for r in ok if r["best_rows"] == 0]
    ne = [r for r in B if not (r.get("status") == "ok" and r["best_rows"] == 0) and r.get("status") != "thunk"]
    ne_ok = [r for r in ok if r["best_rows"] > 0]
    an = [P[r["addr"]] for r in ne_ok if P.get(r["addr"], {}).get("status") == "ok"]
    rp = [x["root_places"] for x in an]
    ins = sum(r["n"] for r in exact) + sum(x["n"] for x in an)
    bins = collections.Counter()
    for v in [0] * len(exact) + rp:
        for lo, hi, nm in BINS:
            if lo <= v <= hi:
                bins[nm] += 1
    meas = len(exact) + len(an)
    return {"n": len(B), "ne": len(ne), "ne_ok": len(ne_ok), "an": len(an),
            "notruth": sum(1 for r in ne_ok if P.get(r["addr"], {}).get("status") == "notruth"),
            "other": collections.Counter(P.get(r["addr"], {}).get("status", "missing") for r in ne_ok
                                         if P.get(r["addr"], {}).get("status") not in ("ok", "notruth")),
            "noroot": sum(1 for v in rp if v == 0), "rp": rp, "ins": ins, "meas": meas,
            "density": 1000.0 * sum(rp) / ins if ins else 0.0,
            "rows_ripple": sum(x["rows_ripple"] for x in an), "rows_root": sum(x["rows_root"] for x in an),
            "bins": {nm: bins[nm] for _lo, _hi, nm in BINS},
            "same_flags_ok": sum(1 for x in an if x.get("same_flags") and x["nrows"] == x["bench_rows"]),
            "same_flags": sum(1 for x in an if x.get("same_flags")),
            "classes": sum((collections.Counter(x["classes"]) for x in an), collections.Counter())}


def summary_lines(data):
    L = ["| sample | functions | not exact | with reader text | analysed (truth verifies) | no truth | no root place | "
         "root places / fn (median, mean, max) | place density (root / 1,000 ins, %s) | rows ripple : root | "
         "functions by root places 0 / 1 / 2-3 / 4-10 / >10 (exact = 0) | rows == bench (same flags) |" % "measurable",
         "|---|---|---|---|---|---|---|---|---|---|---|---|"]
    for s, (B, P) in data.items():
        x = stats(B, P)
        rp = x["rp"]
        L.append("| %s | %d | %d | %d | %d | %d | %d | %s | %.2f (%d fn, %d ins) | %d : %d | %s | %d / %d |" % (
            s, x["n"], x["ne"], x["ne_ok"], x["an"], x["notruth"], x["noroot"],
            ("%.0f, %.1f, %d" % (statistics.median(rp), statistics.mean(rp), max(rp))) if rp else "-",
            x["density"], x["meas"], x["ins"], x["rows_ripple"], x["rows_root"],
            " / ".join("%.0f %%" % (100.0 * x["bins"][nm] / max(1, x["meas"])) for _lo, _hi, nm in BINS),
            x["same_flags_ok"], x["same_flags"]))
    return L


def _fmt_lines(ls):
    return " ; ".join(("[%s] " % w if w != "own" else "") + "L%d `%s`" % (ln, t[:110]) for ln, t, w in ls) or "-"


def signature_lines(data, top=25):
    roots, orders, structural, classes = [], [], [], collections.Counter()
    nfun = 0
    for s, (B, P) in data.items():
        for a, x in P.items():
            if x.get("status") != "ok":
                continue
            nfun += 1
            for p in x["places"]:
                classes[p["cls"] + ("/structural" if p.get("structural") else "")] += 1
                if p["cls"] == "root":
                    (structural if p["structural"] else roots).append((a, p))
                elif p["cls"] == "order":
                    orders.append((a, p))
    L = ["", "Places by class over %d analysed functions: %s" % (nfun, ", ".join(
        "%s %d" % kv for kv in sorted(classes.items(), key=lambda kv: -kv[1]))), ""]
    by = collections.defaultdict(list)
    for a, p in roots:
        by[p["prim"]].append((a, p))
    L.append("### The %d most frequent primary signatures (root places, structural ones left out: %d clustered)" % (
        top, len(roots)))
    L.append("")
    L.append("| # | primary signature (game | ours) | places | functions | coarse (most frequent) |")
    L.append("|---|---|---|---|---|")
    order_ = sorted(by.items(), key=lambda kv: (-len(kv[1]), -len({a for a, _p in kv[1]}), kv[0]))
    for k, (sig, lst) in enumerate(order_[:top]):
        cs = collections.Counter(p["coarse"] for _a, p in lst).most_common(1)[0][0]
        L.append("| %d | `%s` | %d | %d | %s |" % (k + 1, sig.replace("|", "\\|"), len(lst), len({a for a, _p in lst}),
                                                  cs.replace("|", "\\|")))
    L.append("")
    for k, (sig, lst) in enumerate(order_[:top]):
        L.append("#### %d. `%s` (%d places, %d functions)" % (k + 1, sig, len(lst), len({a for a, _p in lst})))
        ss = collections.defaultdict(list)
        for a, p in lst:
            ss[p["ssig"]].append((a, p))
        for s2, l2 in sorted(ss.items(), key=lambda kv: -len(kv[1]))[:3]:
            a, p = l2[0]
            L.append("- %d x source `%s`" % (len(l2), s2[:300]))
            L.append("  - e.g. %s at %s: T %s | R %s" % (a, p["win"][0], _fmt_lines(p["tl"]), _fmt_lines(p["rl"])))
            L.append("  - game: %s" % " ; ".join(x.split(" ", 1)[1] for x in p["g"][:8]))
            L.append("  - ours: %s" % " ; ".join(p["o"][:8]))
        L.append("")
    L.append("### Coarse roll-up (root places, structural left out): 15 most frequent")
    L.append("")
    cc = collections.Counter(p["coarse"] for _a, p in roots)
    for sig, n in cc.most_common(15):
        L.append("- %d x `%s`" % (n, sig))
    L.append("")
    L.append("### Order places (equal instruction multisets): line pairs clustered, 15 most frequent of %d" % len(orders))
    L.append("")
    oc = collections.defaultdict(list)
    for a, p in orders:
        oc[p["ssig"]].append((a, p))
    for s2, l2 in sorted(oc.items(), key=lambda kv: -len(kv[1]))[:15]:
        a, p = l2[0]
        L.append("- %d x `%s`; e.g. %s at %s: T %s | R %s; game: %s" % (
            len(l2), s2[:250], a, p["win"][0], _fmt_lines(p["tl"]), _fmt_lines(p["rl"]),
            " ; ".join(x.split(" ", 1)[1] for x in p["g"][:6])))
    L.append("")
    L.append("### Structural root places (more than 12 rows or more than 2 source lines on a side): %d" % len(structural))
    hist = collections.Counter()
    for _a, p in structural:
        n = len(p["rows"])
        hist["1-12" if n <= 12 else "13-30" if n <= 30 else "31-100" if n <= 100 else ">100"] += 1
    L.append("")
    L.append("by rows: " + ", ".join("%s: %d" % (k, hist[k]) for k in ("1-12", "13-30", "31-100", ">100")))
    L.append("")
    for a, p in sorted(structural, key=lambda ap: -len(ap[1]["rows"]))[:15]:
        L.append("- %s at %s: %d rows, T lines %d, R lines %d, primary `%s`" % (
            a, p["win"][0], len(p["rows"]), len(p["tl"]), len(p["rl"]), p["prim"][:160]))
    return L


def table(samples, tag="", bench="", only_summary=False, top=25):
    data = load(samples, tag, bench)
    L = summary_lines(data)
    if not only_summary:
        L += signature_lines(data, top)
    print("\n".join(L))
    return L


def catalogue(path, groups, tag="", bench=""):
    L = ["# Place catalogue (rc/rcpairs.py; reader vs stored truth, %s)" % time.strftime("%Y-%m-%d %H:%M"), "",
         "Generated by `python rc/rcpairs.py catalogue`. Method: docstring of rc/rcpairs.py. Game source "
         "lines are quoted from the stored truths (private file).", ""]
    allS = []
    for g in groups:
        nm, ss = g.split("=", 1)
        ss = ss.split(",")
        allS += ss
        L.append("## %s (%s)" % (nm, ", ".join(ss)))
        L.append("")
        data = load(ss, tag, bench)
        L += summary_lines(data)
        L += signature_lines(data)
        L.append("")
    L.append("## all (%s)" % ", ".join(allS))
    L.append("")
    data = load(allS, tag, bench)
    L += summary_lines(data)
    L += signature_lines(data)
    Path(path).write_text("\n".join(L) + "\n", encoding="utf-8")
    print("written %s (%d lines)" % (path, len(L)))


def show(r):
    if r.get("status") != "ok":
        print(json.dumps({k: v for k, v in r.items() if k != "tb"}, indent=1)[:2000])
        return
    print("%s size %s n %s flags %s (bench %s) truth %s, function %s: rows %d (bench %s), root places %d, classes %s"
          % (r["addr"], r["size"], r["n"], r["flags"], r["bench_flags"], r["origin"], r.get("tfunc"), r["rows"],
             r["bench_rows"], r["root_places"], r["classes"]))
    for p in r["places"]:
        print("-- %s%s at %s..%s rows %s" % (p["cls"], " (structural)" if p["structural"] else "", p["win"][0],
                                            p["win"][1], " ".join(p["rows"])))
        print("   primary %s   | coarse %s" % (p["prim"], p["coarse"]))
        print("   T: %s" % _fmt_lines(p["tl"]))
        print("   R: %s" % _fmt_lines(p["rl"]))
        for g, o, k in p["pr"][:30]:
            print("     %-7s %-46s | %s" % (k, g, o))


def main(argv):
    if not argv:
        print(__doc__)
        return 2

    def opt(k, d=None):
        return argv[argv.index(k) + 1] if k in argv else d
    cmd = argv[0]
    if cmd == "one":
        r = one(argv[1], sample=opt("--sample"), bench=opt("--bench", ""))
        if "--show" in argv:
            show(r)
        else:
            print(json.dumps({k: r.get(k) for k in ("addr", "status", "rows", "bench_rows", "same_flags",
                                                     "root_places", "classes", "err")}))
    elif cmd == "run":
        ss = [a for a in argv[1:] if not a.startswith("--") and a not in (opt("--procs"), opt("--tag"), opt("--bench"))]
        run(ss, int(opt("--procs", "2")), opt("--tag", ""), opt("--bench", ""))
    elif cmd == "table":
        ss = [a for a in argv[1:] if not a.startswith("--") and a not in (opt("--tag"), opt("--bench"), opt("--top"))]
        table(ss, opt("--tag", ""), opt("--bench", ""), "--summary" in argv, int(opt("--top", "25")))
    elif cmd == "catalogue":
        gs = [a for a in argv[2:] if "=" in a]
        catalogue(argv[1], gs, opt("--tag", ""), opt("--bench", ""))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
