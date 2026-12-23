typedef __int64 s8; typedef int s4;
extern "C" s8 f(s8); extern "C" void g(int*, int); extern "C" void h(int*);
struct A { s8 data; s4 n; s4 m; };
// pcopy: old value kept, parameter updated  /  new variable updated
extern "C" s8 pc_old(s8* p, s8 a) { s8 o = a; do { a += p[a]; } while (a < p[1]); return a - o; }
extern "C" s8 pc_new(s8* p, s8 a) { s8 v = a; do { v += p[v]; } while (v < p[1]); return v - a; }
extern "C" s8 pc_only(s8* p, s8 a) { do { a += p[a]; } while (a < p[1]); return a; }
extern "C" s8 pc_onlynew(s8* p, s8 a) { s8 v = a; do { v += p[v]; } while (v < p[1]); return v; }
// stay / reread: address made before or behind the update of the count
extern "C" s8 st_before(A* a) { s8 r = a->n * 16i64 + a->data; a->n = a->n + 1; return r; }
extern "C" s8 st_var(A* a) { s8 n = a->n; s8 r = n * 16 + a->data; a->n = (s4)n + 1; return r; }
extern "C" s8 st_behind(A* a) { s8 n = a->n; a->n = (s4)n + 1; return n * 16 + a->data; }
extern "C" s8 st_post(A* a) { return a->n++ * 16i64 + a->data; }
// field: a counter in memory over a loop
extern "C" void fi_mem(A* a, s8* p) { do { a->m = (a->m - 1) & a->n; } while (p[a->m]); }
extern "C" void fi_var(A* a, s8* p) { s4 v = a->m; do { v = (v - 1) & a->n; a->m = v; } while (p[v]); }
// hcopy: address of the parameter taken, value used behind a call
extern "C" void ho_par(int a) { int r; f(1); g(&r, a); h(&a); h(&r); }
extern "C" void ho_var(int a) { int r; int k = a; f(1); g(&r, k); h(&a); h(&r); }
extern "C" void ho_near(int a) { int r; g(&r, a); h(&a); }
extern "C" void ho_nearv(int a) { int r; int k = a; g(&r, k); h(&a); }
