"""rcflip.py - the forced-order oracle: which operand lists must be the other way round for the game's code.

The optimizer sorts the operands of commutative operations by a key (rcchain.py), in two routines: the factoring
sort (FactCanonSort, an inline merge sort) and the expression optimizer's sort (OptLeftWeightTree, a merge sort
with a comparator). This tool runs the REAL compiler under the tracer and, for chosen lists only, relinks the
sorted list before the compiler stores it back into its node (rcchain.flip_run). Nothing else is touched:
the node's own key, common subexpressions and code selection then run on the forced order, so the object code
shows exactly what that order does. Used to
  - prove that a draft's residue is operand order (all wanted lists forced together -> the rows that are left),
  - find the wanted lists without reading the assembly by hand,
  - hand them to the numbering inverse (rcplace.py / rcnum.py) as its target.

  rcflip.py ADDR [--src F] [--fn NAME] lists [--all] [--n N]   the lists whose order symbol numbers decide
  rcflip.py ADDR [--src F] [--fn NAME] flip MODE:ID[,MODE:ID...]   compile with these lists forced; differing rows
  rcflip.py ADDR [--src F] [--fn NAME] single [--all] [--out F]   every unit forced alone (units + 1 compiles)
  rcflip.py ADDR [--src F] [--fn NAME] gt [--all] [--rounds 3] [--out F]
                                                               residue test (2 * sqrt(units) compiles a round)
MODE is fact or lw, ID the index of the list's sort among the target function's sorts of that routine ("mi";
stable for one source + flag set). A node is sorted in several optimizer passes: all lists with the same structure
(operation, operands down to symbols, order ignored) are ONE unit and are forced together.
Forced = every run of operands with equal rank and count reversed; only inside such runs can symbol numbers change
the order. The operands' keys stay with their positions, so the node's own key keeps its unforced value and the
lists above it sort as in the base compile.
Only the expression optimizer's sort is forced by default: on the known-answer function (MovieImpl::Advance
without its 1,025 unused locals, 69 rows) forcing the six true units there gives 0 rows, forcing them in the
factoring sort alone changes nothing (69 rows). --fact adds the factoring sort's lists.

single: the whole sensitivity table, one compile per unit: rows, base addresses repaired, addresses broken. Units
with a gain are then forced for good, best first, each kept only when the rows go down.
gt (residue test): unit k is forced in the run of k mod p and in the run of k mod q (p, q coprime, p*q >= units:
about sqrt(units) units per run). A differing game address repaired in exactly one run of each family names its
unit by the two residues. Owners are forced for good and the test repeats on what is left.
History: a first design inverted HALF of all lists per run (binary code, 2*log2 runs); on a 10 KB function that
broke 700-1,800 rows per run and hid every repair (1 of 85 addresses owned, 2026-12-22). Forcing a right list
breaks rows, so a run must force few lists. It also let a forced list change its node's key: the list above then
turned round on its own and "reverse it" put it back (the six true units of the known-answer function: 46 rows
instead of 0).
"""
import collections
import hashlib
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
from rcpath import ROOT  # noqa: E402
OUT = ROOT / "runs" / "flip"
MODES = ("lw",)                    # the last sort decides the emitted order (measured 2026-12-22, see below)


def sha(src):
    return hashlib.sha1(src.encode("utf-8", "replace")).hexdigest()[:16]


def _leaf_id(o, ren=None):
    """identity of an operand that is not an inner node, or None (ren: a renaming of symbol numbers)"""
    k = o.get("kind")
    if o.get("sid") is not None:
        return "s%d" % (ren(o["sid"]) if ren else o["sid"])
    if k == 7:
        return "c%x" % (o.get("val") or 0)
    if k == 8:
        return "f" + (o.get("fb") or "")[:16]
    if k in (5, 6):
        b, x = o.get("base"), o.get("index")
        return "m[%s,%s,%s,%s]" % (_leaf_id(b, ren) or "?" if b else "", _leaf_id(x, ren) or "?" if x else "",
                                   o.get("scale"), o.get("disp"))
    return None


def structure(recs, ren=None, ordered=None):
    """per record: the node's structure, order ignored: operation and the operands down to symbols and constants.
    An inner operand is resolved through the last record of the same node address before its parent.
    ordered: a list that receives, per record, the operands' structures in their sorted order."""
    last, out = {}, []
    for i, r in enumerate(recs):
        ids = []
        for o in r.get("ops") or []:
            s = _leaf_id(o, ren)
            if s is None:
                j = last.get(o.get("p"))
                s = out[j] if j is not None else "k%s:%x" % (o.get("kind"), o.get("op") or 0)
            ids.append(s)
        s = "(%x%s %s)" % (r["op"], ".%d" % r["inum"] if r.get("inum") is not None else "", " ".join(sorted(ids)))
        if len(s) > 96:
            s = "(%x #%s)" % (r["op"], hashlib.sha1(s.encode()).hexdigest()[:12])
        out.append(s)
        if ordered is not None:
            ordered.append(ids)
        last[r["node"]] = i
    return out


class Flip:
    def __init__(self, addr, src=None, flags=None, fn=None, modes=MODES):
        import rcchain
        import rcwhy
        self.rcchain = rcchain
        self.addr = "0x%x" % int(addr, 16)
        dsrc = dfl = None
        try:
            dsrc, dfl = rcwhy.draft_of(self.addr)
        except Exception:                                   # noqa: BLE001
            pass
        self.src = src or dsrc
        self.flags = list(flags or dfl)
        if fn is None:
            import rcbase
            try:
                fn = rcbase.target_name(self.addr, self.src)
            except Exception:                               # noqa: BLE001
                fn = None
        self.fn = self.group = None
        self.R, self.G, self.bymi, self.ids = {}, {}, {}, {}
        for m in modes:
            name, recs, _d = rcchain.records(self.src, self.flags, fn, False, m)
            if not recs:
                continue
            fnm, g = name.rsplit(" #", 1)
            if self.fn is None:
                self.fn, self.group = fnm, int(g)
            elif int(g) != self.group:
                raise ValueError("the recordings disagree on the function's group: %s against %d" % (g, self.group))
            self.R[m] = recs
            self.G[m] = rcchain.build(recs, m)[0]
            self.bymi[m] = {r["mi"]: i for i, r in enumerate(recs) if r.get("mi") is not None}
            self.ids[m] = structure(recs)
        if not self.R:
            raise ValueError("no sort records for %s" % fn)
        self.runs = 0

    # ---- the candidate lists
    @staticmethod
    def tie(r):
        ks = [o.get("key") or 0 for o in r.get("ops") or []]
        return any((a >> 16) == (b >> 16) and a != b for a, b in zip(ks, ks[1:]))

    def lists(self, hash_only=True):
        """lists of the target function the compiler sorted, two or more operands
        -> [(mode, mi, pass, record index, tie)]; tie = two neighbouring keys differ only in their hash part"""
        out = []
        for m, recs in self.R.items():
            for i, r in enumerate(recs):
                if len(r.get("ops") or []) < 2 or r.get("mi") is None:
                    continue
                tie = self.tie(r)
                if hash_only and not tie:
                    continue
                out.append((m, r["mi"], r.get("ps", 0), i, tie))
        return out

    def units(self, hash_only=True):
        """lists grouped by structure over both sorts and all passes -> {unit: [(mode, mi), ...]}"""
        u = collections.OrderedDict()
        for m, mi, ps, i, tie in self.lists(hash_only):
            u.setdefault(self.ids[m][i], []).append((m, mi))
        return u

    def text(self, m, i):
        return "%s %s" % (m, self.rcchain.rtext(self.R[m][i], self.G[m][i] if i < len(self.G[m]) else None))

    # ---- one forced compile
    def run(self, items):
        """compile with the lists `items` [(mode, mi)] forced -> {"rows", "gaddr", "flipped", "unstable", "res"} or
        {"error"}"""
        import pdbfull
        import rccmp
        import rccoff
        import rcwhy
        va = int(self.addr, 16)
        fl = [f for f in self.flags if f != "/w"] + ["/w"]
        self.runs += 1
        if items:
            tg = {}
            for m, mi in items:
                r = self.R[m][self.bymi[m][mi]]
                tg.setdefault(m, {})[mi] = (self.rcchain.lw_sig(r), None if self.tie(r) else "rev")
            d = self.rcchain.flip_run(self.src, fl, self.group, tg)
            if d.get("flip_fn") != self.fn:
                return {"error": "group %d is %s in this run, not the target" % (self.group, d.get("flip_fn"))}
        else:
            import rccl
            c = rccl.compile_text(self.src, fl, want_obj=True)
            d = {"rc": c["rc"], "obj": c.get("obj"), "funcs": c.get("funcs"), "out": c.get("out"), "flipped": 0}
        if d.get("rc") or not d.get("obj"):
            return {"error": "compile failed: %s" % (d.get("out") or d.get("err") or "")[-200:]}
        size = pdbfull.get(self.addr)["size"]
        G = rccmp.game(va, size)
        nm = rcwhy.pick_target(d["funcs"], G, va)
        obj = rccoff.Obj(d["obj"])
        O = rccmp.ours(d["funcs"][nm], obj, nm, va)
        r = rccmp.compare(G, O, obj)
        r["G"], r["O"] = G, O
        return {"rows": r["rows"], "flipped": d.get("flipped", 0), "unstable": d.get("unstable", 0), "res": r,
                "gaddr": set(r.get("gaddr") or [])}

    def result(self, U, keys, applied, owned, b, rows0, extra=None):
        res = {"addr": self.addr, "src_sha": sha(self.src), "base_rows": rows0, "rows": b["rows"], "units": len(keys),
               "runs": self.runs,
               "want": [{"k": k, "unit": keys[k], "lists": [list(x) for x in U[keys[k]]],
                         "rec": [[m, self.bymi[m][mi]] for m, mi in U[keys[k]]],
                         "rows_at": ["%x" % x for x in owned.get(k, [])]} for k in applied],
               "left": sorted("%x" % x for x in b["gaddr"])}
        res.update(extra or {})
        return res


def _moduli(n):
    """two coprime moduli p < q = p + 1 with p * q >= n"""
    p = 2
    while p * (p + 1) < n:
        p += 1
    return p, p + 1


def _write(out, res):
    if out:
        Path(out).parent.mkdir(parents=True, exist_ok=True)
        Path(out).write_text(json.dumps(res, indent=1), encoding="utf-8")
    return res


def single_test(F, hash_only=True, say=print, out=None):
    """every unit forced alone; then the units with a gain forced for good, best first -> dict"""
    U = F.units(hash_only)
    keys = list(U)
    n = len(keys)
    b = F.run(())
    if b.get("error"):
        return {"error": b["error"]}
    rows0, D0 = b["rows"], set(b["gaddr"])
    say("%s: %d rows at %d game addresses; %d units, one compile each" % (F.addr, rows0, len(D0), n))
    table = []
    for k in range(n):
        x = F.run(U[keys[k]])
        if x.get("error"):
            table.append({"k": k, "unit": keys[k], "error": x["error"][:120]})
            continue
        rep, brk = D0 - x["gaddr"], x["gaddr"] - D0
        table.append({"k": k, "unit": keys[k], "rows": x["rows"], "rep": sorted("%x" % a for a in rep), "brk": len(brk),
                      "unstable": x.get("unstable", 0), "flipped": x.get("flipped", 0)})
        if rep or x["rows"] < rows0:
            say("  unit %3d %-44s %3d rows, repairs %d, breaks %d (%d lists%s)"
                % (k, keys[k][:44], x["rows"], len(rep), len(brk), x.get("flipped", 0),
                   ", %d unstable" % x["unstable"] if x.get("unstable") else ""))
    good = sorted((t for t in table if t.get("rows") is not None and (t["rows"] < rows0 or t["rep"])),
                  key=lambda t: (t["rows"], -len(t["rep"])))
    applied, owned = [], {}
    for rnd in range(3):                                    # a unit that only helps after another one is in
        more = False
        for t in good:
            if t["k"] in applied:
                continue
            y = F.run([x for k in applied + [t["k"]] for x in U[keys[k]]])
            if not y.get("error") and y["rows"] < b["rows"]:
                owned[t["k"]] = sorted(set(b["gaddr"]) - y["gaddr"])
                applied.append(t["k"])
                b, more = y, True
        if not more:
            break
    say("%d units repair an address alone; %d forced for good -> %d rows (base %d)" % (len(good), len(applied), b["rows"], rows0))
    return _write(out, F.result(U, keys, applied, owned, b, rows0, {"table": table}))


def residue_test(F, hash_only=True, say=print, out=None, rounds=3):
    """the units that own differing rows (see the module text) -> dict (also written to `out`)"""
    U = F.units(hash_only)
    keys = list(U)
    n = len(keys)
    if not n:
        return {"addr": F.addr, "units": 0, "want": [], "left": [], "error": "no list is decided by symbol numbers"}
    p, q = _moduli(n)
    items = lambda ks: [x for k in ks for x in U[keys[k]]]   # noqa: E731
    applied, owned, amb = [], {}, {}
    b = F.run(())
    if b.get("error"):
        return {"error": b["error"]}
    rows0 = b["rows"]
    say("%s: %d rows at %d game addresses; %d units, %d + %d runs a round" % (F.addr, rows0, len(b["gaddr"]), n, p, q))
    for rnd in range(rounds):
        D0 = set(b["gaddr"])
        if not D0:
            break
        rep = {p: [], q: []}
        for m in (p, q):
            for r_ in range(m):
                us = [k for k in range(n) if k % m == r_ and k not in applied]
                if not us:
                    rep[m].append(set())
                    continue
                x = F.run(items(applied + us))
                if x.get("error"):
                    say("  mod %d = %d: %s" % (m, r_, x["error"][:120]))
                    rep[m].append(None)
                    continue
                rep[m].append(D0 - x["gaddr"])
                say("  round %d mod %2d = %2d: %2d units forced, %4d rows, %2d addresses repaired%s"
                    % (rnd + 1, m, r_, len(us), x["rows"], len(rep[m][-1]),
                       ", %d unstable" % x["unstable"] if x.get("unstable") else ""))
        owner, amb = collections.defaultdict(list), {}
        for a_ in sorted(D0):
            A = [r_ for r_ in range(p) if rep[p][r_] and a_ in rep[p][r_]]
            B = [r_ for r_ in range(q) if rep[q][r_] and a_ in rep[q][r_]]
            if not A and not B:
                continue
            cands = [k for k in range(n) if k % p in A and k % q in B and k not in applied]
            if len(A) == 1 and len(B) == 1 and len(cands) == 1:
                owner[cands[0]].append(a_)
            else:
                amb["%x" % a_] = [A, B]
        new = sorted(owner, key=lambda k: -len(owner[k]))
        say("round %d: %d units own %d addresses; %d addresses repaired but not by one unit"
            % (rnd + 1, len(new), sum(len(v) for v in owner.values()), len(amb)))
        if not new:
            break
        x = F.run(items(applied + new))
        if not x.get("error") and x["rows"] < b["rows"] and not (set(x["gaddr"]) - D0):
            applied += new
            b = x
        else:                                               # one at a time, the unit with the most addresses first
            for k in new:
                y = F.run(items(applied + [k]))
                if not y.get("error") and y["rows"] < b["rows"]:
                    applied.append(k)
                    b = y
        for k in new:
            if k in applied:
                owned[k] = owner[k]
        say("  forced for good: %d units -> %d rows" % (len(applied), b["rows"]))
    return _write(out, F.result(U, keys, applied, owned, b, rows0, {"ambiguous": amb}))


def main(argv):
    if len(argv) < 2:
        print(__doc__)
        return 2
    a = argv[1:]
    opt = lambda k, d=None: a[a.index(k) + 1] if k in a else d   # noqa: E731
    src = open(opt("--src"), encoding="utf-8").read() if "--src" in a else None
    cmd = next((x for x in a[1:] if x in ("lists", "flip", "single", "gt")), "lists")
    F = Flip(a[0], src, fn=opt("--fn"), modes=("fact", "lw") if "--fact" in a else MODES)
    hash_only = "--all" not in a
    if cmd == "lists":
        L = F.lists(hash_only)
        U = F.units(hash_only)
        print("%s %s: %d sorted lists with 2+ operands%s (%s), %d units"
              % (F.addr, F.fn[:60], len(L), " decided by symbol numbers" if hash_only else "",
                 ", ".join("%s %d" % (m, sum(1 for x in L if x[0] == m)) for m in F.R), len(U)))
        for m, mi, ps, i, tie in L[:int(opt("--n", 400))]:
            print("  %s:%-5d p%d %s %s" % (m, mi, ps, "tie" if tie else "   ", F.text(m, i)[:170]))
        return 0
    if cmd == "flip":
        ids = [(x.split(":")[0], int(x.split(":")[1])) for x in a[a.index("flip") + 1].split(",") if x]
        b = F.run(())
        r = F.run(ids)
        print("base %s rows; with %d lists forced (%s relinked, %s unstable): %s rows"
              % (b.get("rows"), len(ids), r.get("flipped"), r.get("unstable"), r.get("rows", r.get("error"))))
        return 0
    path = opt("--out") or str(OUT / (F.addr + ".json"))
    if cmd == "single":
        res = single_test(F, hash_only, out=path)
    else:
        res = residue_test(F, hash_only, out=path, rounds=int(opt("--rounds", 3)))
    if res.get("error"):
        print(res["error"])
        return 1
    for w in res.get("want") or []:
        print("  unit %d %s lists %s rows at %s" % (w["k"], w["unit"][:60], " ".join("%s:%d" % tuple(x) for x in w["lists"])[:50],
                                                   " ".join(w["rows_at"])[:80]))
    print("%d rows -> %d with %d units forced (%d compiles); left: %s"
          % (res["base_rows"], res["rows"], len(res["want"]), res["runs"], " ".join(res.get("left") or [])[:300]))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
