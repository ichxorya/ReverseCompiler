"""rcopen: which of the compiler's decisions does the reader still read wrongly?

T = the compiler's own optimized list printed as text (rcfix, compiles exactly), L = the reader's best text.  The places
where the two differ are put into T one at a time:
  harmless   the code stays exact, both spellings are preimages
  found      the code changes, and the reader's search repairs it from there: the alternative exists
  open       the code changes and no alternative repairs it: the decision whose compiler routine has to be read next
Each wrong decision is looked at alone, so the ranking does not depend on how many others a function has.  The output
ranks what to read; no rule is taken from it.

  rcopen.py run TAG[,TAG] ADDR|SAMPLE.. [out=NAME] [secs=5] [procs=2]     (TAG = rcread result files)
  rcopen.py show NAME [open|found] [n=N]
"""
import collections
import difflib
import json
import re
import sys
from pathlib import Path

from rcpath import ROOT  # noqa: E402
import rcbatch
import rccl
import rccmp
import rccoff
import rcread
import rctruth

LOW = ROOT / "runs" / "low"
FIX = ROOT / "runs" / "fix" / "GlobalOptimize_leave"
VAR = re.compile(r"\bv\d+\b")
NUM = {"s1", "u1", "s2", "u2", "s4", "u4", "s8", "u8", "P", "PC", "f4", "f8"}


def named(text, addr, flags):
    """names the comparison cannot resolve (from the true source) are replaced by the game's addresses"""
    va, size = int(addr, 16), rctruth.size_of(addr)
    c = rccl.compile_text(text, list(flags), want_obj=True)
    if c["rc"]:
        return text
    nm = next((k for k in c["funcs"] if k == "rt_fn"), None) or next(k for k in c["funcs"] if "rt_fn" in k)
    obj = c["obj"] if not isinstance(c["obj"], (bytes, bytearray)) else rccoff.Obj(c["obj"])
    O, G = rccmp.ours(c["funcs"][nm], obj, nm, va), rccmp.game(va, size)
    key = lambda i: re.sub(r"0x[0-9a-f]+|\[rip[^\]]*\]", "#", (i.mn or "") + " " + (i.ops if isinstance(i.ops, str) else ""))
    S = difflib.SequenceMatcher(None, [key(i) for i in G], [key(i) for i in O], autojunk=False)
    M = {}
    for t, i1, i2, j1, j2 in S.get_opcodes():
        for g, o in zip(G[i1:i2], O[j1:j2]) if t == "equal" else ():
            for _k, _sz, ty, sym, add in o.relocs:
                if sym is not None and rccmp._sym_addr(sym) is None and g.target:
                    imp = sym.name.startswith("__imp_")
                    M.setdefault(sym.name[6:] if imp else sym.name, set()).add(
                        (g.target if ty == 4 else g.target - add, imp or g.mn in ("call", "jmp")))
    for n, T in M.items():
        if len(T) == 1 and re.match(r"^\w+$", n):
            v, code = next(iter(T))
            text = re.sub(r"\b%s\b" % re.escape(n), "%s_%x" % ("FUN" if code else "DAT", v), text)
    return text


def flat(t):
    """the text without inner scopes: their variables are declared at the top"""
    L = t.split("\n")
    k = next(i for i, l in enumerate(L) if re.search(r"\brt_fn\(", l) and not l.rstrip().endswith(";"))
    out, top, st = [], [], []
    for l in L[k + 2:]:
        m = re.match(r"^\s*\{((?: [\w ]+\*?[ \w]*(?:\[\d+\])?;)+)\s*$", l)
        if m:
            top += ["    " + x.strip() + ";" for x in m.group(1).split(";") if x.strip()]
            st.append(1)
            continue
        q = l.strip()
        if re.match(r"^(?!return\b|goto\b)[A-Za-z_][\w ]*\*? ?v\d+(\[\d+\])?;$", q):
            top.append("    " + q)
            continue
        if q.startswith("}") and st and st.pop():
            if q == "}":
                continue
            st.append(1)
        if q.endswith("{"):
            st.append(0)
        out.append(l)
    return "\n".join(L[:k + 2] + top + out)


def norm(l, keep=False):
    l = re.sub(r"\((?:s8|u8|P|PC|s4|u4|s2|u2|s1|u1|f4|f8)\)", "", l)
    l = re.sub(r"(\d)(?:i64|ui64|u|f)\b", r"\1", l)
    if not keep:
        l = VAR.sub("v", l)
    return re.sub(r"[() ]", "", l)


def balance(X):
    d = lo = 0
    for c in "".join(X):
        d += (c == "{") - (c == "}")
        lo = min(lo, d)
    return d, lo


def hunks(A, B, key):
    """[a0, a1, b0, b1] of the pieces that differ, grown until the braces agree, and the pairs of equal lines"""
    S = difflib.SequenceMatcher(None, [key(l) for l in A], [key(l) for l in B], autojunk=False)
    H = [[i1, i2, j1, j2] for t, i1, i2, j1, j2 in S.get_opcodes() if t != "equal"]
    out = []
    while H:
        h = H.pop(0)
        while balance(A[h[0]:h[1]]) != balance(B[h[2]:h[3]]) and H:
            n = H.pop(0)
            h = [h[0], n[1], h[2], n[3]]
        out.append(h)
    return out, [(i1 + k, j1 + k) for t, i1, i2, j1, j2 in S.get_opcodes() if t == "equal" for k in range(i2 - i1)]


class Pair:
    """T and L of one function, L's lines written with T's names and types"""
    def __init__(self, T, L):
        T = re.sub(r"\bt(\d+)\b", lambda m: "v%d" % (int(m.group(1)) + 500), T)
        L = re.sub(r"\bL(\d+)\b(?=[:;]| *$)", lambda m: "L%d" % (int(m.group(1)) + 500), flat(L), flags=re.M)
        self.T, self.L = rcread.Src(T), rcread.Src(L)
        A, B = self.T.body, self.L.body
        _H, eq = hunks(A, B, norm)
        vote = collections.Counter()
        for i, k in eq:
            x, y = VAR.findall(A[i]), VAR.findall(B[k])
            if len(x) == len(y):
                vote.update(zip(y, x))
        self.ren, used = {}, set()
        for (y, x), _n in vote.most_common():
            if y not in self.ren and x not in used and self.fits(y, x):
                self.ren[y] = x
                used.add(x)
        self.heads()
        self.B = [self.fix(l) for l in B]
        self.H, _eq = hunks(A, self.B, lambda l: norm(l, True))
        self.extra = {}
        for d in self.L.decl:
            v = VAR.findall(d)[-1]
            if v not in self.ren:
                self.extra[self.other(v)] = self.types(d[:d.rindex(v)]) + self.other(v) + d[d.rindex(v) + len(v):]

    @staticmethod
    def other(v):
        return "v%d" % (int(v[1:]) + 1000)

    def fits(self, y, x):
        p, q = self.L.type(y), self.T.type(x)
        if p[1] or q[1]:
            return p == q
        if p[0] == q[0]:
            return True
        flt = ("f4", "f8")
        return p[0] in NUM and q[0] in NUM and (p[0] in flt) == (q[0] in flt) and \
            not re.search(r"&%s\b" % y, "\n".join(self.L.body))

    def heads(self):
        """what L's lines need in front of T, and how L's names are spelled there"""
        a, b = self.T.head[:-1], self.L.head[:-1]
        self.st, self.sub, add = {}, {}, []
        fa = {}
        pat = re.compile(r'^extern "C" (__declspec\(\w+\) )?(.*?) (\w+)(\[\]|\(.*\))?;')
        for l in a:
            m = pat.match(l)
            if m:
                fa[m.group(3)] = (m.group(2), m.group(4) or "")
        for l in b:
            m = re.match(r"^(?:struct|union) (\w+)", l)
            if m and l not in a and any(re.match(r"^(?:struct|union) %s\b" % m.group(1), x) for x in a):
                self.st[m.group(1)] = "L" + m.group(1)
        for l in b:
            m = pat.match(l)
            if l in a or l.startswith(("typedef", "//", "#include")):
                continue
            if not m:
                if l.startswith("template") and any(x[:30] == l[:30] for x in a):
                    continue
                add.append(self.types(l))
                continue
            ty, nm, tail = m.group(2), m.group(3), m.group(4) or ""
            if nm not in fa:
                add.append(self.types(l))
            elif tail.startswith("("):
                if fa[nm] != (ty, tail):
                    self.sub[nm] = ("call", "((%s(*)%s)%s)" % (ty, tail, nm))
            elif fa[nm] != (ty, tail):
                self.sub[nm] = ("data", "((%s*)&%s)" % (ty, nm) if tail else "(*(%s*)&%s)" % (self.types(ty), nm))
        self.add = add
        self.inc = any(l.startswith("#include") for l in b) and not any(l.startswith("#include") for l in a)

    def types(self, l):
        for k, v in self.st.items():
            l = re.sub(r"\b%s\b" % k, v, l)
        return l

    def fix(self, l):
        """a line of L in T's names"""
        pt, tt = self.L.formals(), self.T.formals()
        for nm, (kind, s) in self.sub.items():
            l = re.sub(r"\b%s\(" % nm if kind == "call" else r"\b%s\b" % nm, lambda m: s + "(" * (kind == "call"), l)

        def one(m):
            v = m.group(1)
            if v[0] == "a":
                p, q, x = pt.get(v), tt.get(v), v
            else:
                x = self.ren.get(v)
                if x is None:
                    return self.other(v)
                p, q = self.L.type(v)[0], self.T.type(x)[0]
            if p == q or q is None or re.match(r" = ", m.string[m.end(1):]) or p not in NUM or q not in NUM:
                return x
            return "((%s)%s)" % (p, x)
        l = re.sub(r"\b([av]\d+)\b", one, self.types(l))
        m = re.match(r"^([av]\d+) = (.*);$", l)
        if m:
            q = self.T.type(m.group(1))[0] if m.group(1)[0] == "v" else tt.get(m.group(1))
            if q in NUM:
                l = "%s = (%s)(%s);" % (m.group(1), q, m.group(2))
        m = re.match(r"^return (.*);$", l)
        r = re.search(r'^(?:extern "C" )?(.*?) ?rt_fn\(', self.T.head[-1])
        if m and r:
            l = "return;" if r.group(1) == "void" else "return (%s)(%s);" % (r.group(1), m.group(1)) if r.group(1) in NUM else l
        return l

    def make(self, on):
        """T with the places `on` spelled as in L"""
        s = self.T.copy()
        b, i = [], 0
        for k, h in enumerate(self.H):
            if k in on:
                b += self.T.body[i:h[0]] + self.B[h[2]:h[3]]
                i = h[1]
        s.body = b + self.T.body[i:]
        s.head = ["#include <intrin.h>"] * self.inc + s.head[:-1] + (self.add if on else []) + s.head[-1:]
        t = "\n".join(s.body)
        s.decl += [d for v, d in self.extra.items() if re.search(r"\b%s\b" % v, t)]
        return s

    def close(self, k):
        """place k with the other places it needs: every variable that is read must be written somewhere"""
        on = {k}
        for _ in range(12):
            s = self.make(on)
            t = "\n".join(s.body)
            miss = set()
            for v in set(VAR.findall(t)):
                ty = s.type(v)
                if not re.search(r"\b%s = |&%s\b" % (v, v), t) and ty[0] in NUM and not ty[1]:
                    miss.add(v)
            new = set(on)
            lab = {x for x in re.findall(r"\bgoto (L\d+);", t) if not re.search(r"^%s:" % x, t, re.M)}
            for n, h in enumerate(self.H):
                for x in lab if n not in on else ():
                    if any(l.startswith(x + ":") for l in self.B[h[2]:h[3]]) or \
                            any(re.search(r"\bgoto %s;" % x, l) for l in self.T.body[h[0]:h[1]]):
                        new.add(n)
                for v in miss if n not in on else ():
                    w = re.compile(r"\b%s\b" % v)
                    if any(w.search(l) for l in (self.B[h[2]:h[3]] if int(v[1:]) > 1000 else self.T.body[h[0]:h[1]])):
                        new.add(n)
            if new == on:
                break
            on = new
        return frozenset(on)


def place(addr, L, secs=5.0):
    r = {"addr": addr}
    va, n = int(addr, 16), rctruth.size_of(addr)
    T = json.load(open(FIX / (addr + ".json")))["text"]
    F = [list(f) for f in rcread.L0_flags(addr)]
    for f in F:
        T = named(T, addr, f)

    def zero(t, f):
        return rcbatch.run([(0, t, va, n)], f)[0].get("rows") == 0
    if re.search(r"^\s*\{ \w+ ", T, re.M):
        q = flat(T)
        r["scopes"] = not any(zero(q, f) for f in F)
        if not r["scopes"]:
            T = q
    p = Pair(T, L)
    fl = next((f for f in F if zero(p.make(set()).text(), f)), None)
    if fl is None:
        q = rcbatch.run([(0, p.make(set()).text(), va, n)], F[0])[0]
        r["err"] = "T is not exact here: %s %s" % (q.get("rows"), [l[-90:] for l in (q.get("err") or "").split("\n") if "error" in l][:1])
        return r
    G = []
    for k in range(len(p.H)):
        g = p.close(k)
        if g not in G:
            G.append(g)
    Q = rcbatch.run([(k, p.make(g).text(), va, n) for k, g in enumerate(G)], fl) if G else {}
    ok = frozenset()
    r["places"] = []
    for k, g in enumerate(G):
        if Q[k].get("ok") and Q[k].get("rows") == 0 and zero(p.make(ok | g).text(), fl):
            ok |= g
    for k, g in enumerate(G):
        if g <= ok:
            r["places"].append({"kind": "harmless"})
            continue
        if any(h < g for h in G if not h <= ok):              # a smaller group inside is looked at on its own
            continue
        x = [l for m in sorted(g) for l in p.T.body[p.H[m][0]:p.H[m][1]]]
        y = [l for m in sorted(g) for l in p.B[p.H[m][2]:p.H[m][3]]]
        q = {"kind": "open", "rows": Q[k].get("rows") if Q[k].get("ok") else None, "T": x, "L": y}
        if Q[k].get("ok"):
            b, o, _n = rcread.search(rcread.Src(p.make(g).text()), va, n, fl, secs=secs)
            q["best"] = b
            if b == 0:
                q["kind"], q["log"] = "found", list(o.log)
        else:
            q["err"] = [l[-100:] for l in (Q[k].get("err") or "").split("\n") if "error" in l][:1]
        r["places"].append(q)
    return r


def _job(q):
    a, L, secs = q
    try:
        return place(a, L, secs)
    except Exception:
        import traceback
        return {"addr": a, "err": traceback.format_exc()[-400:]}


def show(P, kind, n=None):
    N = 0
    for r in P:
        if r.get("err"):
            print("==", r["addr"], "ERR", r["err"][-200:].replace("\n", " "))
        for q in r.get("places", []):
            if q["kind"] != kind or kind == "harmless":
                continue
            N += 1
            if n and N > n:
                return
            print("==", r["addr"], q["kind"], "rows", q.get("rows"), "best", q.get("best"), q.get("log") or q.get("err") or "")
            for l in q["T"][:12]:
                print("     T  " + l[:150])
            for l in q["L"][:12]:
                print("     L  " + l[:150])


def main(argv):
    o = dict(x.split("=", 1) for x in argv if re.match(r"^\w+=", x))
    A = [x for x in argv if not re.match(r"^\w+=", x)]
    if A[0] == "show":
        show([json.loads(l) for l in open(LOW / ("open_%s.jsonl" % A[1]))], A[2] if len(A) > 2 else "open", int(o.get("n", 0)))
        return
    import rcprint
    from concurrent.futures import ProcessPoolExecutor
    R = {}
    for t in A[1].split(","):
        for l in open(LOW / (t + ".jsonl")):
            q = json.loads(l)
            R[q["addr"]] = q
    W = []
    for x in A[2:]:
        for a in [x] if x.startswith("0x") else rcprint.sample(x):
            if a not in R or R[a].get("rows") == 0 or not R[a].get("text") or not (FIX / (a + ".json")).exists():
                continue
            if json.load(open(FIX / (a + ".json"))).get("code") is True:
                W.append((a, R[a]["text"], float(o.get("secs", 5))))
    C = collections.Counter()
    with open(LOW / ("open_%s.jsonl" % o.get("out", "last")), "w") as f, ProcessPoolExecutor(int(o.get("procs", 2))) as ex:
        for r in ex.map(_job, W):
            f.write(json.dumps(r) + "\n")
            f.flush()
            C["functions"] += 1
            C["not usable"] += "err" in r
            for q in r.get("places", []):
                C[q["kind"] if q["kind"] != "open" or q["rows"] is not None else "does not compile alone"] += 1
            K = {q["kind"] for q in r.get("places", [])}
            C["functions with nothing open"] += "err" not in r and "open" not in K
    print(dict(C))


if __name__ == "__main__":
    main(sys.argv[1:])
