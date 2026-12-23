typedef long long s8; typedef unsigned long long u8; typedef int s4; typedef unsigned u4; typedef short s2; typedef unsigned short u2; typedef signed char s1; typedef unsigned char u1;
extern "C" void g(s8);
struct B { u4 a:2; u4 b:30; };
extern "C" void c1(s8 p) { switch (*(u4*)(p + 12) & 3) { case 0: case 1: g(p); } }
extern "C" void c2(s8 p) { u4 v = *(u4*)(p + 12) & 3; v = v ? v : v; if (v <= 1) g(p); }
extern "C" void c3(s8 p) { u4 v = *(u4*)(p + 12) & 3; if (v == 0 || v == 1) g(p); }
extern "C" void c4(s8 p) { if ((*(u4*)(p + 12) & 3) <= 1) g(p); }
extern "C" void c5(s8 p) { if (((B*)(p + 12))->a <= 1) g(p); }
extern "C" void c6(s8 p) { if ((*(s4*)(p + 12) & 3) == 0 || (*(s4*)(p + 12) & 3) == 1) g(p); }
extern "C" void c7(s8 p) { s4 v = *(s4*)(p + 12) & 3; if (v == 0 || v == 1) g(p); }
extern "C" void c8(s8 p) { s4 v = *(s4*)(p + 12) & 3; if (v == 0) g(p); else if (v == 1) g(p); }
extern "C" void c9(s8 p) { s4 v = *(s4*)(p + 12) & 3; if (v >= 0 && v <= 1) g(p); }
extern "C" void ca(s8 p) { s4 v = *(s4*)(p + 12); if ((v & 3) == 0 || (v & 3) == 1) g(p); }
extern "C" void cb(s8 p) { s4 v = *(u1*)(p + 12); if (v == 0 || v == 1) g(p); }
extern "C" void cc(s8 p) { s4 v = *(u1*)(p + 12); if (v == 5 || v == 6) g(p); }
