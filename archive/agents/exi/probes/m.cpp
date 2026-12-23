struct N { N *n; int k; int d; };
extern "C" int g(int); extern "C" void h();
// m1: one statement, result variable starts at 0, the first way knows it is 0
extern "C" int m1(N *p, int k) { int r = 0; if (p) { r = g(k); if (r != 1) { h(); r = g(p->k); if (r != 1) { h(); r += p->d; } } } return r; }
// m2: the same with `return 0` on the known way
extern "C" int m2(N *p, int k) { int r = 0; if (!p) return 0; r = g(k); if (r != 1) { h(); r = g(p->k); if (r != 1) { h(); r += p->d; } } return r; }
// m3: `return r` written on each way
extern "C" int m3(N *p, int k) { int r = 0; if (!p) return r; r = g(k); if (r == 1) return r; h(); r = g(p->k); if (r == 1) return r; h(); return r + p->d; }
// m4: search loop, result variable and break, one statement
extern "C" N *m4(N *p, int k, N *e) { N *r = 0; if (p) { while (p != e) { if (p->k == k) { r = p; break; } p = p->n; } } return r; }
// m5: the same with returns
extern "C" N *m5(N *p, int k, N *e) { if (p) { while (p != e) { if (p->k == k) return p; p = p->n; } } return 0; }
// m6: loop whose result is also read by the loop's own test, one statement
extern "C" int m6(N *p, int n) { int r = 0; if (p) { for (int i = 0; i < n; i++) { if (r == 1) break; r = m6(p->n + i, n); } } return r; }
// m7: the same with a return on the known way
extern "C" int m7(N *p, int n) { if (!p) return 0; int r = 0; for (int i = 0; i < n; i++) { if (r == 1) break; r = m7(p->n + i, n); } return r; }
