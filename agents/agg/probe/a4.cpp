#include <xmmintrin.h>
typedef signed char s1; typedef short s2; typedef int s4; typedef unsigned int u4; typedef __int64 s8; typedef float f4; typedef double f8;
struct K8 { s8 x; }; struct K4 { s4 x; }; struct K2 { s2 x; }; struct K1 { s1 x; }; struct K16 { s8 x, y; }; struct KF { f4 x, y; }; struct KF1 { f4 x; }; struct K12 { s4 x, y, z; };
extern "C" {
s8* f8p(void*); K8* fk8(void*); K4* fk4(void*); K16* fk16(void*); KF* fkf(void*);
s4 cs(s8, s8); s4 ck(s8, K8); s4 ck4(s8, K4); s4 cks(s8, KF); s4 ck12(s8, K12); s4 ckf1(s8, KF1);
int z;
void d_vol(void* a) { *(volatile s8*)f8p(a); z = 1; }
void d_k8(void* a) { *fk8(a); z = 1; }
void d_k8v(void* a) { (void)*fk8(a); z = 1; }
void d_k4(void* a) { *fk4(a); z = 1; }
void d_k16(void* a) { *fk16(a); z = 1; }
void d_kf(void* a) { *fkf(a); z = 1; }
void d_volk8(void* a) { *(volatile K8*)fk8(a); z = 1; }
s4 t_cs(s8* a, s8 b) { return cs(b, *a); }
s4 t_ck(K8* a, s8 b) { return ck(b, *a); }
s4 t_ck4(K4* a, s8 b) { return ck4(b, *a); }
s4 t_cks(KF* a, s8 b) { return cks(b, *a); }
s4 t_ckf1(KF1* a, s8 b) { return ckf1(b, *a); }
s4 t_ck12(K12* a, s8 b) { return ck12(b, *a); }
s4 t_ckl(s8 b, s8 c) { K8 t; t.x = c; return ck(b, t); }
s4 t_ckt(s8 b, s8 c) { K8 t = { c }; return ck(b, t) + 1; }
s4 t_ckp(s8 b, K8 c) { return ck(b, c); }
s4 t_ckf2(s8 b, f4 x, f4 y) { KF t; t.x = x; t.y = y; return cks(b, t); }
s4 t_ck4l(s8 b, s4 c) { K4 t; t.x = c; return ck4(b, t); }
K8 r_k8(s8 a) { K8 t; t.x = a; return t; }
K8 r_k8p(K8* a) { return *a; }
KF r_kf(f4 a, f4 b) { KF t; t.x = a; t.y = b; return t; }
s8 u_k8(void* a) { K8 fk(void*); return fk(a).x + 1; }
void u_k8s(void* a, K8* b) { K8 fk(void*); *b = fk(a); }
void u_k8c(void* a) { K8 fk(void*); ck(1, fk(a)); }
}
