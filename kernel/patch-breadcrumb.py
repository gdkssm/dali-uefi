#!/usr/bin/env python3
"""早期面包屑：向 Android ramoops console 区尾部写 ASCII 标记。

console 区 = 0xaec01000..0xaec21000，取尾部 0xaec20800 起。
标记：
  0x00 DDG1ENT  primary_entry（内核入口，MMU 未开）
  0x08 DDG2PS   __primary_switched（MMU 已开，用 kimage_voffset 算 VA）
  0x10 DDG3BE   进 start_kernel 前
  0x18 DDG4SK   start_kernel 开头（C）
  0x20 DDG5SA   setup_arch 之后
  0x28 DDG6CI   console_init 之前
  0x30 DDGAS    __primary_switch 开头
  0x38 DDGBS    即将 set_sctlr_el1（MMU 开之前最后一点）
  0x40 DDGNG    __no_granule_support（粒度/VA_BITS 不支持）
"""
import sys

PHYS = 0xaec10000


def asm_phys(off, s):
    """MMU 未开时用物理地址写 8 字节（4 字符 + 可含行尾）。"""
    b = (s + "\0\0\0\0")[:8].encode()
    w0 = int.from_bytes(b[0:4], "little")
    w1 = int.from_bytes(b[4:8], "little")
    return (
        "\t/* DALI mark %s */\n"
        "\tmovz\tw9, #%d, lsl #16\n"
        "\tadd\tw9, w9, #0x%x\n"
        "\tmovz\tw10, #0x%x\n"
        "\tmovk\tw10, #0x%x, lsl #16\n"
        "\tstr\tw10, [x9]\n"
        "\tmovz\tw10, #0x%x\n"
        "\tmovk\tw10, #0x%x, lsl #16\n"
        "\tstr\tw10, [x9, #4]\n"
        "\tdc\tcivac, x9\n"
        % (s, PHYS >> 16, (PHYS & 0xffff) + off, w0 & 0xffff, w0 >> 16, w1 & 0xffff, w1 >> 16)
    )


def blk(off, s):
    b = (s.encode() + b"\0" * 8)[:8]
    v = int.from_bytes(b, "little")
    return MPHYS % (PHYS + off, v)


MPHYS = "\t{ /* DALI mark phys */ volatile unsigned long *d = (volatile unsigned long *)0x%xUL;\n\t  unsigned long v = 0x%xUL; *d = v; __asm__ __volatile__(\"dc civac, %%0\" :: \"r\"(d) : \"memory\"); }\n"

def bphys(off, tag):
    return MPHYS % (PHYS + off, tag)

MEMB = [
    ("\tmemblock_remove(1ULL << PHYS_MASK_SHIFT, ULLONG_MAX);\n", bphys(0xa0, 0x3853), "append"),
    ("\t\tpr_warn(\"Memory doesn't fit in the linear mapping, VA_BITS too small\\n\");\n", bphys(0xa8, 0x3953), "append"),
    ("\t\tlinear_region_size = min_t(u64, linear_region_size, BIT(51));\n\t}\n", bphys(0xb0, 0x4053), "append"),
    ("\t\tinitrd_end = initrd_start + phys_initrd_size;\n\t}\n", bphys(0xb8, 0x4153), "append"),
    ("\tmemblock_reserve(__pa_symbol(_text), _end - _text);\n", bphys(0xc0, 0x4253), "append"),
    ("\tearly_init_fdt_scan_reserved_mem();\n}\n", bphys(0xc8, 0x4353), "prepend"),
]

MMU = [
    ("\tmap_mem();\n", bphys(0x88, 0x3553), "append"),
    ("\tcreate_idmap();\n", bphys(0x90, 0x3653), "append"),
    ("\tdeclare_kernel_vmas();\n", bphys(0x98, 0x3753), "append"),
]

SETUP = [
    ("\t*cmdline_p = boot_command_line;\n", bphys(0x60, 0x3053), "append"),
    ("\tsetup_machine_fdt(__fdt_pointer);\n", bphys(0x68, 0x3153), "append"),
    ("\tsetup_embedded_fdt();\n", bphys(0x70, 0x3253), "append"),
    ("\tparse_early_param();\n", bphys(0x78, 0x3353), "append"),
    ("\tdynamic_scs_init();\n", bphys(0xd0, 0x5053), "append"),
    ("\tlocal_daif_restore(DAIF_PROCCTX_NOIRQ);\n", bphys(0xd8, 0x5153), "append"),
    ("\tcpu_uninstall_idmap();\n", "\t/* DALI keep idmap */\n", "replace"),
    ("\txen_early_init();\n", bphys(0xe8, 0x5353), "append"),
    ("\tefi_init();\n", bphys(0xf0, 0x5453), "append"),
    ("\tarm64_memblock_init();\n", bphys(0x80, 0x3453), "append"),
    ("\tpaging_init();\n", blk(0x38, "DDGS1\\n"), "append"),
    ("\tbootmem_init();\n", blk(0x40, "DDGS2\\n"), "append"),
    ("\tsmp_init_cpus();\n", blk(0x48, "DDGS3\\n"), "append"),
    ("\tunflatten_device_tree();\n", blk(0x50, "DDGS4\\n"), "append"),
]

MAIN = [
    ("#include <asm/io.h>\n", "#include <asm/io.h>\n#include <asm/memory.h>\n", "append"),
    ("\tsetup_arch(&command_line);\n", blk(0x20, "DDG5SA\\n"), "append"),
    ("\tconsole_init();\n", blk(0x28, "DDG6CI\\n"), "prepend"),
    ("static int __ref kernel_init(void *unused)\n{\n\tint ret;\n", blk(0x120, "DDGKA\\n"), "append"),
    ("\tasync_synchronize_full();\n", blk(0x130, "DDGKB\\n"), "append"),
    ("\tpti_finalize();\n", blk(0x140, "DDGKC\\n"), "append"),
    ("\tif (ramdisk_execute_command) {\n", blk(0x150, "DDGKD\\n"), "prepend"),
    ("\t\tpr_err(\"Failed to execute %s (error %d)\\n\",\n",
     "\t\t*(volatile int *)__va(0xaec10970UL) = ret;\n", "prepend"),
    ("\tpanic(\"No working init found.", blk(0x160, "DDGPN\\n"), "prepend"),
]

MARK2 = """
	/* DALI mark2: MMU 已开，主核跳到 VA */
	movz	x10, #0xaec1, lsl #16
	add	x10, x10, #0x800
	add	x9, x4, x10
	movz	w10, #0x4444
	movk	w10, #0x3247, lsl #16		// 'DDG2'
	str	w10, [x9]
	movz	w10, #0x5053
	str	w10, [x9, #4]			// 'PS'
"""

MARK3 = """
	/* DALI mark3: 即将进入 start_kernel */
	ldr_l	x9, kimage_voffset, x10
	movz	x10, #0xaec1, lsl #16
	add	x10, x10, #0x810
	add	x9, x9, x10
	movz	w10, #0x4444
	movk	w10, #0x3347, lsl #16		// 'DDG3'
	str	w10, [x9]
	movz	w10, #0x4245
	movk	w10, #0x0a45, lsl #16		// 'BE'
	str	w10, [x9, #4]
"""


def patch(path, anchor, repl, mode):
    src = open(path).read()
    if src.count(anchor) != 1:
        sys.exit("FAILED: pattern %r hits %d in %s" % (anchor[:40], src.count(anchor), path))
    if mode == "append":
        src = src.replace(anchor, anchor + repl)
    elif mode == "prepend":
        src = src.replace(anchor, repl + anchor)
    else:
        src = src.replace(anchor, repl)
    open(path, "w").write(src)
    print("patched", path)

MMU2 = [
    ("\tarm64_kfence_map_pool();\n", bphys(0x100, 0x6153), "append"),
    ("\t__map_memblock(kernel_start, init_begin, pgprot_tagged(PAGE_KERNEL),\n\t\t       flags);\n", bphys(0x108, 0x6253), "append"),
    ("\t__map_memblock(init_end, kernel_end, pgprot_tagged(PAGE_KERNEL),\n\t\t       flags);\n", bphys(0x110, 0x6353), "append"),
    ("\t\t__map_memblock(start, end, pgprot_tagged(PAGE_KERNEL),\n\t\t\t       flags);\n\t}\n", bphys(0x118, 0x6453), "replace_tail"),
]
for a, r, m in MMU2:
    if m == "replace_tail":
        patch("arch/arm64/mm/mmu.c", a, a + r, "replace")
    else:
        patch("arch/arm64/mm/mmu.c", a, r, m)


for a, r, m in MAIN:
    patch("init/main.c", a, r, m)
for a, r, m in SETUP:
    patch("arch/arm64/kernel/setup.c", a, r, m)
for a, r, m in MMU:
    patch("arch/arm64/mm/mmu.c", a, r, m)
for a, r, m in MEMB:
    patch("arch/arm64/mm/init.c", a, r, m)

p = "arch/arm64/kernel/head.S"
s = open(p).read()
if "DALI mark1" in s:
    print("head.S already patched, skip")
    sys.exit(0)

s = s.replace("SYM_CODE_START(primary_entry)\n",
              "SYM_CODE_START(primary_entry)\n" + asm_phys(0x00, "DDG1ENT"), 1)

INS = [
    ("SYM_FUNC_START_LOCAL(__primary_switch)\n", asm_phys(0x30, "DDGAS"), "append"),
    ("\tset_sctlr_el1\tx0\n", asm_phys(0x38, "DDGBS"), "prepend"),
    ("SYM_FUNC_START_LOCAL(__no_granule_support)\n", asm_phys(0x40, "DDGNG"), "append"),
]
for a, r, m in INS:
    if s.count(a) != 1:
        sys.exit("FAILED: head.S anchor %r hits %d" % (a.strip(), s.count(a)))
    s = s.replace(a, a + r if m == "append" else r + a, 1)

INS2 = [
    ("\tadrp\tx1, reserved_pg_dir\n\tadrp\tx2, __pi_init_idmap_pg_dir\n\tbl\t__enable_mmu\n",
     asm_phys(0x48, "DDGMM"), "append"),
    ("SYM_FUNC_START_LOCAL(__primary_switched)\n", asm_phys(0x50, "DDGPV"), "append"),
    ("\tbl\tstart_kernel\n", asm_phys(0x58, "DDGKI"), "prepend"),
]
REGDUMP = (
	"\t/* DALI regdump */\n"
	"\tmrs\tx11, sctlr_el1\n"
	"\tmrs\tx12, tcr_el1\n"
	"\tmrs\tx13, ttbr0_el1\n"
	"\tmrs\tx14, ttbr1_el1\n"
	"\tmrs\tx15, id_aa64mmfr0_el1\n"
	"\tmrs\tx16, mpidr_el1\n"
	"\tmovz\tw9, #0xaec1, lsl #16\n"
	"\tadd\tw9, w9, #0xe08\n"
	"\tstp\tx11, x12, [x9]\n"
	"\tstp\tx13, x14, [x9, #16]\n"
	"\tstp\tx15, x16, [x9, #32]\n"
	"\tdc\tcivac, x9\n"
	"\tadr\tx17, .\n"
	"\tadrp\tx18, _text\n"
	"\tmovz\tw9, #0xaec1, lsl #16\n"
	"\tadd\tw9, w9, #0xf000\n"
	"\tstp\tx17, x18, [x9]\n"
	"\tstr\tx0, [x9, #16]\n"
	"\tdc\tcivac, x9\n"
)
INS3 = [
    ("\tset_sctlr_el1\tx0\n", asm_phys(0x600, "DDGRG") + REGDUMP, "prepend"),
    ("\tset_sctlr_el1\tx0\n", asm_phys(0x60, "DDGMU"), "append"),
    ("\tldr\tx8, =__primary_switched\n", asm_phys(0x78, "DDGBR"), "prepend"),
]
for a, r, m in INS3:
    if s.count(a) != 1:
        sys.exit("FAILED: head.S anchor3 %r hits %d" % (a.strip(), s.count(a)))
    s = s.replace(a, a + r if m == "append" else r + a, 1)

for a, r, m in INS2:
    if s.count(a) != 1:
        sys.exit("FAILED: head.S anchor2 %r hits %d" % (a.strip(), s.count(a)))
    s = s.replace(a, a + r if m == "append" else r + a, 1)

open(p, "w").write(s)
print("patched", p)

# --- 把 ramoops 打点页映射进 init idmap，否则 MMU 开后的面包屑写不进去 ---
mr = "arch/arm64/kernel/pi/map_range.c"
r = open(mr).read()
IA = """	map_range(&ptep, (u64)__initdata_begin, (u64)_end,
		  (phys_addr_t)__initdata_begin, data_prot, IDMAP_ROOT_LEVEL,
		  (pte_t *)pg_dir, false, 0);
"""
IADD = """
	/* DALI: ramoops 打点页进 init idmap */
	map_range(&ptep, 0xaec00000UL, 0xaec21000UL, 0xaec00000UL,
		  data_prot, IDMAP_ROOT_LEVEL, (pte_t *)pg_dir, false, 0);
"""
if r.count(IA) != 1:
    sys.exit("FAILED: map_range anchor hits %d" % r.count(IA))
r = r.replace(IA, IA + IADD, 1)
open(mr, "w").write(r)
print("patched", mr)

mk = "arch/arm64/kernel/pi/map_kernel.c"
m = open(mk).read()
ANCHOR = """	map_range(&ptep, fdt, (u64)_text > fdt ? min((u64)_text, efdt) : efdt,
		  fdt, PAGE_KERNEL, IDMAP_ROOT_LEVEL,
		  (pte_t *)init_idmap_pg_dir, false, 0);
	dsb(ishst);
"""
ADD = """
	/* DALI: ramoops 打点页也进 idmap */
	map_range(&ptep, 0xaec00000UL, 0xaec21000UL, 0xaec00000UL,
		  PAGE_KERNEL, IDMAP_ROOT_LEVEL,
		  (pte_t *)init_idmap_pg_dir, false, 0);
	dsb(ishst);
	{ volatile u8 *d = (volatile u8 *)(0xaec10080UL);
	  const char *s = "DDGFD"; int i; for (i = 0; s[i]; i++) d[i] = s[i]; }
"""
if m.count(ANCHOR) != 1:
    sys.exit("FAILED: map_kernel anchor hits %d" % m.count(ANCHOR))
m = m.replace(ANCHOR, ANCHOR + ADD, 1)

DEFMARK = """
#define DALI_MARK(off, s) do { \\
	volatile u8 *d_ = (volatile u8 *)(0xaec10000UL + (off)); \\
	const char *m_ = (s); int i_; for (i_ = 0; m_[i_]; i_++) d_[i_] = m_[i_]; } while (0)
"""
MK2 = [
    ("#include \"pi.h\"\n", "\n" + DEFMARK, "append"),
    ("asmlinkage void __init early_map_kernel(u64 boot_status, phys_addr_t fdt)\n{\n",
     "\tDALI_MARK(0x88, \"DDGENT\");\n", "append"),
    ("\tvoid *fdt_mapped = map_fdt(fdt);\n", "\tDALI_MARK(0x68, \"DDGEM\");\n", "append"),
    ("\tmap_kernel(kaslr_offset, va_base - pa_base, root_level);\n",
     "\tDALI_MARK(0x70, \"DDGMK\");\n", "append"),
]
for a, r, mo in MK2:
    if m.count(a) != 1:
        sys.exit("FAILED: map_kernel anchor2 %r hits %d" % (a.strip(), m.count(a)))
    m = m.replace(a, a + r if mo == "append" else r + a, 1)

open(mk, "w").write(m)
print("patched", mk)
