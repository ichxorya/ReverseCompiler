extern "C" void* memset(void*, int, unsigned __int64);
#pragma intrinsic(memset)
extern void h(void*); extern void h2(void*, void*); extern int e1();
void d1(char* p){ h(p); *(short*)(p+0x20)=0; *(short*)(p+0x60)=0; }
void d2(char* p){ h(p); *(short*)(p+0x20)=0; *(char*)(p+0x60)=0; }
void d3(char* p){ h(p); *(char*)(p+0x20)=0; *(int*)(p+0x60)=0; }
void d4(char* p){ h(p); *(char*)(p+0x20)=0; *(int*)(p+0x60)=0; *(int*)(p+0x80)=0;}
void d5(char* p){ h(p); *(int*)(p+0x60)=5; *(int*)(p+0x80)=5;}
void d6(char* p){ h(p); *(int*)(p+0x60)=500; *(int*)(p+0x80)=500;}
int  d7(char* p){ h(p); *(int*)(p+0x60)=0; return 0;}
bool d8(char* p){ h(p); *(char*)(p+0x60)=0; return false;}
bool d9(char* p){ h(p); *(char*)(p+0x60)=1; return true;}
