typedef float f4;
extern "C" void g();
extern "C" void mm_lt(f4* a, f4* b) { if (*a < *b) g(); }
extern "C" void mm_gt(f4* a, f4* b) { if (*a > *b) g(); }
extern "C" void rr_lt(f4 a, f4 b) { if (a < b) g(); }
extern "C" void mr_lt(f4* a, f4 b) { if (*a < b) g(); }
extern "C" void rm_lt(f4 a, f4* b) { if (a < *b) g(); }
extern "C" void mc_lt(f4* a) { if (*a < 2.0f) g(); }
extern "C" void cm_lt(f4* a) { if (2.0f < *a) g(); }
extern "C" void mm_eq(f4* a, f4* b) { if (*a == *b) g(); }
extern "C" void xm_lt(f4* a, f4* b) { if (*a * a[1] < *b) g(); }
extern "C" void mx_lt(f4* a, f4* b) { if (*b < *a * a[1]) g(); }
extern "C" void xx_lt(f4* a, f4* b) { if (*b * b[1] < *a * a[1]) g(); }
extern "C" void xx_gt(f4* a, f4* b) { if (*b * b[1] > *a * a[1]) g(); }
