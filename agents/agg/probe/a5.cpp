typedef int s4; typedef __int64 s8; typedef unsigned char u1;
struct K8 { s8 x; }; struct K4 { s4 x; }; struct K1 { u1 x; };
extern "C" {
s8* f8p(void*); K8* fk8(void*); K4* fk4(void*); void g(void*);
int z;
void v1(s8* a) { *(volatile s8*)&a[3]; z = 1; }
void s1(K8* a) { *(volatile K8*)&a[3]; z = 1; }
void v2(s8* a) { *(volatile s8*)&a[3]; g(a); }
void s2(K8* a) { *(volatile K8*)&a[3]; g(a); }
void v3(void* a) { *(volatile s4*)f8p(a); z = 1; }
void s3(void* a) { *(volatile K4*)f8p(a); z = 1; }
s8 v4(s8* a) { *(volatile s8*)a[3]; return a[0]; }
s8 s4_(K8* a) { *(volatile K8*)a[3].x; return a[0].x; }
void v5(s8* a) { *(volatile s8*)f8p(a); *(volatile s8*)f8p(a + 1); }
void s5(s8* a) { *(volatile K8*)f8p(a); *(volatile K8*)f8p(a + 1); }
}
