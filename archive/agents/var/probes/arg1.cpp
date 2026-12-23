struct V { virtual int v(void*, void*); virtual int w(void*, void*, void*); virtual int u(void*); };
struct F { void* a; void* b; int n; };
extern "C" int g2(void*, void*); extern "C" int g3(void*, void*, void*); extern "C" int g3i(int, int, int);
int swap2(void* a, void* b) { return g2(b, a); }
int swap3(void* a, void* b) { return g3(b, a, b); }
int swap3x(void* a, void* b) { return g3(b, a, a); }
int vsw(void* a, V* b) { return b->u(a); }
int vsw3(void* a, V* b) { return b->v(a, b); }
int same2(F* f) { return g2(f->a, f->a); }
int same3(F* f) { return g3(f->a, f->b, f->a); }
int cst(F* f) { return g3i(f->n, 1, 1); }
int cst2(F* f) { return g3i(1, f->n, 1); }
int rs(int* p) { int x = p[0]; return g3i(x, x, p[1]); }
int rt(int* p) { int x = p[0] * p[1]; return g3i(x, 5, x); }
int ru(int* p) { int x = p[0] * p[1]; return g3i(x + 1, 5, x); }
int keep(void* a, void* b, void* c) { g3(c, a, b); return g2(c, a); }
int callr(void* a) { int x = g2(a, a); return g3i(x, 0, x); }
