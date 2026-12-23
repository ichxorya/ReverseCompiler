typedef unsigned long long u8; typedef long long s8; typedef unsigned int u4; typedef int s4; typedef unsigned char u1; typedef signed char s1;
extern "C" { s8 g1(s8, u8); s8 g2(s8, u8); extern u8 G; }
extern "C" u8 a_and(s8 *a, u8 n) { n = n + 3 & ~3ull; if (*a) { g1(*a, n * 16); a[1] = n; return 0; } *a = g2(*a, n * 16); a[1] = n; return n; }
extern "C" u8 a_div(s8 *a, u8 n) { n = (n + 4 - 1) / 4 * 4; if (*a) { g1(*a, n * 16); a[1] = n; return 0; } *a = g2(*a, n * 16); a[1] = n; return n; }
extern "C" u8 a_new(s8 *a, u8 n) { u8 m = n + 3 & ~3ull; if (*a) { g1(*a, m * 16); a[1] = m; return 0; } *a = g2(*a, m * 16); a[1] = m; return m; }
extern "C" u8 a_newdiv(s8 *a, u8 n) { u8 m = (n + 4 - 1) / 4 * 4; if (*a) { g1(*a, m * 16); a[1] = m; return 0; } *a = g2(*a, m * 16); a[1] = m; return m; }
extern "C" u4 b_and(s8 *a, u4 n) { n = n + 3 & ~3u; if (*a) { g1(*a, n * 16); a[1] = n; return 0; } *a = g2(*a, n * 16); a[1] = n; return n; }
extern "C" u4 b_div(s8 *a, u4 n) { n = (n + 4 - 1) / 4 * 4; if (*a) { g1(*a, n * 16); a[1] = n; return 0; } *a = g2(*a, n * 16); a[1] = n; return n; }
extern "C" s4 c_and(s8 *a, s4 n) { n = n + 3 & ~3; if (*a) { g1(*a, n * 16); a[1] = n; return 0; } *a = g2(*a, n * 16); a[1] = n; return n; }
extern "C" s4 c_div(s8 *a, s4 n) { n = (n + 4 - 1) / 4 * 4; if (*a) { g1(*a, n * 16); a[1] = n; return 0; } *a = g2(*a, n * 16); a[1] = n; return n; }
