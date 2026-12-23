extern "C" void FREE(s8); extern "C" void g(s8); 
struct R { s8 a, b; __forceinline R(s8 x, s8 y) { a = x; b = y; } ~R(); };
struct T { s8 p; ~T() { if (p) FREE(p); } __forceinline s8 rel() { s8 t = p; p = 0; return t; } };
struct U { s8 o0, o8; __forceinline U(s8 a, s8 b) { o0 = a; o8 = b; } __forceinline ~U() { s8 f = o8; if (f) ((void(*)(s8))f)(o0); } };
R q1(T a1, s8 a2) { return R(a1.rel(), a2); }
R q2(P a1, s8 a2) { s8 t = *(s8*)a1; *(s8*)a1 = 0; U u(t, 0); return R(u.o0, a2); }
R q3(P a1, s8 a2) { s8 t = *(s8*)a1; *(s8*)a1 = 0; R r(t, a2); return r; }
R q4(P a1, s8 a2) { s8 t = *(s8*)a1; *(s8*)a1 = 0; R r(t, a2); g(0); return r; }
R q5(P a1, s8 a2) { s8 t = *(s8*)a1; *(s8*)a1 = 0; R r(t, a2); g((s8)&r); return r; }
