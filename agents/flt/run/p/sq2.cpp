#include <xmmintrin.h>
#include <math.h>
typedef float f4; typedef double f8;
extern "C" int use(f4*);
extern "C" f4 a1(f4* p) { return sqrtf(p[0]*p[0] + p[1]) + p[2]; }
extern "C" f4 a2(f4* p) { return (f4)sqrt((f8)(p[0]*p[0] + p[1])) + p[2]; }
extern "C" f4 a3(f4* p) { return sqrt(p[0]*p[0] + p[1]) + p[2]; }
extern "C" f4 a4(f4* p) { f4 x = (f4)sqrt((f8)(p[0]*p[0] + p[1])); use(p); return x; }
extern "C" f4 a5(f4* p) { f4 x = sqrtf(p[0]*p[0] + p[1]); use(p); return x; }
extern "C" f4 a6(f4* p) { f4 x = sqrtf(p[0]*p[0] + p[1]*p[1] + p[2]*p[2]); use(p); return x; }
extern "C" f4 a7(f4* p) { f4 x = sqrtf(p[0]*p[0] + p[1]*p[1] + p[2]*p[2]); if (x > 1.0f) use(p); return x / p[3]; }
extern "C" f4 a8(f4* p) { f4 x; if (p[3] > 0.0f) x = sqrtf(p[0]*p[0] + p[1]*p[1]); else x = 0.0f; return x; }
extern "C" f4 a9(f4* p) { f4 x = 0.0f; for (int i = 0; i < 9; i++) { x += sqrtf(p[i]*p[i] + p[i+1]*p[i+1]); use(p); } return x; }
extern "C" f4 b1(f4* p, f4 y) { return sqrtf(y) + p[0]; }
extern "C" f4 b2(f4* p, f4 y) { return sqrtf(y * y + 1.0f) + p[0]; }
extern "C" f4 b3(f4 x, f4 y) { return sqrtf(y * x + y); }
extern "C" f4 b4(f4 x, f4 y) { f4 t = y * x + y; return sqrtf(t) + t; }
extern "C" f4 b5(int n) { return sqrtf((f4)n); }
extern "C" f4 b6(int n) { return sqrtf((f4)n * 2.0f + 1.0f); }
extern "C" f8 b7(f8* p) { return sqrt(p[0]*p[0] + p[1]); }
extern "C" f4 b8(f4* p) { f4 x = p[0]; if (x < p[1]) x = p[1]; return sqrtf(x); }
extern "C" f4 b9(f4* p) { return sqrtf((f4)use(p)); }
