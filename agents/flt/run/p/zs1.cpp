typedef float f4; typedef double f8; typedef int s4; typedef __int64 s8;
struct N { f4 a, b, c, d; s4 i, j, k, l; f8 z; };
extern "C" void ext(f4*);
extern "C" void z_f1(N* p) { p->a = 0.0f; }
extern "C" void z_f2(N* p) { p->a = 0.0f; p->b = 0.0f; }
extern "C" void z_f3(N* p) { p->a = 0.0f; p->b = 0.0f; p->c = 0.0f; }
extern "C" void z_i1(N* p) { p->i = 0; }
extern "C" void z_i2(N* p) { p->i = 0; p->j = 0; }
extern "C" void z_i3(N* p) { p->i = 0; p->j = 0; p->k = 0; }
extern "C" void o_f1(N* p) { p->a = 1.0f; }
extern "C" void o_f3(N* p) { p->a = 1.0f; p->b = 1.0f; p->c = 1.0f; }
extern "C" void o_i3(N* p) { p->i = 0x3f800000; p->j = 0x3f800000; p->k = 0x3f800000; }
extern "C" void z_mix(N* p) { p->a = 0.0f; p->i = 0; p->b = 1.0f; p->j = 1; }
extern "C" void z_d(N* p) { p->z = 0.0; }
extern "C" void z_d1(N* p) { p->z = 1.0; }
extern "C" void z_v(N* p) { f4 t[3]; t[0] = 0.0f; t[1] = 0.0f; t[2] = 1.0f; ext(t); }
extern "C" f4 z_u(N* p) { p->a = 0.0f; return 0.0f; }
extern "C" f4 o_u(N* p) { p->a = 1.0f; return 1.0f; }
