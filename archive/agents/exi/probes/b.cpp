typedef long long s8; extern "C" int g(int); extern "C" void v(int); extern "C" float ff(s8); extern "C" void h(s8, s8, float, int); extern "C" s8 al(int); extern "C" void ct(s8);
__declspec(noinline) int c1(s8 a, s8 b) { s8 q; if (b) { q = *(s8*)(b+16); if (*(int*)(q+208) == 45) { s8 w = *(s8*)(q+120); h(*(s8*)(a+16), w, ff(b), 0); } return 1; } return 1; }
__declspec(noinline) int c2(s8 a, s8 b) { s8 q; if (b) { q = *(s8*)(b+16); if (*(int*)(q+208) == 45) { s8 w = *(s8*)(q+120); h(*(s8*)(a+16), w, ff(b), 0); return 1; } return 1; } return 1; }
__declspec(noinline) int c3(s8 a, s8 b) { s8 q; if (b) { q = *(s8*)(b+16); if (*(int*)(q+208) == 45) { s8 w = *(s8*)(q+120); h(*(s8*)(a+16), w, ff(b), 0); } } return 1; }
__declspec(noinline) int c4(s8 a, s8 b) { s8 q; if (!b) return 1; q = *(s8*)(b+16); if (*(int*)(q+208) == 45) { s8 w = *(s8*)(q+120); h(*(s8*)(a+16), w, ff(b), 0); } return 1; }
__declspec(noinline) s8 d1(int x) { s8 q = al(x); if (q) { ct(q); *(int*)q = 5; return q; } return q; }
__declspec(noinline) s8 d2(int x) { s8 q = al(x); if (q) { ct(q); *(int*)q = 5; return q; } return 0; }
__declspec(noinline) s8 d3(int x) { s8 q = al(x); if (q) { ct(q); *(int*)q = 5; } else q = 0; return q; }
__declspec(noinline) s8 d4(int x) { s8 q = al(x), r; if (q) { ct(q); *(int*)q = 5; r = q; } else r = 0; return r; }
__declspec(noinline) s8 e1(int x, int y) { s8 q = al(x); if (y) { ct(q); *(int*)q = 5; return q; } return q; }
__declspec(noinline) s8 e2(int x, int y) { s8 q = al(x); if (y) { ct(q); *(int*)q = 5; } return q; }
__declspec(noinline) int e3(int x) { int q = g(x); if (q) { v(q); return q; } return q; }
__declspec(noinline) int e4(int x) { int q = g(x); if (q != 7) { v(q); return q; } return q; }
__declspec(noinline) int e5(int x) { int q = g(x); if (q != 7) { v(q); } return q; }
__declspec(noinline) s8 e6(int x) { s8 q = al(x); if (!q) return q; ct(q); return q; }
__declspec(noinline) s8 e7(int x) { s8 q = al(x); if (q) { ct(q); } return q; }
__declspec(noinline) unsigned char e8(int x) { unsigned char q = (unsigned char)g(x); if (q) { v(q); return q; } return q; }
