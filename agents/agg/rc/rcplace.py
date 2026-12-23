"""rcplace.py - where to put how many unused locals so that the operand lists come out as in the game.

The optimizer orders the operands of commutative operations by a key whose low part is a hash of SYMBOL NUMBERS
(rcchain.py). A symbol number is a pool slot handed out in allocation order (rcpool.py), and the compiler numbers a
function's locals in the order of their FIRST USE in the statement stream (measured 2026-12-22, runs/probe/
order.cpp: declared a, b, c and used c, b, a -> numbered c, b, a; parameters first). So an unused local placed
before a statement takes the next number there and moves every later one. Inside an inlined helper it is numbered
once per expansion, when that expansion is read.

rcnum.py handles one block at one place. This tool handles every statement of the draft as a place:
  1. one compile with a named marker local before every statement gives the allocation event(s) of each place,
  2. the pool replay gives the symbol numbers for any count at any place,
  3. the sort model gives the operand lists that turn round (the expression optimizer's last sort: it alone decides
     the emitted order, measured with the forced-order oracle on MovieImpl::Advance, 2026-12-22),
  4. all settings (place x count) fall into a few thousand DISTINCT outcomes (Advance: 376,832 settings -> 1,737),
  5. the outcomes are ranked with the oracle's sensitivity table (rcflip.py ADDR single -> runs/flip/ADDR.json:
     the rows each list costs or repairs when forced alone; first-order sum) and compiled best first,
  6. the best compiled plan becomes the base and one more block is searched on top of it (--depth).

  rcplace.py ADDR [--src F] [--fn NAME] pos                       the places and their allocation events
  rcplace.py ADDR [--src F] [--fn NAME] [--table JSON] solve [--nmax 2048] [--depth 2] [--budget 240] [--out F]
Without a sensitivity table the outcomes that turn the fewest lists are compiled first. Every compiled plan is
kept in runs/place/ADDR.json.
"""
import collections
import hashlib
import json
import re
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
from rcpath import ROOT  # noqa: E402

PMARK = re.compile(r"^__kqp(\d+)$")
FLIPS = ROOT / "runs" / "flip"
PLACE = ROOT / "runs" / "place"
PROBES = (1, 31, 32, 33, 64, 1023, 1024, 1025)      # counts that tell two allocation points apart


def sha(src):
    return hashlib.sha1(src.encode("utf-8", "replace")).hexdigest()[:16]


def mark_lines(src, lines):
    """the source with one named marker local before each of the given (0-based) lines"""
    L = src.split("\n")
    for i in sorted(set(lines), reverse=True):
        ind = L[i][:len(L[i]) - len(L[i].lstrip())]
        L.insert(i, "%sint __kqp%d = 0; (void)__kqp%d;" % (ind, i, i))
    return "\n".join(L)


def pads_at(src, plan):
    """plan = {0-based line: count} -> the source with COUNT unused locals before each line (sortcheck's form)"""
    L = src.split("\n")
    ids = [int(x) for x in re.findall(r"\b__kq(\d+)\b", src)]
    q = max(ids) + 1 if ids else 0
    for i in sorted(plan, reverse=True):
        n = int(plan[i])
        if n <= 0:
            continue
        ind = L[i][:len(L[i]) - len(L[i].lstrip())]
        L[i:i] = ["%sint __kq%d = 0; (void)__kq%d;" % (ind, q + k, q + k) for k in range(n)]
        q += n
    return "\n".join(L)


class Model:
    def __init__(self, addr, src=None, flags=None, fn=None, modes=("lw",), say=print):
        import rcalloc
        import rcchain
        import rcflip
        import rcpool
        import rcwhy
        self.rcchain = rcchain
        self.say = say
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
        self.fn = fn
        t0 = time.time()
        self.name, self.ev, self.nm, _d = rcalloc.records_named(self.src, self.flags, fn)
        if not self.ev:
            raise ValueError("no allocation record for %s" % fn)
        self.L = rcpool.Layout(self.ev)
        self.F = rcpool.Fast(self.L)
        self.parts = []
        for mode in modes:
            cname, recs, _d2 = rcchain.records(self.src, self.flags, self.name, False, mode)
            if not recs:
                continue
            G, mk0, _st = rcchain.build(recs, mode)
            roots = rcchain.movable(G, mk0)
            # units over the optimizer passes (same structure, rcflip.structure); the last instance of a unit is
            # its final order
            ids = rcflip.structure(recs)
            last = {}
            for i in roots:
                r = recs[i]
                u = ids[i]
                j = last.get(u)
                if j is None or (r.get("ps", 0), i) >= (recs[j].get("ps", 0), j):
                    last[u] = i
            final = sorted(set(last.values()))
            self.parts.append({"mode": mode, "recs": recs, "G": G, "mk0": mk0, "roots": roots, "final": final,
                               "need": rcchain.closure(G, final), "ids": ids, "unit": {ids[i]: i for i in final}})
        self.sids = self._sids([(pi, i) for pi, P in enumerate(self.parts) for i in P["need"]], closed=True)
        self.places = None
        self.exact = None
        say("%s %s: %d allocation events; %s (%.0f s)"
            % (self.addr, (self.name or "?")[:50], len(self.ev),
               ", ".join("%s %d lists (%d final)" % (P["mode"], len(P["roots"]), len(P["final"])) for P in self.parts),
               time.time() - t0))

    # ---- helpers
    def _sids(self, items, closed=False):
        """symbol numbers the records in items read (items = [(part, record)])"""
        out = set()
        for pi, i in items:
            for o in self.parts[pi]["recs"][i]["ops"]:
                for x in (o, o.get("base") or {}, o.get("index") or {}):
                    if isinstance(x, dict) and x.get("sid") is not None:
                        out.add(x["sid"])
        return sorted(out)

    def subset(self, roots):
        """a cheap evaluator for some final lists only: roots = [(part, record)] -> f(inserts) = those that turn"""
        by = collections.defaultdict(list)
        for pi, i in roots:
            by[pi].append(i)
        need = {pi: self.rcchain.closure(self.parts[pi]["G"], rs) for pi, rs in by.items()}
        sids = self._sids([(pi, i) for pi, ns in need.items() for i in ns])

        def f(ins):
            if not ins:
                return frozenset()
            new = self.F.numbers(ins, want=sids)
            ren = lambda s: new.get(s, s)                   # noqa: E731
            out = set()
            for pi, rs in by.items():
                P = self.parts[pi]
                got = self.rcchain.whatif(P["G"], P["mk0"], need[pi], rs, ren)
                out.update((pi, i) for i in got)
            return frozenset(out)
        return f

    def flips(self, ins):
        """every final list that a set of inserts [(class, count, event)] turns round -> {(part, record)}"""
        if not ins:
            return frozenset()
        new = self.F.numbers(ins, want=self.sids)
        ren = lambda s: new.get(s, s)                       # noqa: E731
        out = set()
        for pi, P in enumerate(self.parts):
            got = self.rcchain.whatif(P["G"], P["mk0"], P["need"], P["final"], ren)
            out.update((pi, i) for i in got)
        return frozenset(out)

    def text(self, pi, i):
        P = self.parts[pi]
        return "%s %s" % (P["mode"], self.rcchain.rtext(P["recs"][i], P["G"][i]))

    # ---- the places
    def find_places(self):
        """-> {0-based source line: (allocation events in the UNMARKED stream)}; one traced compile"""
        import rcalloc
        import rccl
        import rcbase
        if self.places is not None:
            return self.places
        L = self.src.split("\n")
        cand = rcbase.code_lines(L)
        fl = [f for f in self.flags if f != "/w"] + ["/w"]
        msrc = None
        for _ in range(6):
            msrc = mark_lines(self.src, cand)
            c = rccl.compile_text(msrc, fl)
            if not c.get("rc"):
                break
            out = c.get("out") or ""
            bad = set(int(x) for x in re.findall(r"__kqp(\d+)", out))
            if not bad:
                # error lines of the marked file -> the markers next to them
                order = sorted(cand)
                at = {ln + k: ln for k, ln in enumerate(order)}          # marked line index -> candidate
                for m in re.finditer(r"\((\d+)\)\s*:\s*(?:fatal )?error", out):
                    n = int(m.group(1)) - 1
                    for x in range(n - 2, n + 3):
                        if x in at:
                            bad.add(at[x])
            if not bad:
                raise ValueError("the marked source does not compile: %s" % out[-300:])
            cand = [i for i in cand if i not in bad]
        else:
            raise ValueError("the marked source does not compile after 6 rounds")
        name, ev, nm, _d = rcalloc.records_named(msrc, self.flags, self.fn)
        if not ev:
            raise ValueError("no allocation record for the marked source")
        places = collections.defaultdict(list)
        k, live, rest = 0, set(), []
        for i, (e, n) in enumerate(zip(ev, nm)):
            m = PMARK.match(n) if n else None
            if e[0] == "A" and m:
                places[int(m.group(1))].append(i - k)
                live.add(e[2])
                k += 1
            elif e[0] == "F" and e[2] in live:
                live.discard(e[2])
                k += 1
            else:
                if e[0] == "A" and e[2] in live:
                    live.discard(e[2])                       # the number went to another symbol
                rest.append((e[0], e[1], e[3], e[4]))
        base = [(e[0], e[1], e[3], e[4]) for e in self.ev]
        self.exact = rest == base
        if not self.exact:
            d = next((j for j, (a, b) in enumerate(zip(rest, base)) if a != b), min(len(rest), len(base)))
            self.say("note: the marked stream differs from the draft's at event %d (%d against %d events): places "
                     "are approximate after it" % (d, len(rest), len(base)))
        self.places = {ln: tuple(es) for ln, es in places.items()}
        return self.places

    # ---- the wanted lists
    def wanted(self, path=None):
        """the units rcflip found (single / gt) as final lists of both sorts -> ({(part, record)}, text)"""
        p = Path(path) if path else FLIPS / (self.addr + ".json")
        if not p.exists():
            return set(), "no wanted lists (%s missing)" % p.name
        d = json.loads(p.read_text(encoding="utf-8"))
        if d.get("src_sha") and d["src_sha"] != sha(self.src):
            return set(), "the wanted lists in %s are for another source" % p.name
        out, miss = set(), 0
        for w in d.get("want") or []:
            hit = [(pi, P["unit"][w["unit"]]) for pi, P in enumerate(self.parts) if w.get("unit") in P["unit"]]
            if hit:
                out.update(hit)
            else:
                miss += 1
        return out, "%d wanted lists from %s (%d of its %d units have no movable final list)" % (
            len(out), p.name, miss, len(d.get("want") or []))

    def gains(self, path=None):
        """the forced-order sensitivity table (rcflip.py single) -> ({unit: rows forced alone - base rows}, text)"""
        p = Path(path) if path else FLIPS / (self.addr + ".json")
        if not p.exists():
            return {}, "no sensitivity table (%s missing; rcflip.py %s single writes it)" % (p.name, self.addr)
        d = json.loads(p.read_text(encoding="utf-8"))
        if d.get("src_sha") and d["src_sha"] != sha(self.src):
            return {}, "the sensitivity table in %s is for another source" % p.name
        g = {t["unit"]: t["rows"] - d["base_rows"] for t in d.get("table") or []
             if t.get("rows") is not None and t.get("unit")}
        return g, "%d units in the sensitivity table %s; %d lower the rows when forced alone" % (
            len(g), p.name, sum(1 for v in g.values() if v < 0))

    def predict(self, S, gain):
        """first-order row change of a set of turned lists: the sum of their single effects; a list without a
        measurement counts +1"""
        return sum(gain.get(self.parts[pi]["ids"][i], 1) for pi, i in S)

    # ---- the search
    def points(self, say=None):
        """the distinct allocation points; of points that renumber the watched symbols alike (probe counts) only
        the first -> [(events, 0-based line)]"""
        say = say or self.say
        if getattr(self, "_points", None) is None:
            places = self.find_places()
            byev = collections.OrderedDict()
            for ln in sorted(places):
                byev.setdefault(places[ln], ln)
            sig = collections.OrderedDict()
            for es, ln in byev.items():
                k = tuple(tuple(sorted(self.F.numbers([(4, d, e) for e in es], want=self.sids).items())) for d in PROBES)
                sig.setdefault(k, (es, ln))
            self._points = list(sig.values())
            say("%d places, %d distinct allocation points, %d that renumber the watched symbols differently%s"
                % (len(places), len(byev), len(self._points), "" if self.exact else " (places approximate)"))
        return self._points

    def outcomes(self, nmax=2048, base_ins=(), skip=(), say=None, deadline=None):
        """every setting of ONE more block of unused locals (allocation point x count) -> the final lists it turns,
        grouped: {set of (part, record): (count, line)}, the smallest count of each set. A complete enumeration is
        kept for the next call with the same arguments."""
        memo = getattr(self, "_outs", None)
        if memo is None:
            memo = self._outs = {}
        key = (nmax, tuple(base_ins), tuple(sorted(skip)))
        if key in memo:
            return memo[key]
        allfin = sorted((pi, i) for pi, P in enumerate(self.parts) for i in P["final"])
        f = self.subset(allfin)
        out, cut = {}, False
        for es, ln in self.points(say):
            if ln in skip:
                continue
            if deadline and time.time() > deadline:
                cut = True
                break
            for d in range(1, nmax + 1):
                S = f(list(base_ins) + [(4, d, e) for e in es])
                if S and (S not in out or d < out[S][0]):
                    out[S] = (d, ln)
        if not cut:
            memo[key] = out
        return out

    def control(self, gain, nmax=2048, budget=55, seeds=(1, 2, 3), say=None):
        """equal-budget check of the ranking (Codex, hub 3645): BUDGET outcomes best predicted first against BUDGET
        outcomes drawn at random, once per seed -> (draft rows, best rows ranked, [best rows per random draw])"""
        import random
        import rcblock
        say = say or self.say
        r0, _rows = rcblock.compile_rows(self.addr, self.src, self.flags)
        outs = self.outcomes(nmax, say=say)
        ranked = sorted(outs.items(), key=lambda kv: (self.predict(kv[0], gain), len(kv[0]), kv[1][0]))
        cache = {}

        def best_of(lst):
            best = r0["rows"]
            for S, (d, ln) in lst:
                if S not in cache:
                    r, _x = rcblock.compile_rows(self.addr, pads_at(self.src, {ln: d}), self.flags)
                    cache[S] = r["rows"] if r else None
                if cache[S] is not None and cache[S] < best:
                    best = cache[S]
            return best
        top = best_of(ranked[:budget])
        rnd = []
        for sd in seeds:
            lst = list(outs.items())
            random.Random(sd).shuffle(lst)
            rnd.append(best_of(lst[:budget]))
        return r0["rows"], top, rnd

    def solve(self, gain=None, nmax=2048, depth=2, budget=240, say=None, deadline=None):
        """-> (draft rows, best rows, best plan {0-based line: count}, tried [{"rows", "plan", "pred", "lists"}])"""
        import rcblock
        say = say or self.say
        gain = gain or {}
        r0, _rows = rcblock.compile_rows(self.addr, self.src, self.flags)
        if not r0:
            return None, None, {}, []
        best = (r0["rows"], {})
        base_ins, tried, seen = [], [], {frozenset()}
        places = self.find_places()
        for level in range(depth):
            t0 = time.time()
            if deadline and time.time() > deadline:
                break
            outs = self.outcomes(nmax, base_ins, skip=best[1], say=say,
                                 deadline=t0 + 0.6 * (deadline - t0) if deadline else None)
            ranked = sorted(outs.items(), key=lambda kv: (self.predict(kv[0], gain), len(kv[0]), kv[1][0]))
            say("block %d: %d distinct outcomes of %d settings (%.0f s); compiling up to %d, best predicted first"
                % (level + 1, len(outs), len(self.points()) * nmax, time.time() - t0, budget))
            t0, n, cur = time.time(), 0, best
            for S, (d, ln) in ranked:
                if S in seen:
                    continue
                seen.add(S)
                if n >= budget or (deadline and time.time() > deadline):
                    break
                n += 1
                plan = dict(best[1])
                plan[ln] = d
                r, _rows = rcblock.compile_rows(self.addr, pads_at(self.src, plan), self.flags)
                got = r["rows"] if r else None
                pred = self.predict(S, gain)
                tried.append({"rows": got, "plan": {str(k): v for k, v in plan.items()}, "pred": pred, "lists": len(S)})
                if got is not None and got < cur[0]:
                    cur = (got, plan)
                    say("  %3d rows: %s (compile %d, predicted %+d, %d lists turned)"
                        % (got, ", ".join("%d before line %d" % (c, l + 1) for l, c in sorted(plan.items())), n, pred, len(S)))
                    if got == 0:
                        break
            say("block %d: %d compiles (%.0f s), %d -> %d rows" % (level + 1, n, time.time() - t0, best[0], cur[0]))
            if cur[0] >= best[0]:
                break
            best = cur
            base_ins = [(4, c, e) for l, c in sorted(best[1].items()) for e in places[l]]
            if best[0] == 0:
                break
        PLACE.mkdir(parents=True, exist_ok=True)
        (PLACE / (self.addr + ".json")).write_text(json.dumps(
            {"addr": self.addr, "src_sha": sha(self.src), "draft_rows": r0["rows"], "rows": best[0],
             "plan": {str(k): v for k, v in best[1].items()}, "tried": tried}, indent=0), encoding="utf-8")
        return r0["rows"], best[0], best[1], tried


def lane_step(addr, src=None, flags=None, secs=600, say=None, nmax=2048):
    """the pipeline lane's step, inside SECS (order after the hub round with Codex, 2026-12-22):
      1. the placement model enumerates every outcome of one block of unused locals (no compile),
      2. only the lists some outcome turns are tested, and lists that always turn together as ONE bundle: each bundle
         forced in the running compiler (rcflip), one light compile,
      3. the outcomes are compiled best predicted first (Model.solve).
    Lists no placement can turn are not tested here; `rcflip.py ADDR single` tests all of them (a list that repairs
    rows there and is unreachable here names a lever the search lacks).
    -> {"units", "outcomes", "reachable", "bundles", "tested", "lower", "base_rows", "rows", "plan", "tried",
        "text" (the best candidate, when it lowers the rows), "note"}"""
    import rcflip
    say = say or (lambda *_a: None)
    t_end = time.time() + secs
    F = rcflip.Flip(addr, src, flags)
    U = F.units(True)
    out = {"units": len(U), "lower": 0}
    if not U:
        out["note"] = "no operand list is decided by symbol numbers"
        return out
    M = Model(addr, F.src, F.flags, say=say)
    outs = M.outcomes(nmax, deadline=time.time() + 0.35 * secs, say=say)
    member = collections.defaultdict(set)                   # unit -> the outcomes that turn it
    for n, S in enumerate(outs):
        for pi, i in S:
            member[M.parts[pi]["ids"][i]].add(n)
    bundles = collections.defaultdict(list)                 # lists that always turn together: one forced compile
    for u in sorted(member):
        if u in U:
            bundles[tuple(sorted(member[u]))].append(u)
    out.update(outcomes=len(outs), reachable=len(member), bundles=len(bundles))
    if not bundles:
        out["note"] = "no placement of unused locals turns a symbol-number-decided list"
        return out
    b = F.run(())
    if b.get("rows") is None:
        out["note"] = "base compile failed: %s" % str(b.get("error"))[:120]
        return out
    base, gain, table = b["rows"], {}, []
    for us in sorted(bundles.values(), key=lambda us: (-len(us), us)):
        if time.time() > t_end - 0.4 * secs:
            break
        x = F.run([it for u in us for it in U[u]])
        if x.get("rows") is None:
            continue
        gain[us[0]] = x["rows"] - base                      # the bundle's effect counts once in an outcome's sum
        for u in us[1:]:
            gain[u] = 0
        table.append({"units": us, "rows": x["rows"]})
    out.update(base_rows=base, tested=len(table), lower=sum(1 for v in gain.values() if v < 0))
    FLIPS.mkdir(parents=True, exist_ok=True)
    (FLIPS / (addr + ".bundles.json")).write_text(json.dumps(
        {"addr": addr, "src_sha": sha(F.src), "base_rows": base, "bundles": table}), encoding="utf-8")
    if not out["lower"]:
        out["note"] = "no reachable bundle lowers the rows when forced (%d tested)" % len(table)
        return out
    r0, rows, plan, tried = M.solve(gain, nmax=nmax, deadline=t_end, say=say)
    out.update(rows=rows, plan={str(k): v for k, v in plan.items()}, tried=len(tried))
    if plan and rows is not None and r0 is not None and rows < r0:
        out["text"] = pads_at(M.src, plan)
    return out


def main(argv):
    if len(argv) < 2:
        print(__doc__)
        return 2
    a = argv[1:]
    opt = lambda k, d=None: a[a.index(k) + 1] if k in a else d   # noqa: E731
    src = open(opt("--src"), encoding="utf-8").read() if "--src" in a else None
    cmd = next((x for x in a[1:] if x in ("pos", "solve")), "pos")
    M = Model(a[0], src, fn=opt("--fn"))
    if cmd == "pos":
        pl = M.find_places()
        print("%d places; marked stream %s the draft's" % (len(pl), "equals" if M.exact else "DIFFERS from"))
        L = M.src.split("\n")
        for ln in sorted(pl)[:int(opt("--n", 60))]:
            print("  line %5d  events %-28s %s" % (ln + 1, " ".join(str(e) for e in pl[ln][:5]) + (" .. (%d)" % len(pl[ln]) if len(pl[ln]) > 5 else ""), L[ln].strip()[:90]))
        return 0
    gain, note = M.gains(opt("--table"))
    print(note)
    r0, rows, plan, tried = M.solve(gain, int(opt("--nmax", 2048)), int(opt("--depth", 2)), int(opt("--budget", 240)))
    if r0 is None:
        print("the draft does not compile")
        return 1
    print("draft %d rows -> best %d rows%s (%d plans compiled)"
          % (r0, rows, "" if not plan else " with " + ", ".join("%d unused locals before line %d" % (c, l + 1)
                                                                 for l, c in sorted(plan.items())), len(tried)))
    if "--out" in a and plan:
        Path(opt("--out")).write_text(pads_at(M.src, plan), encoding="utf-8", newline="\n")
        print("written", opt("--out"))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
