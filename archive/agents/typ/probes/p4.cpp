typedef unsigned char u1; typedef signed char s1; typedef unsigned short u2; typedef short s2; typedef unsigned u4; typedef int s4; typedef unsigned __int64 u8; typedef __int64 s8;
extern "C" void g(int); extern "C" void g2(int); extern "C" void h(u4); extern "C" s4 k(); extern "C" u1 kb(); extern "C" void fb(s8, u1); extern "C" void fi(s8, s4);
struct A { s4 x; u4 y; u1 b; s1 sb; u2 w; s2 sw; s8 q; u8 uq; u1 b2; };
#define E3 (i == 3 && a->x == 4 && a->y == 7)
extern "C" void a01(A* a, s4 i) { u1 v = E3; fb(0, v); }
extern "C" void a02(A* a, s4 i) { u1 v = E3 ? 1 : 0; fb(0, v); }
extern "C" void a03(A* a, s4 i) { s4 v = E3 ? 1 : 0; fb(0, (u1)v); }
extern "C" void a04(A* a, s4 i) { bool v = E3; fb(0, v); }
extern "C" void a05(A* a, s4 i) { fb(0, (u1)(E3 ? 1 : 0)); }
extern "C" void a06(A* a, s4 i) { a->b2 = E3; }
extern "C" void a07(A* a, s4 i) { a->b2 = E3 ? 1 : 0; }
extern "C" void a08(A* a, s4 i) { u1 v = E3; a->b2 = v; }
extern "C" void a09(A* a, s4 i) { if E3 a->b2 = 1; else a->b2 = 0; }
extern "C" void a10(A* a, s4 i) { u1 v; if E3 v = 1; else v = 0; a->b2 = v; }
extern "C" void a11(A* a, s4 i) { s4 v; if E3 v = 1; else v = 0; a->b2 = v; }
extern "C" u1 b01(A* a, s4 i) { return E3; }
extern "C" u1 b02(A* a, s4 i) { u1 v = E3; return v; }
extern "C" u1 b03(A* a, s4 i) { s4 v = E3; return v; }
extern "C" u1 b04(A* a, s4 i) { return E3 ? 1 : 0; }
extern "C" bool b05(A* a, s4 i) { return E3; }
extern "C" bool b06(A* a, s4 i) { bool v = E3; return v; }
extern "C" bool b07(A* a, s4 i) { return E3 ? true : false; }
extern "C" bool b08(A* a, s4 i) { return (E3) != 0; }
inline bool in1(A* a, s4 i) { return E3; }
extern "C" bool b09(A* a, s4 i) { return in1(a, i); }
inline bool in2(A* a, s4 i) { if (i == 3) { if (a->x == 4 && a->y == 7) return true; } return false; }
extern "C" bool b10(A* a, s4 i) { return in2(a, i); }
extern "C" bool b11(A* a, s4 i) { if (a) return in1(a, i); return a->x < k(); }
extern "C" bool b12(A* a, s4 i) { bool r; if (i) r = a->x < k(); else r = E3; return r; }
extern "C" bool b13(A* a, s4 i) { return i ? a->x < k() : E3; }
extern "C" s4 c01(A* a, s4 i) { if (i) a->b2 = kb() || a->b2; return 1; }
extern "C" s4 c02(A* a, s4 i) { if (i) a->b2 = (kb() || a->b2) ? 1 : 0; return 1; }
extern "C" s4 c03(A* a, s4 i) { if (i) { u1 v = kb() || a->b2; a->b2 = v; } return 1; }
extern "C" void d01(A* a) { switch (a->b) { case 0: g(1); break; case 1: break; } }
extern "C" void d02(A* a) { s4 v = a->b; if (v) { return; } g(1); }
extern "C" void d03(A* a) { s4 v = *(volatile u1*)&a->b; if (v) { return; } g(1); }
extern "C" void d04(A* a) { s4 v = 0; if (a) v = a->b; if (v) { return; } g(1); }
extern "C" void d05(A* a) { if (a && a->b == 0) g(1); }
extern "C" void d06(A* a) { u1 v = a->b; if ((s4)v == 0) g(1); }
extern "C" void d07(A* a) { if ((a ? a->b : 1) == 0) g(1); }
extern "C" void d08(A* a) { if ((a ? (s4)a->b : 1) == 0) g(1); }
