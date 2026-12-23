typedef float f4; typedef double f8; typedef int s4; typedef __int64 s8;
struct V2 { f4 x, y; };
extern "C" s4 sk_v(f4* a, f4* b, f4 k) { f4 x = a[0] + k; f4 y = a[1] + k; if (b[0] > 1.0f) { if (x > b[1] && y > b[2]) return 5; } return 1; }
extern "C" s4 sk_s(f4* a, f4* b, f4 k) { V2 q; q.x = a[0] + k; q.y = a[1] + k; if (b[0] > 1.0f) { if (q.x > b[1] && q.y > b[2]) return 5; } return 1; }
extern "C" s4 sk_i(s4* a, s4* b, s4 k) { s4 x = a[0] + k; s4 y = a[1] + k; if (b[0] > 1) { if (x > b[1] && y > b[2]) return 5; } return 1; }
