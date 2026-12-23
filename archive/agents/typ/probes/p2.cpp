typedef unsigned char u1; typedef signed char s1; typedef unsigned short u2; typedef short s2; typedef unsigned u4; typedef int s4; typedef unsigned __int64 u8; typedef __int64 s8;
extern "C" void k0(); extern "C" u1 kb(); extern "C" s4 k(); extern "C" u2 kw();
extern "C" void f1(s8, u1); extern "C" void f4(s8, u4); extern "C" void i4(s8, s4); extern "C" void f2(s8, u2); extern "C" void g1(s8, u1, u1);
struct A { s4 x; u4 y; u1 b; s1 sb; u2 w; s2 sw; s8 q; u8 uq; };
extern "C" void a01(s8 a, u1 b) { k0(); f1(a, b); }
extern "C" void a02(s8 a, u1 b) { k0(); f4(a, b); }
extern "C" void a03(s8 a, u2 b) { k0(); f2(a, b); }
extern "C" void a04(s8 a, u2 b) { k0(); f4(a, b); }
extern "C" void a05(s8 a, s4 b) { k0(); f1(a, (u1)b); }
extern "C" void a06(s8 a, s4 b) { k0(); f4(a, (u1)b); }
extern "C" void a07(s8 a, s4 b) { f1(a, (u1)b); }
extern "C" void a08(s8 a, s4 b) { f4(a, (u1)b); }
extern "C" void a09(s8 a, u1 b) { f1(b, (u1)a); }
extern "C" void a10(s8 a) { f1(a, kb() & 0xef); }
extern "C" void a11(s8 a) { f4(a, kb() & 0xef); }
extern "C" void a12(s8 a) { f4(a, (u1)(kb() & 0xef)); }
extern "C" void a13(s8 a) { f1(a, kb()); }
extern "C" void a14(s8 a) { f4(a, kb()); }
extern "C" void a15(s8 a) { g1(a, 1, 1); }
extern "C" void a16(s8 a) { f1(a, k() != 0); }
extern "C" void a17(s8 a) { f4(a, k() != 0); }
extern "C" void a18(A* a) { f1(0, a->b); f4(0, a->b); }
extern "C" void a19(A* a) { u1 v = a->b; f1(0, v); if (v) k0(); }
extern "C" void a20(A* a) { u1 v = a->b; f4(0, v); if (v) k0(); }
extern "C" void a21(s8 a, u1 b, u1 c) { k0(); f1(a, b | c); }
extern "C" void a22(s8 a, u1 b, u1 c) { k0(); f4(a, b | c); }
extern "C" void a23(s8 a, u1 b, u1 c) { k0(); f1(a, b + c); }
extern "C" void a24(s8 a, u1 b, u1 c) { k0(); f4(a, (u1)(b + c)); }
extern "C" void a25(s8 a, s1 b) { k0(); i4(a, b); }
extern "C" void a26(s8 a, s1 b) { k0(); f1(a, b); }
