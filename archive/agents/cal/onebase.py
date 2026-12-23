"""onebase.py DIR OUT SECS ADDR..|@LIST: the whole reader with the modules of DIR (basex = the state the copy started from), 2 processes; every worker says where its
modules come from, a mixture stops the run"""
import sys as _s, pathlib as _p; _R = _p.Path(__file__).resolve().parents[3]; _s.path[:0] = [str(_R / "rc"), str(_R / "scripts")]; from rcpath import in_project; _here = str(_R / "scripts")  # noqa: E401,E402,E702
import sys, json, time, os
DIR = sys.argv[1].replace("\\", "/").rstrip("/")
sys.path.insert(0, DIR)


def work(q):
    import rcread
    r = rcread.one(q)
    D = sorted({m.__file__.replace("\\", "/").rsplit("/", 1)[0] for n, m in list(sys.modules.items()) if n.startswith("rc") and getattr(m, "__file__", None)})
    return r, D


if __name__ == "__main__":
    import heavy
    from concurrent.futures import ProcessPoolExecutor
    A = [a for x in sys.argv[4:] for a in (json.load(open(x[1:])) if x[0] == "@" else [x])]
    heavy.turn(); t0 = time.time()
    with ProcessPoolExecutor(2) as ex, open(in_project("runs/low/%s.jsonl") % sys.argv[2], "w", encoding="utf-8", newline="\n") as f:
        for r, D in ex.map(work, [(a, {"secs": float(sys.argv[3]), "tops": 2}) for a in A], chunksize=1):
            assert [os.path.normcase(d) for d in D] == [os.path.normcase(DIR)], D
            f.write(json.dumps(r) + "\n"); f.flush()
            print(r["addr"], "first", r.get("low"), "rows", r.get("rows"), "%.0f s" % (r.get("sec") or 0), str(r.get("how"))[:160], flush=True)
    print("done, %.0f s, modules from %s" % (time.time() - t0, D))
