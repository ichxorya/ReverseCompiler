typedef float f4; typedef unsigned char u1;
extern "C" void g(); 
extern "C" bool w_lt(f4* a, f4* b) { return *a < *b; }
extern "C" bool w_gt(f4* a, f4* b) { return *a > *b; }
extern "C" bool w_le(f4* a, f4* b) { return *a <= *b; }
extern "C" bool w_ge(f4* a, f4* b) { return *a >= *b; }
extern "C" bool w_eq(f4* a, f4* b) { return *a == *b; }
extern "C" bool w_ne(f4* a, f4* b) { return *a != *b; }
extern "C" bool w_ltc(f4* a) { return *a < 2.0f; }
extern "C" bool w_gtc(f4* a) { return *a > 2.0f; }
extern "C" bool w_lec(f4* a) { return *a <= 2.0f; }
extern "C" bool w_gec(f4* a) { return *a >= 2.0f; }
extern "C" bool w_eqc(f4* a) { return *a == 2.0f; }
extern "C" bool w_nec(f4* a) { return *a != 2.0f; }
extern "C" int s_lt(f4* a, f4* b) { return *a < *b ? 1 : 3; }
extern "C" int s_gt(f4* a, f4* b) { return *a > *b ? 1 : 3; }
extern "C" bool n_lt(f4* a, f4* b) { return !(*a < *b); }
extern "C" bool n_gt(f4* a, f4* b) { return !(*a > *b); }
extern "C" void t_lt(f4* a, f4* b, u1* c) { *c = *a < *b; g(); }
extern "C" void t_gt(f4* a, f4* b, u1* c) { *c = *a > *b; g(); }
extern "C" bool e_lt(f4* a, f4* b, int c) { return c == 1 && *a < *b; }
extern "C" bool e_gt(f4* a, f4* b, int c) { return c == 1 && *a > *b; }
extern "C" bool i_lt(f4* a, f4* b) { if (*a < *b) return true; return false; }
extern "C" bool i_gt(f4* a, f4* b) { if (*a > *b) return true; return false; }
