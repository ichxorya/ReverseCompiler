"""none1.py: probe: an unwind state without an action = placement new with an empty matching delete (assimp 0x140001e20, 9 rows as read)"""
import sys as _s, pathlib as _p; _R = _p.Path(__file__).resolve().parents[3]; _s.path[:0] = [str(_R / "rc"), str(_R / "scripts")]; from rcpath import in_project; _here = str(_R / "scripts")  # noqa: E401,E402,E702
import sys
sys.path.insert(0,in_project("rc")); import rcext, rcread, rcbatch
rcext.use("assimp"); a=0x140001e20; n=rcext.info(a)["size"]
H='''typedef long long s8;
struct M { M(s8 x); char c[8]; static void* operator new(size_t, void* p) { return p; } %s };
extern "C" void rt_fn(s8 a0, s8 a1, s8 a2) { new ((void*)a1) M(a2); }'''
T={"empty delete":H%"static void operator delete(void*, void*) {}","no delete":H%"","declared delete":H%"static void operator delete(void*, void*);"}
R=rcbatch.run([(k,t,a,n) for k,t in T.items()],list(rcread.L0_flags(hex(a))[0]))
for k in T: print(k, "| rows", rcread.dist(R[k]) if k in R else None, (R.get(k) or {}).get("err"), [(d[0],[str(x) for x in d[1]],[str(x) for x in d[2]]) for d in (R.get(k) or {}).get("diff") or []][:4])
