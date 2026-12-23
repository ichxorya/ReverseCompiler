#include <math.h>
#include <xmmintrin.h>
typedef float f4; typedef double f8; typedef unsigned int u4;
extern "C" f4 g(f4);
extern "C" f4 a1(f4 x) { return (f4)fabs((f8)g(x)); }
extern "C" f4 a2(f4 x) { return fabsf(g(x)); }
extern "C" f4 a3(f4 x) { return fabs(g(x)); }
extern "C" f4 a4(f4 x) { return abs(g(x)); }
extern "C" f4 a5(f4 x) { f4 y = g(x); u4 z = *(u4*)&y & 0x7fffffff; return *(f4*)&z; }
extern "C" f4 a6(f4 x) { f4 y = g(x); return y < 0.0f ? -y : y; }
extern "C" f8 a7(f8 x) { return fabs(x); }
extern "C" f4 a8(f4* p) { return fabsf(p[0]) + p[1]; }
extern "C" int a9(f4* p) { return fabsf(p[0]) > p[1]; }
extern "C" f4 b1(f4* p) { return -fabsf(p[0]); }
extern "C" f4 b2(f4* p) { return sqrtf(p[0]); }
extern "C" f4 b3(f4* p) { return (f4)sqrt((f8)p[0]); }
extern "C" f4 b4(f4* p) { return -p[0]; }
extern "C" f4 b5(f4* p) { return sqrt(p[0]); }
