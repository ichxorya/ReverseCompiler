#include <string.h>
typedef unsigned char u1; typedef signed char s1; typedef unsigned short u2; typedef short s2; typedef unsigned u4; typedef int s4; typedef unsigned __int64 u8; typedef __int64 s8;
extern "C" void g(int); extern "C" void g2(int); extern "C" void h(u4); extern "C" s4 k(); extern "C" u1 kb(); extern "C" void fb(s8, u1); extern "C" void fi(s8, s4);
struct A { s4 x; u4 y; u1 b; s1 sb; u2 w; s2 sw; s8 q; u8 uq; u1 b2; };
extern "C" void a01(A* a) { switch (a->b) { case 0: g(1); } }
extern "C" void a02(A* a) { switch (a->b) { case 5: g(1); } }
extern "C" void a03(A* a) { switch (a->w) { case 0x165: g(1); } }
extern "C" void a04(A* a) { switch (a->w) { case 0x165: g(1); break; case 0x200: g(2); } }
extern "C" void a05(A* a) { switch (a->sb) { case 0: g(1); } }
extern "C" void a06(A* a) { switch (a->x & 15) { case 9: g(1); } }
extern "C" void a07(A* a) { if (a->w == 0x165) g(1); }
extern "C" void a08(A* a) { s4 v = a->b; if (v == 0) g(1); }
extern "C" void a09(A* a) { s4 v = a->b; if (!v) g(v); else g2(v); }
extern "C" void a10(A* a) { if ((a->y & 0xffff) == 0x165) g(1); }
extern "C" void a11(A* a, s4 i) { fb(0, i == 3 ? 1 : 0); }
extern "C" void a12(A* a, s4 i) { fb(0, i == 3 && a->x == 4 && a->y == 7); }
extern "C" void a13(A* a, s4 i) { fi(0, i == 3 && a->x == 4 && a->y == 7); }
extern "C" void a14(A* a, s4 i) { u1 v; if (i == 3 && a->x == 4 && a->y == 7) v = 1; else v = 0; fb(0, v); }
extern "C" void a15(A* a, s4 i) { s4 v; if (i == 3 && a->x == 4 && a->y == 7) v = 1; else v = 0; fb(0, (u1)v); }
extern "C" void a16(A* a, s4 i) { bool v; if (i == 3 && a->x == 4 && a->y == 7) v = true; else v = false; fb(0, v); }
extern "C" s4 b01(A* a, s4 i) { if (i) { if (kb()) memset(&a->b2, 0, 1); else memset(&a->b2, 1, 1); } return 1; }
extern "C" s4 b02(A* a, s4 i) { if (i) { if (kb()) a->b2 = 0; else a->b2 = 1; } return 1; }
extern "C" bool b03(A* a, s4 i) { if (i) { if (kb()) a->b2 = 0; else a->b2 = 1; } return true; }
extern "C" u1 b04(A* a) { if (a) return (a->w >> 14) & 1; return 0; }
extern "C" bool b05(A* a, A** r, A** s) { *r = 0; *s = 0; if (!a) return false; if (a->b == 74) { *s = a; return true; } if (a->b == 63) { *r = a; return true; } return false; }
extern "C" u1 b06(s4* r, u1 m) { return (kb() & m) != 0; }
extern "C" void b07(A* a, s4 m) { if (a->b & m) g(1); }
extern "C" void b08(A* a, u1 m) { if (a->b & m) g(1); }
extern "C" bool b09(A* a, s4 m) { if (a->b & m) return true; return (m & 1) != 0; }
extern "C" bool b10(A* a, s4 m) { if (a->b & m) return true; return m & 1; }
extern "C" bool b11(s4 a) { return (a & 1) != 0; }
extern "C" bool b12(s4 a, s4 b) { return (a & b) != 0; }
extern "C" bool b13(s4 a) { s4 one = 1; return (a & one) != 0; }
extern "C" bool b14(s4 a, s4 n) { return (a & (1 << n)) != 0; }
