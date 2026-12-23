#include <xmmintrin.h>
#include <math.h>
typedef float f4;
extern const __m128 g_one; extern const float g_onef;
extern "C" int use(f4*);
extern "C" f4 a1(f4* p) { return sqrtf(p[0]*p[0] + p[1]) + p[2]; }
extern "C" f4 a2(f4* p) { f4 x = p[0]*p[0] + p[1]; return _mm_cvtss_f32(_mm_sqrt_ss(_mm_set_ss(x))) + p[2]; }
extern "C" f4 a3(f4* p) { f4 x = p[0]*p[0] + p[1]; return _mm_cvtss_f32(_mm_sqrt_ss(_mm_load_ss(&x))) + p[2]; }
extern "C" f4 a4(f4* p) { f4 x = p[0]*p[0] + p[1]; f4 r; _mm_store_ss(&r, _mm_sqrt_ss(_mm_load_ss(&x))); return r + p[2]; }
extern "C" void b1(f4* p) { f4 x = p[0]*p[0] + p[1]; f4 r = sqrtf(x); p[1] = r * p[3]; p[2] = r + x; }
extern "C" void b2(f4* p) { f4 x = p[0]*p[0] + p[1]; f4 r = _mm_cvtss_f32(_mm_sqrt_ss(_mm_set_ss(x))); p[1] = r * p[3]; p[2] = r + x; }
extern "C" void b3(f4* p) { f4 x = p[0]*p[0] + p[1]; f4 r = _mm_cvtss_f32(_mm_sqrt_ss(_mm_load_ss(&x))); p[1] = r * p[3]; p[2] = r + x; }
extern "C" void b4(f4* p) { f4 x = p[0]*p[0] + p[1]; f4 r; _mm_store_ss(&r, _mm_sqrt_ss(_mm_load_ss(&x))); p[1] = r * p[3]; p[2] = r + x; }
extern "C" f4 c1(f4* p) { return sqrtf(p[1]) * p[0]; }
extern "C" f4 c2(f4* p) { return _mm_cvtss_f32(_mm_sqrt_ss(_mm_set_ss(p[1]))) * p[0]; }
extern "C" f4 c3(f4* p) { return _mm_cvtss_f32(_mm_sqrt_ss(_mm_load_ss(&p[1]))) * p[0]; }
extern "C" f4 d1(f4* p) { return 1.0f / sqrtf(p[0]*p[0] + p[1]); }
extern "C" f4 d2(f4* p) { f4 x = p[0]*p[0] + p[1]; return _mm_cvtss_f32(_mm_div_ss(g_one, _mm_sqrt_ss(_mm_load_ss(&x)))); }
extern "C" f4 d3(f4* p) { f4 x = p[0]*p[0] + p[1]; return _mm_cvtss_f32(_mm_div_ss(_mm_set_ss(1.0f), _mm_sqrt_ss(_mm_load_ss(&x)))); }
extern "C" f4 d4(f4* p) { f4 x = p[0]*p[0] + p[1]; return _mm_cvtss_f32(_mm_rsqrt_ss(_mm_load_ss(&x))); }
extern "C" f4 e1(f4 x) { return sqrtf(x); }
extern "C" f4 e2(f4 x) { return _mm_cvtss_f32(_mm_sqrt_ss(_mm_set_ss(x))); }
extern "C" f4 e3(f4 x) { return _mm_cvtss_f32(_mm_sqrt_ss(_mm_load_ss(&x))); }
extern "C" f4 e4(f4* p) { f4 x = p[0] * 2.5f; if (x > p[1]) x = p[1]; f4 r = sqrtf(x); use(p); return r; }
