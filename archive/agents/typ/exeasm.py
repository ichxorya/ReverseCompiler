"""exeasm.py ADDR.. : instructions of the function in the exe"""
import sys as _s, pathlib as _p; _R = _p.Path(__file__).resolve().parents[3]; _s.path[:0] = [str(_R / "rc"), str(_R / "scripts")]; from rcpath import in_project; _here = str(_R / "scripts")  # noqa: E401,E402,E702
import sys
import rctruth, rcpe, rccmp
for a in sys.argv[1:]:
    va, z = int(a, 16), rctruth.size_of(a)
    print("==", a, z)
    for i in rccmp.MD.disasm(rcpe.image().read(va, z), va): print("  %x %s %s" % (i.address & 0xfff, i.mnemonic, i.op_str))
