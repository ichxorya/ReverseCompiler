extern "C" int g(int); extern "C" int h(int); extern "C" void v(int);
__declspec(noinline) int a1(int x, int y) { if (g(x)) { v(1); return 0; } if (g(y)) return 0; v(2); return 1; }
__declspec(noinline) int a2(int x, int y) { int r = 0; if (g(x)) { v(1); } else if (!g(y)) { v(2); r = 1; } return r; }
__declspec(noinline) int a3(int x, int y) { if (g(x)) { v(1); return 0; } if (!g(y)) { v(2); return 1; } return 0; }
__declspec(noinline) int a4(int x, int y) { if (g(x)) { v(1); goto z; } if (g(y)) goto z; v(2); return 1; z: return 0; }
__declspec(noinline) int a5(int x) { int q = g(x); if (q) { v(1); return q; } return q; }
__declspec(noinline) int a6(int x) { int q = g(x); if (q) { v(1); } return q; }
__declspec(noinline) int a7(int x, int y) { if (!g(x)) return 0; if (!g(y)) return 0; v(3); return 0; }
__declspec(noinline) int a8(int x, int y) { if (g(x)) if (g(y)) v(3); return 0; }
__declspec(noinline) void a9(int x, int y) { if (!g(x)) return; if (!g(y)) return; v(3); }
__declspec(noinline) void b1(int x, int y) { if (g(x)) if (g(y)) v(3); }
__declspec(noinline) int b2(int x, int y) { if (g(x)) { v(1); return 1; } if (g(y)) { v(3); return 1; } v(4); return 1; }
__declspec(noinline) int b3(int x, int y) { if (g(x)) { v(1); } else if (g(y)) { v(3); } else v(4); return 1; }
