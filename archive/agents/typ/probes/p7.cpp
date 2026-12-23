typedef long long s8; typedef unsigned long long u8; typedef int s4; typedef unsigned u4; typedef short s2; typedef unsigned short u2; typedef signed char s1; typedef unsigned char u1;
extern "C" void g(s8);
struct B { u4 a:24; u4 b:8; };
struct B2 { u4 a:16; u4 b:8; u4 c:8; };
struct B3 { u4 a:8; u4 b:8; u4 c:16; };
extern "C" void a1(s8 p) { if ((*(u4*)(p + 220) >> 24) == 0) g(p); }
extern "C" void a2(s8 p) { if (((B*)(p + 220))->b == 0) g(p); }
extern "C" void a3(s8 p) { if (((*(u4*)(p + 220) >> 16) & 255) == 0) g(p); }
extern "C" void a4(s8 p) { if (((B2*)(p + 220))->b == 0) g(p); }
extern "C" void a5(s8 p) { if (((B2*)(p + 220))->b == 7) g(p); }
extern "C" void a6(s8 p) { if (((B3*)(p + 220))->c == 7) g(p); }
extern "C" void a7(s8 p) { if ((*(u4*)(p + 220) >> 24) == 7) g(p); }
extern "C" void a8(s8 p) { if ((*(u4*)(p + 220) >> 16) == 7) g(p); }
extern "C" void a9(s8 p) { if ((u4)*(volatile u1*)(p + 223) == 0) g(p); }
extern "C" void aa(s8 p) { if (((u1)(*(u4*)(p + 220) >> 24)) == 0) g(p); }
extern "C" u4 ab(s8 p) { return *(u4*)(p + 220) >> 24; }
extern "C" u4 ac(s8 p) { return (*(u4*)(p + 220) >> 8) & 255; }
extern "C" u4 ad(s8 p) { return *(u4*)(p + 220) >> 16; }
extern "C" s4 ae(s8 p) { return *(s4*)(p + 220) >> 24; }
extern "C" s4 af(s8 p) { return *(s4*)(p + 220) >> 16; }
extern "C" u8 ag(s8 p) { return *(u8*)(p + 216) >> 56; }
extern "C" u8 ah(s8 p) { return *(u8*)(p + 216) >> 32; }
