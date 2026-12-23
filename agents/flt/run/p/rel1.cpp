void g(); void h(); struct S { float x, y, z; };
void lt_rr_body(float a, float b) { if (a < b) g(); h(); }
void lt_rr_not(float a, float b) { if (!(a < b)) g(); h(); }
int lt_rr_ret(float a, float b) { if (a < b) return 5; g(); return 7; }
int lt_rr_rnt(float a, float b) { if (!(a < b)) return 5; g(); return 7; }
void lt_mr_body(S* p, float b) { if (p->y < b) g(); h(); }
void lt_mr_not(S* p, float b) { if (!(p->y < b)) g(); h(); }
int lt_mr_ret(S* p, float b) { if (p->y < b) return 5; g(); return 7; }
int lt_mr_rnt(S* p, float b) { if (!(p->y < b)) return 5; g(); return 7; }
void lt_rm_body(float a, S* q) { if (a < q->y) g(); h(); }
void lt_rm_not(float a, S* q) { if (!(a < q->y)) g(); h(); }
int lt_rm_ret(float a, S* q) { if (a < q->y) return 5; g(); return 7; }
int lt_rm_rnt(float a, S* q) { if (!(a < q->y)) return 5; g(); return 7; }
void lt_mm_body(S* p, S* q) { if (p->y < q->z) g(); h(); }
void lt_mm_not(S* p, S* q) { if (!(p->y < q->z)) g(); h(); }
int lt_mm_ret(S* p, S* q) { if (p->y < q->z) return 5; g(); return 7; }
int lt_mm_rnt(S* p, S* q) { if (!(p->y < q->z)) return 5; g(); return 7; }
void le_rr_body(float a, float b) { if (a <= b) g(); h(); }
void le_rr_not(float a, float b) { if (!(a <= b)) g(); h(); }
int le_rr_ret(float a, float b) { if (a <= b) return 5; g(); return 7; }
int le_rr_rnt(float a, float b) { if (!(a <= b)) return 5; g(); return 7; }
void le_mr_body(S* p, float b) { if (p->y <= b) g(); h(); }
void le_mr_not(S* p, float b) { if (!(p->y <= b)) g(); h(); }
int le_mr_ret(S* p, float b) { if (p->y <= b) return 5; g(); return 7; }
int le_mr_rnt(S* p, float b) { if (!(p->y <= b)) return 5; g(); return 7; }
void le_rm_body(float a, S* q) { if (a <= q->y) g(); h(); }
void le_rm_not(float a, S* q) { if (!(a <= q->y)) g(); h(); }
int le_rm_ret(float a, S* q) { if (a <= q->y) return 5; g(); return 7; }
int le_rm_rnt(float a, S* q) { if (!(a <= q->y)) return 5; g(); return 7; }
void le_mm_body(S* p, S* q) { if (p->y <= q->z) g(); h(); }
void le_mm_not(S* p, S* q) { if (!(p->y <= q->z)) g(); h(); }
int le_mm_ret(S* p, S* q) { if (p->y <= q->z) return 5; g(); return 7; }
int le_mm_rnt(S* p, S* q) { if (!(p->y <= q->z)) return 5; g(); return 7; }
void gt_rr_body(float a, float b) { if (a > b) g(); h(); }
void gt_rr_not(float a, float b) { if (!(a > b)) g(); h(); }
int gt_rr_ret(float a, float b) { if (a > b) return 5; g(); return 7; }
int gt_rr_rnt(float a, float b) { if (!(a > b)) return 5; g(); return 7; }
void gt_mr_body(S* p, float b) { if (p->y > b) g(); h(); }
void gt_mr_not(S* p, float b) { if (!(p->y > b)) g(); h(); }
int gt_mr_ret(S* p, float b) { if (p->y > b) return 5; g(); return 7; }
int gt_mr_rnt(S* p, float b) { if (!(p->y > b)) return 5; g(); return 7; }
void gt_rm_body(float a, S* q) { if (a > q->y) g(); h(); }
void gt_rm_not(float a, S* q) { if (!(a > q->y)) g(); h(); }
int gt_rm_ret(float a, S* q) { if (a > q->y) return 5; g(); return 7; }
int gt_rm_rnt(float a, S* q) { if (!(a > q->y)) return 5; g(); return 7; }
void gt_mm_body(S* p, S* q) { if (p->y > q->z) g(); h(); }
void gt_mm_not(S* p, S* q) { if (!(p->y > q->z)) g(); h(); }
int gt_mm_ret(S* p, S* q) { if (p->y > q->z) return 5; g(); return 7; }
int gt_mm_rnt(S* p, S* q) { if (!(p->y > q->z)) return 5; g(); return 7; }
void ge_rr_body(float a, float b) { if (a >= b) g(); h(); }
void ge_rr_not(float a, float b) { if (!(a >= b)) g(); h(); }
int ge_rr_ret(float a, float b) { if (a >= b) return 5; g(); return 7; }
int ge_rr_rnt(float a, float b) { if (!(a >= b)) return 5; g(); return 7; }
void ge_mr_body(S* p, float b) { if (p->y >= b) g(); h(); }
void ge_mr_not(S* p, float b) { if (!(p->y >= b)) g(); h(); }
int ge_mr_ret(S* p, float b) { if (p->y >= b) return 5; g(); return 7; }
int ge_mr_rnt(S* p, float b) { if (!(p->y >= b)) return 5; g(); return 7; }
void ge_rm_body(float a, S* q) { if (a >= q->y) g(); h(); }
void ge_rm_not(float a, S* q) { if (!(a >= q->y)) g(); h(); }
int ge_rm_ret(float a, S* q) { if (a >= q->y) return 5; g(); return 7; }
int ge_rm_rnt(float a, S* q) { if (!(a >= q->y)) return 5; g(); return 7; }
void ge_mm_body(S* p, S* q) { if (p->y >= q->z) g(); h(); }
void ge_mm_not(S* p, S* q) { if (!(p->y >= q->z)) g(); h(); }
int ge_mm_ret(S* p, S* q) { if (p->y >= q->z) return 5; g(); return 7; }
int ge_mm_rnt(S* p, S* q) { if (!(p->y >= q->z)) return 5; g(); return 7; }
void eq_rr_body(float a, float b) { if (a == b) g(); h(); }
void eq_rr_not(float a, float b) { if (!(a == b)) g(); h(); }
int eq_rr_ret(float a, float b) { if (a == b) return 5; g(); return 7; }
int eq_rr_rnt(float a, float b) { if (!(a == b)) return 5; g(); return 7; }
void eq_mr_body(S* p, float b) { if (p->y == b) g(); h(); }
void eq_mr_not(S* p, float b) { if (!(p->y == b)) g(); h(); }
int eq_mr_ret(S* p, float b) { if (p->y == b) return 5; g(); return 7; }
int eq_mr_rnt(S* p, float b) { if (!(p->y == b)) return 5; g(); return 7; }
void eq_rm_body(float a, S* q) { if (a == q->y) g(); h(); }
void eq_rm_not(float a, S* q) { if (!(a == q->y)) g(); h(); }
int eq_rm_ret(float a, S* q) { if (a == q->y) return 5; g(); return 7; }
int eq_rm_rnt(float a, S* q) { if (!(a == q->y)) return 5; g(); return 7; }
void eq_mm_body(S* p, S* q) { if (p->y == q->z) g(); h(); }
void eq_mm_not(S* p, S* q) { if (!(p->y == q->z)) g(); h(); }
int eq_mm_ret(S* p, S* q) { if (p->y == q->z) return 5; g(); return 7; }
int eq_mm_rnt(S* p, S* q) { if (!(p->y == q->z)) return 5; g(); return 7; }
void ne_rr_body(float a, float b) { if (a != b) g(); h(); }
void ne_rr_not(float a, float b) { if (!(a != b)) g(); h(); }
int ne_rr_ret(float a, float b) { if (a != b) return 5; g(); return 7; }
int ne_rr_rnt(float a, float b) { if (!(a != b)) return 5; g(); return 7; }
void ne_mr_body(S* p, float b) { if (p->y != b) g(); h(); }
void ne_mr_not(S* p, float b) { if (!(p->y != b)) g(); h(); }
int ne_mr_ret(S* p, float b) { if (p->y != b) return 5; g(); return 7; }
int ne_mr_rnt(S* p, float b) { if (!(p->y != b)) return 5; g(); return 7; }
void ne_rm_body(float a, S* q) { if (a != q->y) g(); h(); }
void ne_rm_not(float a, S* q) { if (!(a != q->y)) g(); h(); }
int ne_rm_ret(float a, S* q) { if (a != q->y) return 5; g(); return 7; }
int ne_rm_rnt(float a, S* q) { if (!(a != q->y)) return 5; g(); return 7; }
void ne_mm_body(S* p, S* q) { if (p->y != q->z) g(); h(); }
void ne_mm_not(S* p, S* q) { if (!(p->y != q->z)) g(); h(); }
int ne_mm_ret(S* p, S* q) { if (p->y != q->z) return 5; g(); return 7; }
int ne_mm_rnt(S* p, S* q) { if (!(p->y != q->z)) return 5; g(); return 7; }
