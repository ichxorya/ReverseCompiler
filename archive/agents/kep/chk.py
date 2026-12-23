"""chk.py: the examples of this topic's rules, rows now (0 = exact)"""
import sys as _s, pathlib as _p; _R = _p.Path(__file__).resolve().parents[3]; _s.path[:0] = [str(_R / "rc"), str(_R / "scripts")]; from rcpath import in_project; _here = str(_R / "scripts")  # noqa: E401,E402,E702
import sys
import rcread, rcbatch, rctruth
E = {"late": "0x1420d1a30 0x1420d1bb0 0x142255af0", "over": "0x142200d00 0x14205fd60", "iv": "0x140046880 0x1402ac4c0 0x1401024d0 0x1401201a0",
     "unf": "0x1414fdda0 0x141738f00 0x14179a5f0", "inc": "0x1403dd400 0x1414afaa0 0x140788d60", "wide": "0x14075d3f0 0x141054460 0x140044c40",
     "mset": "0x1429766d0 0x141b25df0 0x1403800d0", "csel": "0x140306340 0x14050c290 0x140c7d070"}
for k, v in E.items():
    for a in v.split():
        T = {o: rcread.start(a, {k: "0"} if o else {}) for o in (0, 1)}
        R = rcbatch.run([(o, t, int(a, 16), rctruth.size_of(a)) for o, t in T.items()], list(rcread.L0_flags(a)[0]))
        print(k, a, "with", rcread.dist(R[0]), "without", rcread.dist(R[1]))
