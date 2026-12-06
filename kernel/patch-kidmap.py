#!/usr/bin/env python3
"""反证探针：不拆 init idmap，从而让 cpu_uninstall_idmap()~paging_init() 之间
仍有 phys 直写通道（这段窗口无 __va、无 fixmap 可用，见 p211）。

用法：patch-kidmap.py arch/arm64/kernel/setup.c
槽位用 20/21/22，避开 patch-skmain 占用的 10~13。
"""
import sys

SC = sys.argv[1] if len(sys.argv) > 1 else "arch/arm64/kernel/setup.c"
TAG = "DALI_KIDMAP"

s = open(SC).read()
if TAG in s:
    print("already patched")
    sys.exit(0)


def ins_after(anchor, code):
    global s
    if anchor not in s:
        print("anchor not found: %r" % anchor)
        sys.exit(1)
    i = s.find(anchor) + len(anchor)
    s = s[:i] + code + s[i:]


def ins_before(anchor, code):
    global s
    if anchor not in s:
        print("anchor not found: %r" % anchor)
        sys.exit(1)
    i = s.find(anchor)
    s = s[:i] + code + s[i:]


# 1) 开关变量 + 打点 helper（phys 直写，写 0xaec0f000 起 64K 槽）
HELP = '''/* %s */
static bool dali_keep_idmap __initdata = true;

static void __init dali_kmark(int slot, unsigned int val)
{
	*(volatile unsigned int *)(0xaec00000UL + 0x10000UL * slot + 0x100UL) = val;
}

''' % TAG

ANCH = "void __init __no_sanitize_address setup_arch(char **cmdline_p)"
if ANCH not in s:
    print("setup_arch anchor missing")
    sys.exit(1)
s = s.replace(ANCH, HELP + ANCH, 1)

# 2) cpu_uninstall_idmap 变成可跳过（M20 在调用之后、idmap 仍在）
OLD = "\tcpu_uninstall_idmap();\n"
NEW = ("\tif (!dali_keep_idmap) {\n"
       "\t\tcpu_uninstall_idmap();\n"
       "\t}\n"
       "\tdali_kmark(20, 0x53485314);\n")
if OLD not in s:
    print("cpu_uninstall_idmap anchor missing")
    sys.exit(1)
s = s.replace(OLD, NEW, 1)

# 3) arm64_memblock_init 之后 M21，paging_init 之后 M22
ins_after("\tarm64_memblock_init();\n", "\tdali_kmark(21, 0x53485315);\n")
ins_after("\tpaging_init();\n", "\tdali_kmark(22, 0x53485316);\n")

open(SC, "w").write(s)
print("patched: keep-idmap M20/M21/M22")
