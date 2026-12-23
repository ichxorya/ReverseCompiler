"""rctruth: the stored true texts of game functions, and the first one that verifies byte-exact.

Sources (lookup only, nothing is changed):
  ours     local/truth/ours.sqlite `items` (state 'submitted' or 'taken', source not empty)
  foreign  local/truth/solves.jsonl (the other teams' solves, one JSON object per line; an address index of
           byte offsets is built once and cached in local/truth/truth_index.json, rebuilt when the file changes)

  truths(addr)    -> [(origin, text)]  ours first, then the foreign records in file order; equal texts once
  verified(addr)  -> {"origin", "text", "flags", "rows": 0, "name", "tried"} for the first text that compiles to 0
                     differing rows under one of the function's flag sets (rcbench.flag_sets_of), the function found
                     by name (FUN_<addr>, the debug record's name) or by the picker (rcwhy.pick_target: the listing's
                     function closest to the game's instructions, for class members and other names); None when no
                     text verifies. Results (also the misses) are cached in local/truth/truth_cache.jsonl.

  python rc/rctruth.py count              per size class: game functions, functions with a stored text
  python rc/rctruth.py show ADDR          the stored texts' origins and sizes
  python rc/rctruth.py verify ADDR..      verified() of each address (cached)
"""
import hashlib
import json
import os
import sqlite3
import sys
import time
from pathlib import Path

from rcpath import ROOT  # noqa: E402

OUT = ROOT / "runs"
DB = ROOT / "local" / "truth" / "ours.sqlite"
FOREIGN = ROOT / "local" / "truth" / "solves.jsonl"
INDEX = ROOT / "local" / "truth" / "truth_index.json"
CACHE = ROOT / "local" / "truth" / "truth_cache.jsonl"
CLASSES = [(0, 32), (32, 60), (60, 120), (120, 300), (300, 900), (900, 1 << 40)]

_IDX = {}
_OURS = {}
_CACHE = {}


def _norm(a):
    return "0x%x" % int(a, 16)


def foreign_index():
    """{address: [byte offset of each record]} of solves.jsonl, cached with the file's size and mtime"""
    if _IDX:
        return _IDX
    st = FOREIGN.stat()
    key = "%d:%d" % (st.st_size, int(st.st_mtime))
    if INDEX.exists():
        d = json.loads(INDEX.read_text(encoding="utf-8"))
        if d.get("key") == key:
            _IDX.update(d["idx"])
            return _IDX
    idx = {}
    with open(FOREIGN, "rb") as fh:
        off = 0
        for line in fh:
            if line.strip():
                r = json.loads(line)
                if (r.get("source") or "").strip():
                    idx.setdefault(_norm(r["address"]), []).append(off)
            off += len(line)
    tmp = INDEX.with_suffix(".tmp")
    tmp.write_text(json.dumps({"key": key, "idx": idx}), encoding="utf-8")
    os.replace(tmp, INDEX)
    _IDX.update(idx)
    return _IDX


def ours_set():
    """addresses with a stored text of our own"""
    if not _OURS:
        c = sqlite3.connect("file:%s?mode=ro" % DB.as_posix(), uri=True)
        for a, in c.execute("select addr from items where state in ('submitted','taken') and source is not null "
                            "and length(trim(source)) > 0"):
            _OURS[_norm(a)] = True
    return _OURS


def has_truth(addr):
    a = _norm(addr)
    return a in ours_set() or a in foreign_index()


def truths(addr):
    a = _norm(addr)
    out, seen = [], set()
    c = sqlite3.connect("file:%s?mode=ro" % DB.as_posix(), uri=True)
    for st, src in c.execute("select state, source from items where addr=? and state in ('submitted','taken') "
                             "and source is not null", (a,)):
        if (src or "").strip() and src not in seen:
            seen.add(src)
            out.append(("ours:%s" % st, src))
    offs = foreign_index().get(a, [])
    if offs:
        with open(FOREIGN, "rb") as fh:
            for off in offs:
                fh.seek(off)
                r = json.loads(fh.readline())
                src = r.get("source") or ""
                if src.strip() and src not in seen:
                    seen.add(src)
                    out.append(("foreign:%s:%s" % (r.get("team"), r.get("status")), src))
    return out


def size_of(addr):
    import pdbfull
    import rcdec
    return rcdec._kit_size(addr) or (pdbfull.get(addr) or {}).get("size")


def build(addr, text, flags, G=None):
    """compile text under flags and compare the target function with the game: the named function (FUN_<addr>,
    the debug record's name) and the picker's choice are both scored, the fewer rows win.
    -> {"ok", "rows", "name", "res"} or {"ok": False, "err"}"""
    import rccl
    import rccmp
    import rccoff
    import rcwhy
    va = int(addr, 16)
    r = rccl.compile_text(text, [f for f in flags if f != "/w"] + ["/w"], want_obj=True)
    if r["rc"] or not r.get("obj"):
        return {"ok": False, "err": (r["out"] or "")[-600:]}
    if G is None:
        G = rccmp.game(va, size_of(addr))
    names = []
    try:
        import rcbase
        hint = rcbase.target_name(addr, text)
    except Exception:                                      # noqa: BLE001
        hint = None
    for nm in ((rccl.pick(r["funcs"], hint) if hint else None), rccl.pick(r["funcs"], "FUN_%x" % va),
               rcwhy.pick_target(r["funcs"], G, va)):
        if nm and nm not in names:
            names.append(nm)
    if not names:
        return {"ok": False, "err": "function not in the listing"}
    obj = rccoff.Obj(r["obj"])
    best = None
    for nm in names:
        O = rccmp.ours(r["funcs"][nm], obj, nm, va)
        res = rccmp.compare(G, O, obj)
        res["G"], res["O"], res["name"] = G, O, nm
        if best is None or res["rows"] < best["rows"]:
            best = {"ok": True, "rows": res["rows"], "name": nm, "res": res}
    return best


def _load_cache():
    if not _CACHE and CACHE.exists():
        for l in CACHE.read_text(encoding="utf-8").split("\n"):
            if l.strip():
                r = json.loads(l)
                _CACHE[r["addr"]] = r
    return _CACHE


def verified(addr, max_texts=8, refresh=False):
    """the first stored text at 0 rows under one of the function's flag sets (cached, misses too)"""
    import rcbench
    import rccmp
    a = _norm(addr)
    c = _load_cache()
    T = truths(a)
    md5s = [hashlib.md5(t.encode("utf-8")).hexdigest()[:12] for _o, t in T]
    if not refresh and a in c and c[a].get("md5s") == md5s:
        r = c[a]
        if not r.get("ok"):
            return None
        return {"origin": r["origin"], "text": T[md5s.index(r["md5"])][1], "flags": r["flags"].split(), "rows": 0,
                "name": r.get("name"), "tried": r.get("tried")}
    va = int(a, 16)
    G = rccmp.game(va, size_of(a))
    sets = [s for s in rcbench.flag_sets_of(a, G) if not any(f.startswith("/compiler:") for f in s)]
    rec = {"addr": a, "md5s": md5s, "ok": False, "tried": 0, "t": time.strftime("%Y-%m-%d %H:%M:%S"), "rows": []}
    got = None
    for i, (org, text) in enumerate(T[:max_texts]):
        for fl in sets:
            rec["tried"] += 1
            b = build(a, text, fl, G)
            rec["rows"].append(b["rows"] if b["ok"] else None)
            if b["ok"] and b["rows"] == 0:
                got = (i, org, text, fl, b["name"])
                break
        if got:
            break
    if got:
        i, org, text, fl, nm = got
        rec.update(ok=True, origin=org, md5=md5s[i], flags=" ".join(fl), name=nm)
    if not sets:
        rec["why"] = "no supported flag set"
    with open(CACHE, "a", encoding="utf-8") as fh:
        fh.write(json.dumps(rec) + "\n")
    c[a] = rec
    if not got:
        return None
    return {"origin": got[1], "text": got[2], "flags": got[3], "rows": 0, "name": got[4], "tried": rec["tried"]}


def count():
    F = json.load(open(ROOT / "local" / "f4check" / "function_index.json", encoding="utf-8"))["functions"]
    ours, fi = ours_set(), foreign_index()
    print("size class   functions  with a text      %   ours only  foreign only   both   (kinds pdata + leaf, the "
          "benchmark's population)")
    tot = [0, 0, 0, 0, 0]
    for lo, hi in CLASSES:
        A = [f["address"].lower() for f in F if lo <= f["size"] < hi and f["kind"] in ("pdata", "leaf")]
        o = sum(1 for x in A if _norm(x) in ours and _norm(x) not in fi)
        g = sum(1 for x in A if _norm(x) in fi and _norm(x) not in ours)
        b = sum(1 for x in A if _norm(x) in fi and _norm(x) in ours)
        n = o + g + b
        for k, v in enumerate((len(A), n, o, g, b)):
            tot[k] += v
        print("%5d-%-6s %9d %11d  %5.1f %% %10d %13d %6d" % (lo, hi if hi < (1 << 40) else "up", len(A), n,
                                                              100.0 * n / max(1, len(A)), o, g, b))
    print("all          %9d %11d  %5.1f %% %10d %13d %6d" % (tot[0], tot[1], 100.0 * tot[1] / max(1, tot[0]),
                                                           tot[2], tot[3], tot[4]))


def main(argv):
    cmd = argv[0] if argv else "count"
    if cmd == "count":
        count()
    elif cmd == "show":
        for org, t in truths(argv[1]):
            print("%-50s %6d chars" % (org, len(t)))
    elif cmd == "verify":
        for a in argv[1:]:
            t0 = time.time()
            v = verified(a, refresh="--refresh" in argv) if not a.startswith("--") else None
            if a.startswith("--"):
                continue
            print("%s %s %.1fs" % (a, ("0 rows: %s, %s, %s" % (v["origin"], " ".join(v["flags"]), v["name"]))
                                   if v else "no verified text", time.time() - t0))


if __name__ == "__main__":
    main(sys.argv[1:])
