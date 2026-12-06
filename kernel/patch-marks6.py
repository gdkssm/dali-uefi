#!/usr/bin/env python3
"""marks6：开 MMU 之后的打点。

MMU 开之前只能物理写；开之后 ramoops 只有线性映射可达，所以：
  - head.S 的 __primary_switched 里用 __va 别名（PAGE_OFFSET+phys）写 MMU1
  - C 侧 init/main.c 里 dali_mark() 依次写 START/ARCH/INIT/PREP/REST...
写点 0xaec1f100 起（p153 已实测可读的块）。

标记格式：4 字节 ASCII，小端，递增偏移。
 """
import sys

BASE_PHYS = 0xAEC3FC00
HEAD = "arch/arm64/kernel/head.S"
MAIN = "init/main.c"

ASM = """
	/* DALI mark: MMU 已开，走线性映射写 ramoops */
	stp	x9, x10, [sp, #-16]!
	movz	x9, #0xffff, lsl #48
	movk	x9, #0x0000, lsl #32
	movk	x9, #0xaec3, lsl #16
	movk	x9, #0xfc00
	movz	w10, #0x5531
	movk	w10, #0x4d4d, lsl #16	/* 0x4d4d5531 = "MMU1" LE */
	str	w10, [x9]
	ldp	x9, x10, [sp], #16
"""

HELPER = r"""
/* ---- dali marks6 ---- */
#include <asm/memory.h>
static void dali_mark(char a, char b, char c, char d)
{
	static int dali_idx;
	volatile u32 *slot;

	if (dali_idx > 0x3c)
		return;
	slot = (volatile u32 *)__va(0xAEC3FC00UL) + dali_idx;
	*slot = (u32)(u8)a | ((u32)(u8)b << 8) | ((u32)(u8)c << 16) | ((u32)(u8)d << 24);
	dali_idx++;
}
/* ---- end dali marks6 ---- */
"""

def patch_head():
    s = open(HEAD).read()
    if "DALI mark: MMU" in s:
        print("head already patched")
        return
    import re
    m = [mm for mm in re.finditer(r"^SYM_(?:CODE|FUNC)_START(?:_LOCAL)?\(__primary_switched\)$", s, re.M)]
    if len(m) != 1:
        sys.exit("__primary_switched anchor count=%d" % len(m))
    end = s.index("\n", m[0].end()) + 1
    s = s[:end] + ASM + s[end:]
    open(HEAD, "w").write(s)
    print("head OK")

def patch_main():
    s = open(MAIN).read()
    if "dali_mark" in s:
        print("main already patched")
        return
    import re
    ms = [m for m in re.finditer(r"^[^\n]*start_kernel\(void\)\s*$", s, re.M)]
    if len(ms) != 1:
        print("WARN: start_kernel decls found=%d" % len(ms))
        for m in ms:
            print("   ", s[m.start():m.end()])
        sys.exit(1)
    st = ms[0].start()
    st = s.rindex("\n", 0, st) + 1
    s = s[:st] + HELPER + "\n" + s[st:]
    if "dali_mark('S','T','R','T');" not in s:
        s = s.replace("{\n\tset_task_stack_end_magic(&init_task);", "{\n\tdali_mark('S','T','R','T');\n\tset_task_stack_end_magic(&init_task);", 1)

    inserts = [
        ("\tset_task_stack_end_magic(&init_task);\n", "\tdali_mark('S','T','R','T');\n", "start_kernel"),
        ("void __init setup_arch(char **cmdline_p)\n{\n", "\tdali_mark('A','R','C','H');\n", "setup_arch"),
        ("static void __init mm_init(void)\n{\n", "\tdali_mark('M','M','I','N');\n", "mm_init"),
        ("static noinline void __init kernel_init_freeable(void)\n{\n", "\tdali_mark('K','F','R','E');\n", "kernel_init_freeable"),
        ("asmlinkage __visible void __init __no_sanitize_address __noreturn start_kernel(void)\n{\n", "", ""),
    ]
    for old, new, name in inserts:
        if not new:
            continue
        c = s.count(old)
        if c != 1:
            print("WARN: %s anchor count=%d, skipped" % (name, c))
            continue
        s = s.replace(old, old + new, 1)
    open(MAIN, "w").write(s)
    print("main OK")

patch_head()
patch_main()
