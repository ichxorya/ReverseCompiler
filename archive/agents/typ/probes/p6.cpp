typedef unsigned long long u8; typedef long long s8; typedef unsigned int u4; typedef int s4; typedef unsigned char u1; typedef signed char s1; typedef unsigned short u2; typedef short s2;
struct T { s4 a; u4 b; s8 c; s2 d; u2 e; };
extern "C" { s8 fs(s8, s4); s8 fu(s8, u4); s8 fq(s8, u8); s8 f8(s8, s8); s8 f5(s8, s8, s8, s8, s4); s8 f5u(s8, s8, s8, s8, u4); extern s4 G; }
extern "C" void m1_s(s8 a) { fs(a, -1); }
extern "C" void m1_u(s8 a) { fu(a, 4294967295u); }
extern "C" void m1_uc(s8 a) { fu(a, -1); }
extern "C" void m1_q(s8 a) { fq(a, 4294967295ull); }
extern "C" void m1_8(s8 a) { f8(a, -1); }
extern "C" void m1_5(s8 a) { f5(a, a, a, a, -1); }
extern "C" void m1_5u(s8 a) { f5u(a, a, a, a, 4294967295u); }
extern "C" void st_s(T *p) { p->a = -1; }
extern "C" void st_u(T *p) { p->b = 4294967295u; }
extern "C" s4 rt_s(s4 x) { return x ? fs(1, 2) : -1; }
extern "C" u4 rt_u(s4 x) { return x ? fs(1, 2) : 4294967295u; }
extern "C" s4 cg_s(T *p) { return p->a > 0 ? fs(1, p->a) : 0; }
extern "C" s4 cg_z(T *p) { return 0 < p->a ? fs(1, p->a) : 0; }
extern "C" void lp_s(T *p) { s4 n = p->a; for (s4 i = 0; i < n; i++) fs(1, i); }
extern "C" void lp_g(T *p) { s4 n = p->a; s4 i = 0; if (n > 0) do { fs(1, i); i++; } while (i < n); }
extern "C" void lp_z(T *p) { s4 n = p->a; s4 i = 0; if (0 < n) do { fs(1, i); i++; } while (i < n); }
extern "C" void lu_s(T *p) { u4 n = p->b; for (u4 i = 0; i < n; i++) fu(1, i); }
extern "C" void lu_g(T *p) { u4 n = p->b; u4 i = 0; if (n) do { fu(1, i); i++; } while (i < n); }
extern "C" void lu_z(T *p) { u4 n = p->b; u4 i = 0; if (0u < n) do { fu(1, i); i++; } while (i < n); }
extern "C" void lu_i(T *p) { u4 n = p->b; u4 i = 0; if (i < n) do { fu(1, i); i++; } while (i < n); }
