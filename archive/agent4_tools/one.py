"""python one.py ADDR [ADDR ...] [--first] [--cap N] [--text] [--opts JSON]
rcbench.one on each address (msearch, cap 40) and the v14a record for comparison.
--opts: decompile with these opts and compile the text alone (rows), no search."""
from rcpath import in_project  # noqa: E402
import sys, json, glob
from pathlib import Path
R = Path(in_project(""))
sys.path.insert(0, str(R / "tools"))
sys.path.insert(0, str(R / "tools" / "rc"))
import rcbench, rcdec, rccmp  # noqa: E402


def old(addr):
    for p in glob.glob(str(R / "work" / "rc" / "rcbench_*_v14a.jsonl")):
        for l in open(p, encoding="utf-8"):
            r = json.loads(l)
            if r["addr"] == addr:
                return Path(p).name.split("_")[1], r
    return None, {}


def main(argv):
    first = "--first" in argv
    cap = int(argv[argv.index("--cap") + 1]) if "--cap" in argv else 40
    opts = json.loads(argv[argv.index("--opts") + 1]) if "--opts" in argv else None
    addrs = [a for a in argv if a.startswith("0x")]
    for a in addrs:
        s, o = old(a)
        if opts is not None:
            if opts.get("flip"):
                opts["flip"] = [tuple(f) for f in opts["flip"]]
            txt = rcdec.decompile(a, opts)[0]
            fl = (o.get("flags") or "/O2 /GS- /MD /EHsc /GR").split()
            va = int(a, 16)
            r = rccmp.compile_and_compare(txt, fl, va, rcdec._kit_size(a))
            print(a, "rows", r.get("rows"), r.get("err", "")[-200:] if not r["ok"] else "")
            if "--text" in argv:
                print(txt)
            continue
        r = rcbench.one(a, cap, first, keep_text="--text" in argv)
        print("%s [%s] v14a first %s best %s (%s) | now first %s best %s (%s) tried %s %s" % (
            a, s, o.get("first_rows"), o.get("best_rows"), o.get("best_label"), r.get("first_rows"),
            r.get("best_rows"), r.get("best_label"), r.get("tried"), r.get("status") if r.get("status") != "ok" else ""))
        if "--text" in argv:
            print(r.get("text"))
            print(r.get("diff", "")[:3000])


if __name__ == "__main__":
    main(sys.argv[1:])
