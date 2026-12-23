# c1xx 17.00.61030 (x86_amd64): decisions that change the IL c2 gets

Stage 1c of docs/history/c2_inverse_plan.md. Source: decompile in local/c1decomp/fn/<va>_<name>.c (public PDB names),
index functions.tsv. Rules as "if the game's code shows X, the source had Y"; machine-readable copy:
frontend_inverse.json (observed, source_form, where, va, tag). Prior art (14.00 / x86): work/ext_repos/c2scope_src/docs/c2/
frontend.md, frontend_il.md, il_sym.md, callform.md, inline.md, invert.md.

Tags: [C] read in the 17.00 decompile; [D] from the 14.00 doc, the function exists in 17.00 but was not re-read; [I] inferred.
Tree node tokens below are c1xx's own numbers (not named in the PDB): 2 identifier/symbol, 0xf assign, 0x31 copy-init,
0x11 sequence (comma), 0x10 colon, 0x1e question, 0x23 cast, 0xe9 internal rvalue/convert, 0x13b call, 0x13d intrinsic
call, 0x146 direct function node, 0x147 virtual function node, 0x138 argument node, 0x130 member access, 0x37/0x38 case/default.
Struct offsets (+0x18, +0x1c) are the Ghidra offsets in the s_tree node: +0x18 first child, +0x1c second child / next.

## How the front end is organised (where decisions are made)

1. Parse -> s_tree expression trees (FunctionCall 100cf0d0 -> BuildFunctionCall 100cfd30 -> FinishFunctionCallTree
   100d0ac0; conversions in Conversion_t::*; ternary in build_ternary 100b92d0).
2. Control flow / EH bookkeeping while parsing statements: the CFlow_* family keeps a state stack (temporaries,
   objects with dtors, try, switch). unwind 100cdac0 turns that stack into destructor calls.
3. Tree -> IL byte stream: ttoil 100f72f0 / ttoil_1 1008a980 write a postfix stream through op_toil 1008b680 into the
   ilsExp buffer; statements go through stoil_1 100e3750 (symbol attributes), cbranch 100f6ce0 (conditions).
   c2's reader (RdrReadProc) rebuilds tuples from that stream, so anything c1xx puts in the stream in a given order
   is what c2 can first see.

## 1. Evaluation order

- **Arguments**: build_arg 100ca650 makes each new argument node point at the previous list, so the list head is the
  LAST source argument. ttoil_1's call case emits callee, then `for each node from the head: ttoil_1(arg); op ARG`.
  Result: arguments are evaluated right to left. [C] Inverse: a call order ga, gb for `f(ga(), gb())` appears as gb, ga.
- **Binary operators**: left subtree, right subtree, op (ttoil_1 generic arity-2 tail). [C] Any other order in the game
  comes from c2's re-linearisation (frontend_il.md 2.4: operands that are products / shifts / loads of a call result
  move first), or from the source using named locals. The c2 pass is the same class of rule as before and is not
  decided here.
- **Assignment**: case 0xf/0x31/0x124..0x133 -> ttoil_helper(left) then ttoil_1(right). ttoil_helper emits the OBJECT
  subtree of a member-access lvalue first. So c1xx 17.00 puts `gs()` before `ga()` in `gs()->x = ga()`. The 14.00
  doc says the RHS comes first ("ga, gs", rule 2.3). Unresolved conflict: either 17.00 differs from 14.00 or c2's
  reader reorders. Needs one probe (ex_order s1 at 17.00). [C] for the stream, open for what c2 sees.
- **Member call object**: `this` is the +0x1c child of the function node (0x146 / 0x147) and is emitted with that node,
  i.e. before the CALL marker and the arguments. The 14.00 doc has the object as the last OPARG. Same conflict as
  above, same probe. [C] stream / open.
- **Constructor order**: ConstructorPrologProcessor::Process 100b7be0: ProcessVirtualTables (vfptr stores) then
  ProcessBaseClasses 100b7f30 (class base list +0x34) then ProcessMembers 100b7fb0 (class member list +0x2c).
  Members are visited in DECLARATION order; the initialiser for each comes from GetInitializationExpression, so the
  mem-initialiser-list order never matters. Managed ref classes / WinRT do members then bases. [C] Inverse: write
  members in the class's declaration order; to get another store order, change the class, not the list.
- **Destruction order**: unwind 100cdac0 appends one destroy per state-stack entry from the newest down (temporaries
  first, then objects): LIFO. [C] Base-class dtors (DestroyBaseClasses 10067b60) walk the same +0x34 list forward;
  whether that list is reversed for dtors is not visible there. [I]
- **Side effects hoisted out of expressions, postfix after the statement** [D] (frontend_il.md 2.5, 2.6).

## 2. Struct copy, return by value, RVO / NRVO

- **Hidden return pointer**: AddUDTReturnTempToCallTree 1006f080 (called when the return type has flag 0x8000 from
  FinishFunctionCallTree) builds a temp symbol, takes its address and appends it as the LAST node of the argument
  list, i.e. the leftmost parameter; the call node's type becomes void/pointer. If the class has a non-trivial dtor the
  temp is registered with PushState + CallDtor (destroyed at the end of the full expression). [C] The criterion that
  sets 0x8000 (which classes are returned in memory) is not in this function. [I]
- **Copy elision into a named destination**: ElideCopyCtorCall 100d1850: when the copy ctor target is `pure` and the
  argument is a call whose hidden temp is a 0x148 node (IsTempObjRetFnCall 100d1930), the temp is replaced by the
  destination (CopyTreeReplacingTemp). Inverse: hidden pointer = &local/member and no copy afterwards => `T x = f();`
  / `T x(f());`. A temp + copy => `x = f();` or an impure destination. [C]
- **NRVO**: IsValidRVOExpression 101292b0: the return expression (one 0xe9 stripped) must be an identifier of a local or
  parameter symbol whose cv-stripped type equals the return type and is not const. ReturnStmt 100de1c0 sets
  Current_function[0x40] |= 0x10 as soon as ONE return fails the test, which turns NRVO off for the whole function.
  Inverse: in a function returning by hidden pointer, a named object built in the return slot means every return is
  `return v;` of that type; one different return makes every return copy. [C]
- **Return conversion and cleanup**: ReturnStmt converts with ImplicitTypeConversion(0x36, retType, expr);
  CFlow_ExitReturn 100cd900 stores the value into a temp, runs unwind, and re-reads the temp only when there is
  something to destroy. Inverse: store, dtor calls, reload before `ret` => objects with dtors live at the return. [C]
- **Struct copy**: PTreeSimpleCall 100d1200 / PTreeSimpleCallAssign 1006d650 turn a copy ctor / operator= that is
  trivial into a tree assignment (0xf, or 0x31 init; comma form when class flag +0x51&0x40) of the whole object; c2
  then picks field moves or rep movsd (frontend.md "Struct copies"). Non-trivial => real call. Inverse: block copy
  or field-pair copy = trivial struct copy; a `call memcpy` is a written memcpy. [C]
- **POD value-init** (`T()`): intrinsic 0xad (ptr, 0, size), a memset shape. [I]
- **By-value class parameter with dtor**: CFlow_FormalArgument 100d9e20 pushes CallDtor for the formal, so the CALLEE
  destroys it. [C] Argument conversions that need temporaries (FADoConvs side list) are joined as
  comma(side, callee) in FinishFunctionCallTree, so they run before any argument evaluation. [C]

## 3. Conversions and casts

- One cast node 0x23 per type change (AddCastNode 100bdd10 / 100bebc0); constants fold into the constant (cast_const);
  identical types give no node. [C]
- Promotion: GetTypeForIntegralPromotion 100ba290 (integer type narrower than 4 -> int; enum -> promoted underlying
  type); GetTypeForBigIntegralPromotion 100bc900 (usual arithmetic conversions: wider wins, unsigned wins at equal
  rank). [C]
- Narrowing in assignment / call / return only warns (PerformIntegralConversion 100bca30); the cast node truncates,
  the store width is the LHS type. [C]
- movzx vs movsx follows the signedness of the SOURCE operand type of the cast (decided in c2). [I]
- Conditions: cbranch 100f6ce0 converts the value to bool (class types via their conversion operator, error 0x993 if
  none) and emits one branch with sense (op 0x38 / 0x39). [C] bool `++` is `= 1` (BuildBoolReadModifyWrite
  101491a0), bool `--` is an error. [C]
- `this` adjustment: CastThisToExpectedBase 100d0f90 -> TreeForPpsmWithAlternatePath (path from the object to the
  base that owns the method) then TreeAddOffset for the thunk adjustor; BuildFunctionCall wraps it in 0xe9. [C] Null
  check for pointer upcasts: 14.00 doc only. [D]
- Float <-> int, `(unsigned)f`, `__ftol2` etc. are back-end rules (frontend.md "Float and int conversions"): c1xx only
  emits cast nodes. [D]

## 4. Virtual calls, inline, statics, temporaries

- **Virtual vs direct**: BuildFunctionCall emits node 0x147 (vtable offset constant from the method symbol +0x28 and an
  adjusted `this`) when the callee is virtual (+0x24 & 0x200) and not qualified; 0x146 (symbol) otherwise.
  fDirectCallForVirtual 100cec00 forces the direct form when the object expression names a symbol, inside a
  ctor/dtor on `this`, or when the class is sealed. Inverse: `call [reg+off]` = through pointer/reference;
  direct call of a virtual body = named object, qualified call, ctor/dtor, sealed. [C]
- Vtable guard (/GS): compare of the vtable pointer with ImgBase / ImgEnd and a failure call is built in
  BuildFunctionCall for flagged classes. [C]
- **Function-local static guard**: CreateExecuteOnceGuard 10115210: one int flag var per function (CurrStaticFlagVar,
  thread-local variant for __declspec(thread)), bit k = k-th guarded static (mask doubles, a new var after 32);
  code: `if (flag & mask) goto done; flag |= mask; <init>`; with EH, an EH action clears the bit if the init throws.
  EndExecuteOnceGuard 10148cc0 places the label. The bit is set BEFORE the initialiser runs. [C]
  IsStaticInit 100c12d0: constant / symbolic-address / string initialisers are static data with no guard and no
  code; everything else is dynamic (atexit via GenCallAtExit 1005b740). [C]
- **Temporaries**: CFlow_Temporary 100cd420 registers a temp only if its class has a non-trivial destructor (or a WinRT
  pointer); CFlow_FinishExpression 100f5b90 saves the expression value into a temp when still needed (isTmpNecessary),
  calls unwind (reverse construction order), then reads the temp. [C]
- **Inline marking**: stoil_1 100e3750 builds the function attribute word: 0x40 = inline candidate iff not NoExpansion,
  type flag 0x8000 clear, and (AutoInline pragma || symbol flag 0x100 `inline` || 0x800 `__forceinline`); 0x800000 =
  noinline; NoExpansion is set by SetEHStateInfo 100f52f0 for a function containing EH state kind 8 under /EHsc
  (try/catch, the kind is [I]). c1xx writes the same bit for inline and __forceinline: the difference is made in c2
  (inline.md). [C] StoilDefdFunc 100c6910 emits inline/template/in-class functions only when referenced (COMDAT).
  In-class member bodies are tokenised and parsed after the class (TokenizeInlineMemberFunction 100fe120). [C]
- **switch**: c1xx gives c2 the value and the case list in source order (CFlow_CaseLabel 1012f300 builds the list
  reversed, CFlow_ExitSwitch 1011d5e0 reverses it back; nodes 0x37 case / 0x38 default; duplicate and missing-enum
  checks). No sorting, no table decision. [C]
- **&& || ! in conditions**: cbranch: `!` flips the sense, `&&` / `||` recurse with fresh labels: a chain of branches;
  a value-context `&&` / `||` is not handled here (it goes through the generic path / `?:`). [C]
- **?:** build_ternary 100b92d0: 0x1e(cond, 0x10(a, b)); cond is converted to bool and folded if constant (returns the
  arm); a throw arm takes the other arm's type; arms unified by DoSeperateOperandConversion; class-valued arms with a
  non-lvalue arm are copy-initialised (0x31, flag 0x20000) into the result; EH states in each arm conditionalised. [C]
- **Default arguments**: call-site trees (CFlow_PrepareDefaultArgTree 10135940). [I] dynamic_cast / typeid: helper calls
  (DynamicCast 1005dd60, GenCallDoDynamicCast 1005f870). [I]

## 5. Open items (each needs one probe at 17.00, not run here)

1. Assignment order (`gs()->x = ga()`) and member-call object order: c1xx stream order vs c2's IL order (frontend_il.md
   2.2 / 2.3). Probe: c2trace il at @MscRVO@4 on 17.00 for ex_order s1, c1.
2. Which return types get flag 0x8000 (hidden pointer) for x64: criterion lives outside the functions read here.
3. Base dtor order (list +0x34 forward in DestroyBaseClasses).
4. EH state kind 8 meaning (NoExpansion) and symbol flag bits 0x100 / 0x800 / 0x40 naming.
5. value-context `&&` / `||` lowering (cbranch covers conditions only).


## Probe 2026-12-18 (cl 17.00.61030 x64 /O2, listing call order) settling the two conflicts with frontend_il.md

- `gs()->x = ga();` -> calls gs, ga: the object part of a member lvalue is evaluated BEFORE the right-hand side
  (the 17.00 reading of ttoil_helper holds; the 14.00 doc's "RHS first" does not apply here). [C+M]
- `gs()->m(ga());` -> calls ga, gs: a member call's arguments are evaluated BEFORE its object expression (`this`
  last, as the 14.00 doc says; the reading "this before the arguments" does not hold in the emitted code). [M]
- `f3(ga(), gb());` -> calls gb, ga: arguments right to left. [M]
