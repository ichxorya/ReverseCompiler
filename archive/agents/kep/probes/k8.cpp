struct S { __int64* t; int n; }; extern int g(__int64); extern void h(void*);
int  j3(S* s, unsigned n, int v){ for (unsigned i = 0; i < n; i++) if (g(s->t[i]) == v) return i; return -1; }
int  j4(S* s, unsigned n, int v){ __int64 o = 0; for (unsigned i = 0; i < n; i++, o += 8) if (g(*(__int64*)(o + (__int64)s->t)) == v) return i; return -1; }
void j5(S* s, unsigned i, unsigned n){ do { h(&s->t[i]); i++; } while (i < n); }
void j6(S* s, unsigned i, unsigned n){ __int64 o = (__int64)((unsigned __int64)i * 8); do { h((char*)s->t + o); i++; o += 8; } while (i < n); }
/* dead store in front of a late copy */
struct B { void* v; }; extern void* vt1[]; extern void* vt2[];
B* t5(B* p, B* q){ if (q) { h(q); p->v = vt1; } else { h(p); h(p); } p->v = q; return p; }
B* t6(B* p, B* q, int k){ switch (k) { case 0: h(p); p->v = vt1; break; case 1: h(q); break; case 2: h(0); h(p); break; } p->v = q; return p; }
