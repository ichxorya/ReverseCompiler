typedef __int64 s8; typedef int s4; typedef unsigned u4;
struct A { s8* data; s4 cap; s4 pad; u4 n; };
extern "C" u4 f1(A* a, s8* x, u4 s) { u4 r = -1; for (u4 i = s; i < a->n && r == -1; ++i) if (a->data[i] == *x) r = i; return r; }
extern "C" u4 f2(A* a, s8* x, u4 s) { u4 r = -1; u4 n = a->n; for (; s < n && r == -1; ++s) if (a->data[s] == *x) r = s; return r; }
extern "C" u4 f3(A* a, s8* x, u4 s) { u4 r = -1; u4 n = a->n; for (u4 i = s; i < n && r == -1; ++i) if (a->data[i] == *x) r = i; return r; }
extern "C" u4 f4(A* a, s8* x, u4 s) { u4 r = -1; for (u4 i = s; i < a->n && r == -1; ++i) { if (a->data[i] == *x) r = i; } return r; }
extern "C" u4 f5(A* a, s8* x, u4 s) { u4 n = a->n; u4 r = -1; for (u4 i = s; i < n; ++i) { if (r != -1) break; if (a->data[i] == *x) r = i; } return r; }
