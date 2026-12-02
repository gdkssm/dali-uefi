#!/usr/bin/env python3
"""早期面包屑：向 Android ramoops console 区尾部写 ASCII 标记。

console 区 = 0xaec01000..0xaec21000，取尾部 0xaec20800，避开 Android 日志主体。
asms 标记用 kimage_voffset(x4) 动态算线性映射 VA，不依赖 VA_BITS 常量。
标记：DDG1ENT(内核入口) DDG2PS(MMU后) DDG3BE(进C前) DDG4SK/5SA/6CI(C侧)
"""
import sys

PHYS = 0xaec20800

ASM = """SYM_CODE_START(primary_entry)
	/* DALI mark1: 内核入口（MMU 未开，物理地址） */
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
    ("void start_kernel(void)\n{\n", blk(0x18, "DDG4SK\\n"), "append"),
    ("\tsetup_arch(&command_line);\n", blk(0x20, "DDG5SA\\n"), "append"),
    ("\tconsole_init();\n", blk(0x28, "DDG6CI\\n"), "prepend"),
]

# kimage_voffset 存好后 x4 = 内核 VA-PA 差；之后靠 ldr_l 取回
MARK2 = """
	/* DALI mark2: MMU 已开，主核跳到 VA */
	movz	x10, #0xaec2, lsl #16
	add	x10, x10, #0x800
	add	x9, x4, x10
	movz	w10, #0x4444
	movk	w10, #0x3247, lsl #16		// 'DDG2'
	str	w10, [x9]
	movz	w10, #0x5053
	str	w10, [x9, #4]			// 'PS\\0\\0'
"""

MARK3 = """
	/* DALI mark3: 即将进入 start_kernel */
	ldr_l	x9, kimage_voffset, x10
	movz	x10, #0xaec2, lsl #16
	add	x10, x10, #0x810
	add	x9, x9, x10
	movz	w10, #0x4444
	movk	w10, #0x3347, lsl #16		// 'DDG3'
	str	w10, [x9]
	movz	w10, #0x4245
	movk	w10, #0x0a45, lsl #16		// 'BE\\n'
	str	w10, [x9, #4]
"""


def patch(path, anchor, repl, mode):
    src = open(path).read()
    if src.count(anchor) != 1:
        sys.exit("FAILED: pattern %r hits %d in %s" % (anchor[:40], src.count(anchor), path))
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
if "SYM_CODE_START(primary_entry)\n" not in s:
    sys.exit("FAILED: head.S anchor missing")
s = s.replace("SYM_CODE_START(primary_entry)\n", ASM, 1)

A2 = "\tstr_l\tx4, kimage_voffset, x5\t\t// physical mappings\n"
A3 = "\tbl\tstart_kernel\n"
for a, r in ((A2, MARK2), (A3, MARK3)):
    if s.count(a) != 1:
        sys.exit("FAILED: head.S anchor %r hits %d" % (a.strip(), s.count(a)))
    s = s.replace(a, (a + r) if a is A2 else (r + a), 1)
open(p, "w").write(s)
print("patched", p)
