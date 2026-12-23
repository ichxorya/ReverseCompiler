struct N { N *n; int k; };
extern "C" int g(int); extern "C" void h();
// t1: the search result is tested behind a loop: the way with p == 0 is settled
extern "C" int t1(N *p, int k) { while (p) { if (p->k == k) break; p = p->n; } if (p == 0) return g(k); h(); return p->k; }
// t2: the known way returns itself
extern "C" int t2(N *p, int k) { while (p) { if (p->k == k) { h(); return p->k; } p = p->n; } return g(k); }
// t3: joins of an if / else in front of the test
extern "C" int t3(N *p, int k) { if (p != 0) { if (k > 3) h(); else g(1); } if (p == 0) return g(k); h(); return p->k; }
// t4: the same with the test nested
extern "C" int t4(N *p, int k) { if (p != 0) { if (k > 3) h(); else g(1); h(); return p->k; } return g(k); }
// t5: a || condition, no join
extern "C" int t5(N *p, int k) { if (p == 0 || (h(), p->k == k)) return g(k); h(); return p->k; }
// t6: join of three with a value the ways do not settle (volatile-free variable set by a call)
extern "C" int t6(int v, int k) { if (v != 7) { if (k > 3) v = g(1); else v = g(2); } if (v == 7) return g(k); h(); return v; }
// t7: the same with a goto on the known way
extern "C" int t7(int v, int k) { if (v == 7) goto z; if (k > 3) v = g(1); else v = g(2); if (v == 7) { z: return g(k); } h(); return v; }
struct M { int n; N **b; };
// t8: two statements test the same pointer, a loop between; t9: the second nested in the first
extern "C" int t8(M *m) { N **b = 0, **e = 0, **f = 0; if (m->b) { b = m->b; e = b + m->n; while (b < e && !*b) b++; } if (m->b) f = m->b + m->n; while (b != f) { g(1); b++; } return 0; }
extern "C" int t9(M *m) { N **b = 0, **e = 0, **f = 0; if (m->b) { b = m->b; e = b + m->n; while (b < e && !*b) b++; if (m->b) f = m->b + m->n; } while (b != f) { g(1); b++; } return 0; }
