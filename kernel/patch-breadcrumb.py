#!/usr/bin/env python3
"""给 mainline 内核插早期面包屑：只写 ramoops 保留页 0xaec01000 起的一页。
标签是小端 u32 'D','D','G',digit。全部用 __va()/物理地址，不碰 console 区头部。
"""
import sys, os

HEAD_ANCHOR = "SYM_CODE_START(primary_entry)\n"

# mark1：MMU 之前，物理地址直写
ASM1 = """SYM_CODE_START(primary_entry)
	/* DALI mark1: LK 已跳转，进内核入口（MMU 未开，物理地址） */
	movz	w9, #0xaec0, lsl #16
	add	w9, w9, #0x1000
	movz	w10, #0x4444
	movk	w10, #0x3147, lsl #16		// 'DDG1'
	str	w10, [x9]
"""


def blk(idx, ch):
    return ("\t{ /* DALI mark */ volatile u32 *dali_p = (volatile u32 *)__va(0xaec01000);\n"
            "\t  dali_p[%d] = 0x%s474444u; }\n" % (idx, ch))


MAIN = [
    ("#include <asm/io.h>\n", "#include <asm/io.h>\n#include <asm/memory.h>\n", "append"),
    ("void start_kernel(void)\n{\n", blk(1, "32"), "append"),     # DDG2
    ("\tsetup_arch(&command_line);\n", blk(2, "33"), "append"),    # DDG3
    ("\tconsole_init();\n", blk(3, "34"), "prepend"),              # DDG4
]


def patch(path, anchor, repl, mode):
    src = open(path).read()
    if anchor not in src:
        sys.exit("FAILED: pattern not found in %s:\n%s" % (path, anchor))
    if src.count(anchor) != 1:
        sys.exit("FAILED: ambiguous pattern in %s (%d hits)" % (path, src.count(anchor)))
    if mode == "append":
        src = src.replace(anchor, anchor + repl)
    else:
        src = src.replace(anchor, repl + anchor)
    open(path, "w").write(src)
    print("patched", path)


for a, r, m in MAIN:
    patch("init/main.c", a, r, m)

p = "arch/arm64/kernel/head.S"
s = open(p).read()
if "DALI mark1" in s:
    print("head.S already patched, skip")
    sys.exit(0)
if HEAD_ANCHOR not in s:
    sys.exit("FAILED: head.S anchor missing")
s = s.replace(HEAD_ANCHOR, ASM1, 1)
open(p, "w").write(s)
print("patched", p)
