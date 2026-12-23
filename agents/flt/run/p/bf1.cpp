typedef unsigned char u1; typedef unsigned short u2; typedef int s4; typedef float f4;
struct A { u2 a; u1 b; u1 c; s4 d; };
struct B { u2 a; u1 b; u1 f0:1; u1 f1:1; u1 f2:6; s4 d; };
struct C { u2 a; u1 b; union { u1 c; struct { u1 f0:1; u1 f1:1; u1 f2:6; }; }; s4 d; };
extern "C" int use(void*, int);
extern "C" int t1(int x) { A s; s.a = 0; s.b = 1; s.c = 0; s.d = x; s.c &= 0xfd; return use(&s, x) + 1; }
extern "C" int t2(int x) { B s; s.a = 0; s.b = 1; s.f0 = 0; s.f1 = 0; s.f2 = 0; s.d = x; return use(&s, x) + 1; }
extern "C" int t3(int x) { C s; s.a = 0; s.b = 1; s.c = 0; s.d = x; s.f1 = 0; return use(&s, x) + 1; }
extern "C" int t4(int x) { C s; s.a = 0; s.b = 1; s.c = 0; s.f1 = false; s.d = x; return use(&s, x) + 1; }
extern "C" int t5(int x) { A s; s.a = 0; s.b = 1; s.c = 0; u1* p = &s.c; s.d = x; *p &= 0xfd; return use(&s, x) + 1; }
extern "C" int t6(int x) { A s; s.a = 0; s.b = 1; s.c = 0; s.d = x; s.c = s.c & ~2; return use(&s, x) + 1; }
