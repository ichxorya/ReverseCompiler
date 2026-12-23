typedef float f4; typedef unsigned char u1; typedef int s4;
extern "C" void g(); extern "C" void h(f4); extern "C" int hh(int,int);
inline int F1(f4 f) { f4 i = (f4)(int)f; if (f - i < 0.0f) i -= 1.0f; return (int)i; }
inline f4 F2(f4 f) { f4 i = (f4)(int)f; if (f - i < 0.0f) i -= 1.0f; return i; }
inline f4 F3(f4 f) { f4 i = (f4)(int)f; if (f - i < 0.0f) return i - 1.0f; return i; }
inline f4 F4(f4 f) { f4 i = (f4)(int)f; return f - i < 0.0f ? i - 1.0f : i; }
inline int F5(f4 f) { f4 i = (f4)(int)f; if (f - i < 0.0f) { i = i - 1.0f; } return (int)i; }
inline int F6(f4 f) { f4 i = (f4)(int)f; if (f - i < 0.0f) i--; return (int)i; }
inline int F7(f4 f) { f4 i = (f4)(int)f; if (f - i < 0.0f) --i; return (int)i; }
inline int F8(f4 f) { f4 i = (f4)(int)f; f4 one = 1.0f; if (f - i < 0.0f) i -= one; return (int)i; }
inline f4 F9(f4 f) { f4 i = (f4)(int)f; if (f - i < 0.0f) i--; return i; }
inline f4 Fa(f4 f) { f4 i = (f4)(int)f; if (f - i < 0.0f) i += -1.0f; return i; }
inline f4 Fb(f4 f) { f4 i = (f4)(int)f; f4 r = f - i; if (r < 0.0f) i -= 1.0f; return i; }
inline f4 Fc(f4 f) { f4 i = (f4)(int)f; if (f - i < 0.0f) i = (f4)(i - 1.0); return i; }
#define T(n) extern "C" int t_##n(f4* p) { return hh((int)n(p[0]) >> 12, (int)n(p[1]) >> 12); }
T(F1) T(F2) T(F3) T(F4) T(F5) T(F6) T(F7) T(F8) T(F9) T(Fa) T(Fb) T(Fc)
