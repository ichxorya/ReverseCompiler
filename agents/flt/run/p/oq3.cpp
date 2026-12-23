typedef float f4; typedef double f8; typedef int s4; typedef __int64 s8;
struct N { N* n; f4 a, b, c, d; s4 i, j, k; f8 z; };
extern "C" f4 G;
extern "C" f4 q_if(f4 v, f4 w) { if (w - v < 0.0f) v = v - 1.0f; return v; }
extern "C" f4 q_qm(f4 v, f4 w) { v = w - v < 0.0f ? v - 1.0f : v; return v; }
extern "C" f4 q_nv(f4 v, f4 w) { f4 x; if (w - v < 0.0f) x = v - 1.0f; else x = v; return x; }
extern "C" f4 q_qs(f4 v, f4 w) { v -= w - v < 0.0f ? 1.0f : 0.0f; return v; }
extern "C" f4 q_gl(f4 v, f4 w) { if (w - v < 0.0f) v = v - G; return v; }
extern "C" f4 q_mu(f4 v, f4 w) { if (w - v < 0.0f) v = v * 3.0f; return v; }
extern "C" f4 q_dv(f4 v, f4 w) { if (w - v < 0.0f) v = v / 3.0f; return v; }
extern "C" f4 q_rs(f4 v, f4 w) { if (w - v < 0.0f) v = 1.0f - v; return v; }
extern "C" f4 q_ng(f4 v, f4 w) { if (w - v < 0.0f) v = -v; return v; }
extern "C" f8 q_dd(f8 v, f8 w) { if (w - v < 0.0) v = v - 1.0; return v; }
