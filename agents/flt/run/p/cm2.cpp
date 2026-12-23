typedef float f4; typedef unsigned char u1;
extern "C" void g(); extern "C" void h(f4); extern "C" f4 k();
static const f4 KV = 24.0f; extern f4 GV; extern const f4 GC;
extern "C" void v_1(f4* a) { f4 v = *a; if (v < 2.0f) g(); }
extern "C" void v_1b(f4* a) { f4 v = *a; g(); if (v < 2.0f) g(); }
extern "C" void v_2(f4* a) { f4 v = *a; if (v < 2.0f) h(v); }
extern "C" void v_3(f4* a) { if (*a < 2.0f) h(*a); }
extern "C" void v_4(f4* a) { if (*a < 2.0f) *a = 2.0f; }
extern "C" void v_4b(f4* a) { f4 v = *a; if (v < 2.0f) v = 2.0f; *a = v; }
extern "C" void v_5(f4* a, f4* b) { f4 v = *a; if (v < *b) h(v); }
extern "C" void v_6(f4* a, f4* b) { if (*a < *b) h(*a); }
extern "C" void v_7(f4* a, f4* b) { if (*a < *b) h(*b); }
extern "C" void v_8(f4* a, f4 b) { f4 v = *a; if (v < b) g(); }
extern "C" void v_9(f4* a, f4 b) { f4 v = *a; if (v < b) h(v); }
extern "C" void v_10(f4* a) { if (*a < 2.0f || *a > 3.0f) g(); }
extern "C" void v_11(volatile f4* a) { if (*a < 2.0f) g(); }
extern "C" void v_12(f4* a) { if (*a < GV) g(); }
extern "C" void v_13(f4* a) { if (GV < *a) g(); }
extern "C" void v_14(f4* a) { if (GV < 2.0f) g(); }
extern "C" void v_15(f4* a) { if (*a < GC) g(); }
extern "C" bool v_16(f4* a) { return *a < 2.0f; }
extern "C" bool v_17(f4* a, f4* b) { return *a < *b; }
extern "C" bool v_18(f4* a) { f4 v = *a; return v < 2.0f; }
extern "C" f4 v_19(f4* a) { return *a < 2.0f ? 1.0f : 3.0f; }
extern "C" int v_20(f4* a) { return *a < 2.0f ? 1 : 3; }
extern "C" void v_21(f4* a) { if (-*a < 2.0f) g(); }
extern "C" void v_22(f4* a) { if (*a > -2.0f && *a < 2.0f) g(); }
extern "C" void v_23(int* a) { if ((f4)*a < 2.0f) g(); }
extern "C" void v_24(f4* a) { if (k() < *a) g(); }
extern "C" void v_25(f4* a) { if (*a > k()) g(); }
