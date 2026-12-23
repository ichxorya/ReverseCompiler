typedef float f4; typedef unsigned char u1; typedef int s4; typedef unsigned u4; typedef long long s8; typedef double f8;
static const f4 K1 = 1.0f;
inline const f4& mn(const f4& a, const f4& b) { return (b < a) ? b : a; }
inline const f4& mx(const f4& a, const f4& b) { return (a < b) ? b : a; }
inline f4 mnv(f4 a, f4 b) { return (b < a) ? b : a; }
inline f4 mnw(f4 a, f4 b) { return (a < b) ? a : b; }
extern "C" f4 a_if(u1* p) { f4 v = (f4)p[40] * 0.01f; if (v > 1.0f) v = 1.0f; return v; }
extern "C" f4 a_ifret(u1* p) { f4 v = (f4)p[40] * 0.01f; if (v > 1.0f) return 1.0f; return v; }
extern "C" f4 a_sel(u1* p) { f4 v = (f4)p[40] * 0.01f; return v > 1.0f ? 1.0f : v; }
extern "C" f4 a_ref(u1* p) { f4 v = (f4)p[40] * 0.01f; return mn(v, 1.0f); }
extern "C" f4 a_ref2(u1* p) { return mn((f4)p[40] * 0.01f, 1.0f); }
extern "C" f4 a_ref3(u1* p) { return mn(1.0f, (f4)p[40] * 0.01f); }
extern "C" f4 a_val(u1* p) { return mnv((f4)p[40] * 0.01f, 1.0f); }
extern "C" f4 a_val2(u1* p) { return mnw((f4)p[40] * 0.01f, 1.0f); }
extern "C" f4 a_loc(u1* p) { f4 one = 1.0f; f4 v = (f4)p[40] * 0.01f; if (v > one) v = one; return v; }
extern "C" f4 a_cst(u1* p) { f4 v = (f4)p[40] * 0.01f; if (v > K1) v = K1; return v; }
extern "C" f4 a_cstr(u1* p) { f4 v = (f4)p[40] * 0.01f; return mn(v, K1); }
extern "C" f4 a_rev(u1* p) { f4 v = 1.0f; f4 w = (f4)p[40] * 0.01f; if (w <= v) v = w; return v; }
extern "C" f4 a_ifd(u1* p) { f4 v = (f4)p[40] * 0.01f; if (v > 1.0) v = 1.0; return v; }
