typedef unsigned char u1; typedef unsigned int u4; typedef int s4; typedef unsigned __int64 u8; typedef __int64 s8;
extern "C" int g(u4); extern "C" int g8(u8);
extern "C" int c_conv_eq(u4* p) { u4 v = *p + 25; if ((u8)v == 32ui64) return g(v); return 0; }
extern "C" int c_conv_lt(u4* p) { u4 v = *p + 25; if ((u8)v < 32ui64) return g(v); return 0; }
extern "C" int c_conv_zero(u4* p) { u4 v = *p + 25; if ((u8)v == 0ui64) return g(v); return 0; }
extern "C" int c_var_eq(u4* p) { u8 v = *p + 25; if (v == 32ui64) return g((u4)v); return 0; }
extern "C" int c_var_lt(u4* p) { u8 v = *p + 25; if (v < 32ui64) return g((u4)v); return 0; }
extern "C" int c_var_zero(u4* p) { u8 v = *p + 25; if (v == 0ui64) return g((u4)v); return 0; }
extern "C" int c_var_two(u4* p) { u8 v = *p + 25; if (v < 32ui64) return 1; if (v < 64ui64) return 2; return g((u4)v); }
extern "C" int c_conv_two(u4* p) { u4 v = *p + 25; if ((u8)v < 32ui64) return 1; if ((u8)v < 64ui64) return 2; return g(v); }
extern "C" int c_conv_reg(u4* p, u8 q) { u4 v = *p + 25; if ((u8)v < q) return g(v); return 0; }
extern "C" int c_conv_big(u4* p) { u4 v = *p + 25; if ((u8)v < 0x1ffffffffui64) return g(v); return 0; }
extern "C" int c_sconv_lt(s4* p) { s4 v = *p + 25; if ((s8)v < 32i64) return g(v); return 0; }
extern "C" int c_svar_lt(s4* p) { s8 v = *p + 25; if (v < 32i64) return g((u4)v); return 0; }
