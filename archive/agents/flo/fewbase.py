"""few.py SECS ADDR ..: the whole reader on a handful of functions (at most 8, so no lock), result line and the changes it took"""
import sys as _s, pathlib as _p; _R = _p.Path(__file__).resolve().parents[3]; _s.path[:0] = [str(_R / "rc"), str(_R / "scripts")]; from rcpath import in_project; _here = str(_R / "scripts")  # noqa: E401,E402,E702
import sys, json, time
sys.path.insert(0, in_project("rc/rc2"))
import rcread
from concurrent.futures import ProcessPoolExecutor
if __name__ == "__main__":
    A = sys.argv[2:10]; t0 = time.time(); o = {"secs": float(sys.argv[1]), "tops": 2}
    with ProcessPoolExecutor(2) as ex:
        for r in ex.map(rcread.one, [(a, o) for a in A]):
            print(r["addr"], "size", r.get("size"), "first", r.get("low"), "rows", r.get("rows"), "how", str(r.get("how"))[:300], str(r.get("err") or "")[:200], flush=True)
            open(in_project("runs/low/flo_fewbase.jsonl"), "a", encoding="utf-8", newline="\n").write(json.dumps(r) + "\n")
    print("%.0f s" % (time.time() - t0))
