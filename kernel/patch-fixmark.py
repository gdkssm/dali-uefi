#!/usr/bin/env python3
"""在 cpu_uninstall_idmap() 之后、paging_init() 之前打点。

这段窗口既无 init idmap（phys 直写会 fault）也无线性映射（__va 会 fault），
唯一可用通道是 fixmap：set_fixmap() 把 ramoops 页临时映射到 TTBR1 的 fixmap 区。

用法：patch-fixmark.py arch/arm64/include/asm/fixmap.h arch/arm64/kernel/setup.c
标记：M10 cpu_uninstall_idmap 后，M11 arm64_memblock_init 后
"""
import sys

FH = sys.argv[1] if len(sys.argv) > 1 else "arch/arm64/include/asm/fixmap.h"
SC = sys.argv[2] if len(sys.argv) > 2 else "arch/arm64/kernel/setup.c"
TAG = "DALI_FIXMARK"

h = open(FH).read()
s = open(SC).read()
if TAG in s:
    print("already patched")
    sys.exit(0)

# 1) fixmap.h 加两个专用槽
ENUM = "enum fixed_addresses {"
if ENUM not in h:
    print("fixmap enum anchor missing")
    sys.exit(1)
if "FIX_DALI_MARK0" not in h:
    h = h.replace(ENUM, ENUM + "\n\tFIX_DALI_MARK0,\n\tFIX_DALI_MARK1,", 1)
    open(FH, "w").write(h)
    print("fixmap: FIX_DALI_MARK0/1 added")

# 2) setup.c 加 helper
HELP = '''/* %s: fixmap 通道打点（idmap 已拆、线性映射未建时唯一可用） */
static void __init dali_fixmark(enum fixed_addresses idx, int slot, unsigned int val)
{
	unsigned long v;

	set_fixmap(idx, (phys_addr_t)(0xaec00000UL + (unsigned long)slot * 0x10000UL + 0x100UL));
	v = fix_to_virt(idx);
	*(volatile unsigned int *)v = val;
}

''' % TAG

ANCH = "void __init __no_sanitize_address setup_arch(char **cmdline_p)"
if ANCH not in s:
    print("setup_arch anchor missing")
    sys.exit(1)
s = s.replace(ANCH, HELP + ANCH, 1)


def ins_after(anchor, code):
    global s
    if anchor not in s:
        print("anchor not found: %r" % anchor)
        sys.exit(1)
    i = s.find(anchor) + len(anchor)
    s = s[:i] + code + s[i:]


def mark(idx, slot):
    return ("\t/* %s M%d */\n\tdali_fixmark(%s, %d, 0x%x);\n"
            % (TAG, slot, idx, slot, 0x53485300 + slot))


ins_after("\tcpu_uninstall_idmap();\n", mark("FIX_DALI_MARK0", 10))
ins_after("\tarm64_memblock_init();\n", mark("FIX_DALI_MARK1", 11))

open(SC, "w").write(s)
print("patched: fixmap M10/M11")
