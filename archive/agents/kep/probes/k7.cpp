struct E { __int64 a, b, c; }; struct S { char pad[0x20]; E* p; int n; int* data; };
extern void h(void*); extern void* vt1[]; extern void* vt2[];
E*   i1(S* s){ return s->p++; }
void i2(S* s){ s->p++; }
E*   i3(S* s){ return ++s->p; }
int  j1(__int64* t, unsigned n, __int64 v){ for (unsigned i = 0; i < n; i++) if (t[i] == v) return i; return -1; }
int  j2(__int64* t, unsigned n, __int64 v){ __int64* p = t; for (unsigned i = 0; i < n; i++, p++) if (*p == v) return i; return -1; }
void u1(S* s, int* x){ s->data[s->n] = *x; s->n++; }
void u2(S* s, int* x){ int* p = s->data + s->n; *p = *x; s->n++; }
void u3(S* s, int* x){ int* p = s->data + s->n; if (p) *p = *x; s->n++; }
void u4(S* s, int* x){ int* p = s->data + s->n; p = p ? p : p; *p = *x; s->n++; }
void o1(void** p){ p[0] = vt1; *(int*)(p+1) = 1; p[0] = vt2; }
void o2(void** p){ p[0] = vt1; *(volatile int*)(p+1) = 1; p[0] = vt2; }
void* t1(void** p, void* q, int k){ if (k) { p[0] = vt1; h(p); } p[0] = q; return p; }
void* t2(void** p, void* q, int k){ if (k) { p[0] = vt1; } p[0] = q; return p; }
void* t3(void** p, void* q, int k){ if (k) { h(p); p[0] = vt1; } else h(q); p[0] = q; return p; }
void* t4(void** p, void* q, int k){ if (k) { h(p); p[0] = vt1; p[0] = q; return p; } h(q); p[0] = q; return p; }
