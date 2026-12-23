typedef int s4; typedef __int64 s8;
struct K8 { s8 x; };
extern "C" {
s8* f8p(void*); K8* fk8(void*);
int z;
void d_vol(void* a) { *(volatile s8*)f8p(a); z = 1; }
void d_volk8(void* a) { *(volatile K8*)fk8(a); z = 1; }
}
