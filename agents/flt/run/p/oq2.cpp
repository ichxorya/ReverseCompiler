typedef float f4; typedef int s4; typedef __int64 s8;
struct N { N* n; f4 a, b, c, d; s4 i, j, k; };
extern "C" f4 f_two(N* a) { f4 s = 0.0f; for (; a; a = a->n) { s += a->a; s += a->b; } return s; }
extern "C" f4 f_one(N* a) { f4 s = 0.0f; for (; a; a = a->n) { s = s + a->a + a->b; } return s; }
extern "C" f4 f_par(N* a) { f4 s = 0.0f; for (; a; a = a->n) { s += a->a + a->b; } return s; }
extern "C" f4 f_mix(N* a) { f4 s = 0.0f; for (; a; a = a->n) { s = a->a * a->c + s + a->b * a->d; } return s; }
extern "C" f4 f_sub(N* a) { f4 s = 0.0f; for (; a; a = a->n) { s = s - a->a - a->b; } return s; }
extern "C" f4 f_ssub(N* a) { f4 s = 0.0f; for (; a; a = a->n) { s -= a->a; s -= a->b; } return s; }
extern "C" f4 f_mul(N* a) { f4 s = 1.0f; for (; a; a = a->n) { s = s * a->a * a->b; } return s; }
extern "C" f4 f_smul(N* a) { f4 s = 1.0f; for (; a; a = a->n) { s *= a->a; s *= a->b; } return s; }
extern "C" f4 f_rsub(N* a) { f4 s = 1.0f; for (; a; a = a->n) { s = a->a - s; } return s; }
extern "C" f4 f_aps(N* a) { f4 s = 1.0f; for (; a; a = a->n) { s = a->a + s; } return s; }
extern "C" s4 i_two(N* a) { s4 s = 0; for (; a; a = a->n) { s += a->i; s += a->j; } return s; }
extern "C" s4 i_one(N* a) { s4 s = 0; for (; a; a = a->n) { s = s + a->i + a->j; } return s; }
extern "C" s4 i_sub(N* a) { s4 s = 0; for (; a; a = a->n) { s = s - a->i - a->j; } return s; }
extern "C" f4 g_sub(N* a, f4 k) { f4 s = 0.0f; for (; a; a = a->n) { s = s - k; a->a = s; } return s; }
extern "C" f4 g_lit(N* a) { f4 s = 0.0f; for (; a; a = a->n) { s = s - 3.0f; a->a = s; } return s; }
extern "C" f4 g_lmu(N* a) { f4 s = 0.0f; for (; a; a = a->n) { s = s * 5.0f - 3.0f; a->a = s; } return s; }
