typedef float f4; typedef double f8; typedef unsigned int u4;
extern "C" f4 g(f4);
extern "C" f4 a1(f4 x) { f4 y = g(x); return y < 0.0f ? -y : y; }
extern "C" f4 a2(f4 x) { f4 y = g(x); return y <= 0.0f ? -y : y; }
extern "C" f4 a3(f4 x) { f4 y = g(x); return y > 0.0f ? y : -y; }
extern "C" f4 a4(f4 x) { f4 y = g(x); return y >= 0.0f ? y : -y; }
extern "C" f4 a5(f4 x) { f4 y = g(x); if (y < 0.0f) y = -y; return y; }
extern "C" f4 a6(f4 x) { f4 y = g(x); if (y < 0.0f) return -y; return y; }
extern "C" f4 a7(f4* p) { return p[1] < 0.0f ? -p[1] : p[1]; }
extern "C" f4 a8(f4* p) { f4 y = p[1] - p[2]; return (y < 0.0f ? -y : y) + p[3]; }
extern "C" f4 a9(f4* p) { f4 y = p[1] - p[2]; f4 z = y < 0.0f ? -y : y; g(z); return y; }
extern "C" f8 b1(f8* p) { f8 y = p[1] - p[2]; return y < 0.0 ? -y : y; }
extern "C" f8 b2(f8* p) { f8 y = p[1] - p[2]; return y >= 0.0 ? y : -y; }
extern "C" f4 b3(f4 x) { f4 y = g(x); return 0.0f > y ? -y : y; }
extern "C" f4 b4(f4 x) { f4 y = g(x); return !(y >= 0.0f) ? -y : y; }
extern "C" f4 b5(f4 x) { f4 y = g(x); return y < 0 ? y * -1.0f : y; }
