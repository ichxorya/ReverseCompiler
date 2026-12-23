import sys as _s, pathlib as _p; _R = _p.Path(__file__).resolve().parents[3]; _s.path[:0] = [str(_R / "rc"), str(_R / "scripts")]; from rcpath import in_project; _here = str(_R / "scripts")  # noqa: E401,E402,E702
import ctypes, ctypes.wintypes as w, sys
rm = ctypes.WinDLL("rstrtmgr"); h = w.DWORD(); key = ctypes.create_unicode_buffer(33)
class FT(ctypes.Structure): _fields_ = [("l", w.DWORD), ("h", w.DWORD)]
class UP(ctypes.Structure): _fields_ = [("pid", w.DWORD), ("t", FT)]
class PI(ctypes.Structure): _fields_ = [("p", UP), ("name", w.WCHAR * 256), ("svc", w.WCHAR * 64), ("ty", w.DWORD), ("st", w.ULONG), ("ts", w.DWORD), ("re", w.BOOL)]
rm.RmStartSession(ctypes.byref(h), 0, key); f = (w.LPCWSTR * 1)(sys.argv[1]); rm.RmRegisterResources(h, 1, f, 0, None, 0, None)
need, n, why = w.UINT(), w.UINT(60), w.DWORD(); A = (PI * 60)(); print(rm.RmGetList(h, ctypes.byref(need), ctypes.byref(n), A, ctypes.byref(why)))
print([A[i].p.pid for i in range(n.value)]); rm.RmEndSession(h)
