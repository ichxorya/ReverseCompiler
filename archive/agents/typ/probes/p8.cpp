typedef long long s8; typedef unsigned long long u8; typedef int s4; typedef unsigned u4; typedef short s2; typedef unsigned short u2; typedef signed char s1; typedef unsigned char u1;
extern "C" void g(s8);
struct B { u4 a:24; u4 b:8; };
extern "C" void b1(s8 p) { if ((*(u4*)(p + 220) >> 24) > 0u) return; g(p); }
extern "C" void b2(s8 p) { if ((*(u4*)(p + 220) >> 24) <= 0u) g(p); }
extern "C" void b3(s8 p) { if ((s4)(*(u4*)(p + 220) >> 24) <= 0) g(p); }
extern "C" void b4(s8 p) { if ((u8)(*(u4*)(p + 220) >> 24) == 0) g(p); }
extern "C" void b5(s8 p) { switch (*(u4*)(p + 220) >> 24) { case 0: g(p); } }
extern "C" void b6(s8 p) { u4 v = *(u4*)(p + 220) >> 24; v = v ? v : v; if (v == 0) g(p); }
extern "C" void b7(s8 p) { u4 v = (u4)*(u1*)(p + 223); v = v ? v : v; if (v == 0) g(p); }
extern "C" void b8(s8 p) { switch ((u4)*(u1*)(p + 223)) { case 0: g(p); } }
extern "C" void b9(s8 p) { u4 v = (u4)*(u1*)(p + 223); if (v == 0) g(p); else if (v > 300) g(0); }
extern "C" void ba(s8 p) { u4 v = (u4)*(u1*)(p + 223); if (v != 0 && v != 0u) return; g(p); }
extern "C" void bb(s8 p) { u4 v = (u4)*(u1*)(p + 223); bool b = v != 0; if (!b) g(p); }
extern "C" void bc(s8 p) { u4 v = (u4)*(u1*)(p + 223); if (v) { if (v) return; } g(p); }
extern "C" void bd(s8 p) { u4 v = (u4)*(u1*)(p + 223); if (!(v & 255)) g(p); }
extern "C" void be(s8 p) { s4 v = (s4)*(u1*)(p + 223); if (v <= 0) g(p); }
extern "C" void bf(s8 p) { s4 v = (s4)*(u1*)(p + 223); if (v < 1) g(p); }
extern "C" void bg(s8 p) { u4 v = (u4)*(u1*)(p + 223); if (v < 1) g(p); }
extern "C" void bh(s8 p) { u4 v = (u4)*(u1*)(p + 223); if (0 >= v) g(p); }
extern "C" void bi(s8 p) { switch (*(u1*)(p + 223)) { case 0: g(p); break; default: return; } }
