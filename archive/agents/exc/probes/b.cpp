void FUN_B(s8, s8);
void FUN_C(s8, s8);
void FUN_K(s8, s8, s8, s8);
struct U { s8 o0; s8 o8; };
struct O1 : U { O1(s8); __forceinline ~O1() { s8 v1; v1 = *(s8*)((s8)this + 8i64); if (v1 != 0i64) { ((void(*)(s8))v1)(*(s8*)(s8)this); } *(s8*)(s8)this = 0i64; } };
struct R1 { char b[16]; R1(s8); ~R1(); };
struct T_ { R1 q1(); R1 q2(); R1 q3(); R1 q4(s8); R1 q5(s8); R1 q6(); R1 q7(); };
R1 T_::q1() { return R1((s8)&O1((s8)this)); }
struct O2 : U { O2(s8); __forceinline ~O2() { s8 v1; v1 = o8; if (v1 != 0i64) { ((void(*)(s8))v1)(o0); } o0 = 0i64; } };
R1 T_::q2() { return R1((s8)&O2((s8)this)); }
R1 T_::q3() { O1 u((s8)this); return R1((s8)&u); }
struct R2 { char b[40]; __forceinline R2() { *(s8*)(s8)this = 0; *(s8*)((s8)this + 8) = 0; *(s8*)((s8)this + 16) = 0; *(s8*)((s8)this + 24) = 0; *(s1*)((s8)this + 32) = 0; *(s8*)((s8)this + 8) = *(s8*)(s8)this; } ~R2(); };
R2 q8(s8 a0) { R2 r0; FUN_C(a0, (s8)&r0); return r0; }
struct T2_ { R2 q9(); };
R2 T2_::q9() { R2 r0; FUN_C((s8)this, (s8)&r0); return r0; }
struct R3 { char b[16]; R3(s8, s8, s8); ~R3(); };
R3 q10(s8 a1, s8 a2, s8 a3) { R3 r0(5, a2, a3); FUN_C((s8)&r0, a1); return r0; }
