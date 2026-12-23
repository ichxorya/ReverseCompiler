"""census compile (part 1 of agent3).
  python cz.py ADDR --init            runs/census/<addr>/truth.cpp + reader.cpp (best text of the v14a record)
  python cz.py ADDR FILE [FILE ...]   rows of each file under the bench flag set of ADDR (record's "flags");
                                      every compile is appended to runs/census/log.jsonl
  python cz.py ADDR FILE --side       also the side-by-side diff (rccmp.side)
Files are looked up in runs/census/<addr>/ when not found as given."""
from rcpath import in_project  # noqa: E402
import sys, json, time, hashlib
from pathlib import Path
R = Path(in_project(""))
sys.path.insert(0, str(R / "tools"))
sys.path.insert(0, str(R / "tools" / "rc"))
import rccmp, rccl, rccoff, rcdec  # noqa: E402

C = R / "work" / "rc" / "census"


def rec(addr):
    for s in ("11", "23"):
        for l in open(R / "work" / "rc" / ("rcbench_%s_v14a.jsonl" % s), encoding="utf-8"):
            r = json.loads(l)
            if r["addr"] == addr:
                return s, r
    return None, None


def size_of(addr):
    import pdbfull
    return rcdec._kit_size(addr) or (pdbfull.get(addr) or {}).get("size")


def truth(addr):
    import sqlite3
    db = sqlite3.connect("file:%s?mode=ro" % (R / "work" / "f4d.sqlite").as_posix(), uri=True)
    r = db.execute("select source from items where addr=? and source is not null and state in "
                   "('submitted','taken')", (addr,)).fetchone()
    return r[0] if r else None


def build(addr, text, flags):
    import rcbase
    va = int(addr, 16)
    r = rccl.compile_text(text, [f for f in flags if f != "/w"] + ["/w"], want_obj=True)
    if r["rc"] or not r.get("obj"):
        return {"ok": False, "err": (r["out"] or "")[-600:]}
    try:
        hint = rcbase.target_name(addr, text)
    except Exception:  # noqa: BLE001
        hint = None
    nm = rccl.pick(r["funcs"], hint) if hint else None
    if not nm:
        nm = rccl.pick(r["funcs"], "FUN_%x" % va)
    if not nm:
        import rcwhy
        G = rccmp.game(va, size_of(addr))
        nm = rcwhy.pick_target(r["funcs"], G, va)
    if not nm:
        return {"ok": False, "err": "function not in the listing"}
    obj = rccoff.Obj(r["obj"])
    G = rccmp.game(va, size_of(addr))
    O = rccmp.ours(r["funcs"][nm], obj, nm, va)
    res = rccmp.compare(G, O, obj)
    res["ok"] = True
    res["name"] = nm
    res["G"], res["O"] = G, O
    return res


def main(argv):
    addr = argv[0]
    d = C / addr
    d.mkdir(parents=True, exist_ok=True)
    s, r = rec(addr)
    if "--init" in argv:
        t = truth(addr)
        (d / "truth.cpp").write_text(t or "", encoding="utf-8")
        o = dict(r.get("best_opts") or {})
        if o.get("flip"):
            o["flip"] = [tuple(f) for f in o["flip"]]
        txt = rcdec.decompile(addr, o)[0]
        (d / "reader.cpp").write_text(txt, encoding="utf-8")
        print("sample", s, "size", r.get("size"), "first", r.get("first_rows"), "best", r.get("best_rows"),
              "label", r.get("best_label"), "flags", r.get("flags"))
        return
    fl = r["flags"].split()
    side = "--side" in argv
    if argv[1] == "--mk":                      # --mk OUT BASE PATCH [PATCH ...]: OUT = BASE + patches, compiled
        import re
        out, base = argv[2], argv[3]
        s = (d / base).read_text(encoding="utf-8").replace("\r\n", "\n")
        for q in [a for a in argv[4:] if not a.startswith("--")]:
            pq = Path(q) if Path(q).exists() else d / q
            pt = pq.read_text(encoding="utf-8").replace("\r\n", "\n")
            n = 0
            for m in re.finditer(r"<<<OLD\n(.*?)\n===\n(.*?)\n>>>", pt, re.S):
                old, new = m.group(1), m.group(2)
                c = s.count(old)
                if c != 1:
                    print("PATCH FAIL %s: count %d for %r" % (pq.name, c, old[:70]))
                    return
                s = s.replace(old, new, 1)
                n += 1
            if n == 0:
                print("PATCH FAIL %s: no blocks" % pq.name)
                return
        (d / out).write_text(s, encoding="utf-8")
        argv = [argv[0], out] + (["--side"] if side else [])
    for f in [a for a in argv[1:] if not a.startswith("--")]:
        p = Path(f)
        if not p.exists():
            p = d / f
        text = p.read_text(encoding="utf-8")
        t0 = time.time()
        res = build(addr, text, fl)
        out = {"addr": addr, "file": p.name, "md5": hashlib.md5(text.encode()).hexdigest()[:10],
               "ok": res["ok"], "rows": res.get("rows"), "t": time.strftime("%H:%M:%S")}
        if not res["ok"]:
            out["err"] = res["err"][-300:]
        with open(C / "log.jsonl", "a", encoding="utf-8") as fh:
            fh.write(json.dumps(out) + "\n")
        print("%-28s %s" % (p.name, ("rows %d (game %d, ours %d)" % (res["rows"], res["ng"], res["no"]))
                            if res["ok"] else "NOBUILD " + res["err"][-400:].replace("\n", " | ")))
        if side and res["ok"]:
            print(rccmp.side(res))


if __name__ == "__main__":
    main(sys.argv[1:])
