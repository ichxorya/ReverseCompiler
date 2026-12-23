import sys as _s, pathlib as _p; _R = _p.Path(__file__).resolve().parents[3]; _s.path[:0] = [str(_R / "rc"), str(_R / "scripts")]; from rcpath import in_project; _here = str(_R / "scripts")  # noqa: E401,E402,E702
import sys, collections, struct, time
sys.path.insert(0, in_project("local/ext_src"))
import rcpe, pdbfull, ext_pairs as XP
for p in sys.argv[1:]:
    d = in_project("local/ext_build/%s/link/%s") % (p, p); t0 = time.time()
    im = rcpe.Image(d + ".dll"); m = pdbfull.MSF(d + ".pdb"); P = pdbfull.scan(m); pub = XP.publics(m)
    print("==", p, "base %x" % im.base, [(s[0], hex(s[1]), hex(s[2])) for s in im.secs], "procs", len(P), "publics", len(pub), "pdata", len(im.rf), "%.1fs" % (time.time() - t0))
    rf = {r[0]: r[1] - r[0] for r in im.rf}
    C = collections.Counter(); ex = {}
    for rva, q in P.items():
        k = "no pdata" if rva not in rf else "same" if rf[rva] == q["len"] else "pdata shorter" if rf[rva] < q["len"] else "pdata longer"
        C[k] += 1; ex.setdefault(k, []).append((hex(rva), q["name"][:60], q["len"], rf.get(rva)))
    print(C); print({k: v[:3] for k, v in ex.items() if k != "same"})
    un = [r for r in rf if r not in P]; print("pdata without proc", len(un), collections.Counter((pub.get(r) or "?none")[:9] for r in un).most_common(12))
    print("noproc in .text publics", [pub[r] for r in sorted(pub) if r not in P and r < im.secs[1][1] and r not in rf][:12])
    stub = [n for r, n in pub.items() if r not in P and r not in rf and r < im.secs[1][1] and im.read(im.base + r, 16) == b"\xcc" * 16]
    print("stubs", len(stub), [n for n in stub if n[0] != "?"])
    imp = sorted(r for r, n in pub.items() if n.startswith("__imp_")); print("imports", len(imp), hex(imp[0]) if imp else "", hex(imp[-1]) if imp else "")
