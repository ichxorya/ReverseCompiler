typedef float f4; typedef double f8; typedef int s4; typedef __int64 s8;
struct N { f4 a, b, c, d; s4 i, j, k, l; f8 z; };
extern "C" void ext(f4*); extern "C" void exi(s4*); extern "C" void ex2(f4*, f4*);
extern "C" f4 a_f0() { f4 x = 0.0f; ext(&x); return x; }
extern "C" f4 a_f1() { f4 x = 1.0f; ext(&x); return x; }
extern "C" f4 a_i0() { s4 x = 0; ext((f4*)&x); return *(f4*)&x; }
extern "C" f4 a_i1() { s4 x = 0x3f800000; ext((f4*)&x); return *(f4*)&x; }
extern "C" f4 a_if() { s4 x; *(f4*)&x = 1.0f; ext((f4*)&x); return *(f4*)&x; }
extern "C" f4 b_ff(N* p) { f4 x, y; ex2(&x, &y); f4 u = x, v = y; if (u < p->a && v < p->b && u + v < p->c) return u * v; return u; }
extern "C" f4 b_ii(N* p) { s4 x, y; ex2((f4*)&x, (f4*)&y); f4 u = *(f4*)&x, v = *(f4*)&y; if (u < p->a && v < p->b && u + v < p->c) return u * v; return u; }
extern "C" f4 c_ff(N* p, f4 w) { f4 x = w, y = p->a; ex2(&x, &y); return x * y; }
extern "C" f4 c_ii(N* p, f4 w) { s4 x, y; *(f4*)&x = w; *(f4*)&y = p->a; ex2((f4*)&x, (f4*)&y); return *(f4*)&x * *(f4*)&y; }
extern "C" f4 d_ff(N* p) { f4 x; ext(&x); p->a = x; ext(&p->b); return x; }
extern "C" f4 d_ii(N* p) { s4 x; ext((f4*)&x); p->a = *(f4*)&x; ext(&p->b); return *(f4*)&x; }
extern "C" f4 e_ff(N* p, f4 w) { f4 x; ext(&x); x = x + w; ext(&x); return x; }
extern "C" f4 e_ii(N* p, f4 w) { s4 x; ext((f4*)&x); *(f4*)&x = *(f4*)&x + w; ext((f4*)&x); return *(f4*)&x; }
extern "C" f4 g_ff(N* p, f4 w) { f4 x; ext(&x); if (x < 0.0f) x = 0.0f; p->a = x; return x; }
extern "C" f4 g_ii(N* p, f4 w) { s4 x; ext((f4*)&x); if (*(f4*)&x < 0.0f) *(f4*)&x = 0.0f; p->a = *(f4*)&x; return *(f4*)&x; }
