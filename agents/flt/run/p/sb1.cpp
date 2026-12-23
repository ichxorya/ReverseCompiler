typedef float f4;
extern "C" void g();
extern "C" f4 q_1(f4 b) { b -= 3.0f; g(); return b; }
extern "C" f4 q_2(f4 b) { b = b - 3.0f; g(); return b; }
extern "C" f4 q_3(f4 b) { f4 c = b - 3.0f; g(); return c; }
extern "C" void q_4(f4* b) { b[0] -= 3.0f; }
extern "C" void q_5(f4* b) { b[0] = b[0] - 3.0f; }
extern "C" void q_6(f4* b, f4 c) { c -= 3.0f; b[0] = c; }
extern "C" void q_7(f4* b, f4 c) { b[0] = c - 3.0f; }
extern "C" void q_8(f4* b, f4 c) { f4 d = c; d -= 3.0f; b[0] = d; b[1] = c; }
extern "C" void q_9(f4* b, f4 c) { f4 d = c - 3.0f; b[0] = d; b[1] = c; }
