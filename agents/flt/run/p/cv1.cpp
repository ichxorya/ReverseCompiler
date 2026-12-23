typedef float f4; typedef unsigned char u1;
extern "C" void g(); extern "C" void h(f4);
extern f4 GV; extern const f4 GC; struct S { static const f4 SC; static f4 SV; };
extern "C" void c_1(f4* a) { a[0] = GC * a[1]; a[2] = GC * a[3]; }
extern "C" void v_1(f4* a) { a[0] = GV * a[1]; a[2] = GV * a[3]; }
extern "C" void s_1(f4* a) { a[0] = S::SC * a[1]; a[2] = S::SC * a[3]; }
extern "C" void c_2(f4* a) { h(GC); h(GC); }
extern "C" void v_2(f4* a) { h(GV); h(GV); }
extern "C" void c_3(f4* a) { a[0] = a[1] * GC; a[2] = a[3] * GC; }
extern "C" void v_3(f4* a) { a[0] = a[1] * GV; a[2] = a[3] * GV; }
extern "C" void l_3(f4* a) { a[0] = a[1] * 24.0f; a[2] = a[3] * 24.0f; }
extern "C" f4 c_4(f4* a) { return a[0] - GC; }
extern "C" f4 c_5(f4* a) { return a[0] * GC + a[1] * GC; }
extern "C" f4 l_5(f4* a) { return a[0] * 24.0f + a[1] * 24.0f; }
extern "C" f4 l_4(f4* a) { return a[0] - 24.0f; }
extern "C" f4 l_6(f4* a, f4 b) { return (a[0] - 24.0f) * (b - 24.0f); }
extern "C" f4 c_6(f4* a, f4 b) { return (a[0] - GC) * (b - GC); }
extern "C" f4 l_7(f4* a, f4 b) { return a[0] / 24.0f + b / 32.0f; }
extern "C" f4 c_7(f4* a, f4 b) { return a[0] / GC; }
extern "C" f4 l_8(f4* a, f4 b) { f4 n = 0; while (b >= 1.0f) { b -= 1.0f; n += b; } return n; }
extern "C" f4 l_9(f4* a, f4 b) { f4 n = 0; while (b >= 1.0f) { b -= 1.0f; g(); } return b; }
extern "C" f4 l_10(f4* a, f4 b) { if (b >= 1.0f) b -= 1.0f; return b; }
extern "C" f4 l_11(f4* a, f4 b) { b = a[0]; if (b >= 1.0f) { b -= 1.0f; a[0] = b; } b = a[1]; if (b >= 1.0f) { b -= 1.0f; a[1] = b; } return b; }
