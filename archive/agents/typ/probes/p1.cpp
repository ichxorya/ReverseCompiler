typedef unsigned char u1; typedef signed char s1; typedef unsigned short u2; typedef short s2; typedef unsigned u4; typedef int s4; typedef unsigned __int64 u8; typedef __int64 s8;
extern "C" void g(int); extern "C" void h(u4); extern "C" s4 k();
struct A { s4 x; u4 y; u1 b; s1 sb; u2 w; s2 sw; s8 q; u8 uq; };
extern "C" void a01(A* a) { if ((a->x & 31) > 9) g(1); }
extern "C" void a02(A* a) { if ((a->y & 31) > 9) g(1); }
extern "C" void a03(A* a) { if ((a->x & 31) == 9) g(1); }
extern "C" void a04(A* a) { if ((a->x & 31) == 8) g(1); }
extern "C" void a05(A* a) { if ((a->x & 8) == 8) g(1); }
extern "C" void a06(A* a) { if ((a->x & 143) == 10) g(1); }
extern "C" void a07(A* a) { if ((u1)(a->x & 143) == 10) g(1); }
extern "C" void a08(A* a) { s4 v = a->x; h(v); if ((v & 31) > 9) g(1); }
extern "C" void a09(A* a) { s4 v = a->x; h(v); if ((u1)(v & 31) > 9) g(1); }
extern "C" void a10(A* a) { if ((a->x & 0x1ff) > 9) g(1); }
extern "C" void a11(A* a) { if ((a->y >> 27) > 9) g(1); }
extern "C" void a12(A* a) { if ((a->y >> 24) > 9) g(1); }
extern "C" void a13(A* a) { if ((a->x & 3) == 0 || (a->x & 3) == 1) g(1); }
extern "C" void a14(A* a) { if ((a->y & 3) == 0 || (a->y & 3) == 1) g(1); }
extern "C" void a15(A* a) { if ((a->x & 3) <= 1) g(1); }
extern "C" void a16(A* a) { if ((a->y & 3) <= 1) g(1); }
extern "C" void a17(A* a) { switch (a->x & 3) { case 0: case 1: g(1); } }
extern "C" void a18(A* a) { s4 v = a->x & 3; if (v == 0 || v == 1) g(1); }
extern "C" void a19(A* a) { if ((a->q & 31) > 9) g(1); }
extern "C" void a20(A* a) { if ((a->uq & 31) > 9) g(1); }
extern "C" void a21(A* a) { if ((a->uq >> 60) > 9) g(1); }
extern "C" void a22(A* a) { if ((a->y & 0xffff) == 1000) g(1); }
extern "C" void a23(A* a) { if ((a->y & 0xfff) == 1000) g(1); }
extern "C" void a24(A* a) { u4 v = a->y; h(v); if ((v & 0xffff) == 1000) g(1); }
extern "C" void a25(A* a) { u4 v = a->y; h(v); if ((u2)v == 1000) g(1); }
extern "C" void a26(A* a) { if ((a->w & 0xfff) == 1000) g(1); }
extern "C" void a27(A* a) { if ((a->w >> 12) == 3) g(1); }
extern "C" void a28(A* a) { if ((a->w >> 12) > 3) g(1); }
extern "C" void a29(A* a) { if ((a->b & 31) > 9) g(1); }
extern "C" void a30(A* a) { if ((a->b >> 4) > 9) g(1); }
extern "C" void a31(A* a) { s4 v = a->b; if (v > 9) g(v); }
extern "C" void a32(A* a) { u1 v = a->b; if (v > 9) g(v); }
extern "C" void a33(A* a, s4 i) { if ((a->x & 31) > (i & 31)) g(1); }
extern "C" void a34(A* a, u4 i) { if ((a->x & 255) > (i & 255)) g(1); }
extern "C" void a35(A* a, s4 i) { if ((a->x & 255) > (i & 255)) g(1); }
extern "C" void a36(A* a, s4 i) { if ((a->x & 255) == (i & 255)) g(1); }
extern "C" void a37(A* a, s4 i) { if ((a->x & 255) > 9) g(1); }
extern "C" void a38(A* a, s4 i) { if ((a->y & 255) > 9) g(1); }
extern "C" void a39(A* a, s4 i) { if (((a->x & 31) + 1) > 9) g(1); }
extern "C" void a40(A* a, s4 i) { if (((a->x & 31) | 64) == 65) g(1); }
extern "C" u1 b01(A* a) { return (a->x & 31) > 9; }
extern "C" u1 b02(A* a) { return (a->x & 31) == 9; }
extern "C" s4 b03(A* a) { return (a->x & 31) == 9 ? 3 : 7; }
