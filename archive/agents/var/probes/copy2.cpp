typedef __int64 s8; typedef int s4; typedef unsigned __int64 u8;
extern "C" void c(s8*, s8, u8);
struct A { s8 data; s4 n; s4 m; };
extern "C" void pk_old(u8* p, s8 b, u8 a) { u8 o = a; if (o < p[1]) { if (o > p[2]) a = (a >> 2) + o; c((s8*)p, b, a); } p[1] = o; }
extern "C" void pk_new(u8* p, s8 b, u8 a) { u8 v = a; if (a < p[1]) { if (a > p[2]) v = (a >> 2) + a; c((s8*)p, b, v); } p[1] = a; }
struct E { s8 k; s8 v; s8 x; };
extern "C" void fl_mem(A* a, s8 r) { if (a->n) { E* e; do { a->m = (a->m - 1) & a->n; e = (E*)(a->data + a->m * 24i64); if (e->x == 0) { e->x = r; } } while (e->k == 0); a->n = a->n - 1; } }
extern "C" void fl_var(A* a, s8 r) { if (a->n) { s4 v = a->m; E* e; do { v = (v - 1) & a->n; a->m = v; e = (E*)(a->data + v * 24i64); if (e->x == 0) { e->x = r; } } while (e->k == 0); a->n = a->n - 1; } }
