typedef float f4; typedef int s4; typedef __int64 s8;
extern "C" f4 f_two(f4* a, s4 n) { f4 s = 0.0f; for (s4 i = 0; i < n; i++, a += 4) { s += a[0]; s += a[1]; } return s; }
extern "C" f4 f_one(f4* a, s4 n) { f4 s = 0.0f; for (s4 i = 0; i < n; i++, a += 4) { s = s + a[0] + a[1]; } return s; }
extern "C" f4 f_par(f4* a, s4 n) { f4 s = 0.0f; for (s4 i = 0; i < n; i++, a += 4) { s += a[0] + a[1]; } return s; }
extern "C" f4 f_mix(f4* a, s4 n) { f4 s = 0.0f; for (s4 i = 0; i < n; i++, a += 4) { s = a[0] * a[2] + s + a[1] * a[3]; } return s; }
extern "C" f4 f_sub(f4* a, s4 n) { f4 s = 0.0f; for (s4 i = 0; i < n; i++, a += 4) { s = s - a[0] - a[1]; } return s; }
extern "C" f4 f_ssub(f4* a, s4 n) { f4 s = 0.0f; for (s4 i = 0; i < n; i++, a += 4) { s -= a[0]; s -= a[1]; } return s; }
extern "C" f4 f_mul(f4* a, s4 n) { f4 s = 1.0f; for (s4 i = 0; i < n; i++, a += 4) { s = s * a[0] * a[1]; } return s; }
extern "C" f4 f_rsub(f4* a, s4 n) { f4 s = 1.0f; for (s4 i = 0; i < n; i++, a += 4) { s = a[0] - s; } return s; }
extern "C" s4 i_two(s4* a, s4 n) { s4 s = 0; for (s4 i = 0; i < n; i++, a += 4) { s += a[0]; s += a[1]; } return s; }
extern "C" s4 i_one(s4* a, s4 n) { s4 s = 0; for (s4 i = 0; i < n; i++, a += 4) { s = s + a[0] + a[1]; } return s; }
extern "C" f4 g_sub(f4* a, s4 n, f4 k) { f4 s = 0.0f; for (s4 i = 0; i < n; i++, a += 4) { s = s - k; a[0] = s; } return s; }
extern "C" f4 g_lit(f4* a, s4 n, f4 k) { f4 s = 0.0f; for (s4 i = 0; i < n; i++, a += 4) { s = s - 3.0f; a[0] = s; } return s; }
extern "C" f4 g_lmu(f4* a, s4 n, f4 k) { f4 s = 0.0f; for (s4 i = 0; i < n; i++, a += 4) { s = s * 3.0f - 3.0f; a[0] = s; } return s; }
