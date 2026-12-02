#!/usr/bin/env python3
"""早期面包屑：向 Android ramoops console 区尾部写 ASCII 标记。
console 区 = 0xaec01000..0xaec21000；取尾部 0xaec20800，避免被 Android 日志覆盖。
标记：DDG1ENT（head.S 入口，MMU 未开） / DDG2SK / DDG3SA / DDG4CI。
"""
import sys

PHYS = 0xaec20800

HEAD_ANCHOR = "SYM_CODE_START(primary_entry)\n"

ASM1 = """SYM_CODE_START(primary_entry)
	/* DALI mark1: 内核入口（MMU 未开，写物理地址） */
	movz	w9, #0xaec2, lsl #16
	add	w9, w9, #0x800
	movz	w10, #0x4444
	movk	w10, #0x3147, lsl #16		// 'DDG1'
	str	w10, [x9]
	movz	w10, #0x4e45
	movk	w10, #0x0a54, lsl #16		// 'ENT\\n'
	str	w10, [x9, #4]
	dc	civac, x9
"""


def blk(off, s):
    return ("\t{ /* DALI mark */ volatile char *d = (volatile char *)__va(0x%xUL);\n"
            "\t  const char *m = \"%s\"; int i; for (i = 0; m[i]; i++) d[i] = m[i]; }\n"
            % (PHYS + off, s))


MAIN = [
    ("#include <asm/io.h>\n", "#include <asm/io.h>\n#include <asm/memory.h>\n", "append"),
    ("void start_kernel(void)\n{\n", blk(8, "DDG2SK\\n"), "append"),
    ("\tsetup_arch(&command_line);\n", blk(16, "DDG3SA\\n"), "append"),
    ("\tconsole_init();\n", blk(24, "DDG4CI\\n"), "prepend"),
]


def patch(path, anchor, repl, mode):
    src = open(path).read()
    if anchor not in src:
        sys.exit("FAILED: pattern not found in %s:\n%s" % (path, anchor))
    if src.count(anchor) != 1:
        sys.exit("FAILED: ambiguous pattern in %s (%d hits)" % (path, src.count(anchor)))
    src = src.replace(anchor, anchor + repl if mode == "append" else repl + anchor)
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
open(p, "w").write(s.replace(HEAD_ANCHOR, ASM1, 1))
print("patched", p)
