#!/usr/bin/env python3
"""dalilog：早期启动打点直写 ramoops（合规 persistent_ram_buffer 格式），
   并在 __delay() 自旋里打点；启动 15s 后自己用 RGU 带 key 的 SWRST 做暖复位
   （按 dali-uefi-notes.md：只有 RGU 带 key SWRST 能保住 pstore）。

   产物：
     arch/arm64/lib/dali_probe.c   （新文件）
     arch/arm64/lib/Makefile       （obj-y += dali_probe.o）
     arch/arm64/lib/delay.c        （__delay 循环里插 dali_hook_delay）
     init/main.c                   （ARM/TIME/PREREST/KINIT/BASIC/LVL 打点）

   读取：A 起来后 /sys/fs/pstore/console-ramoops-0 里找 "ARM"/"TIME"/"SPIN"。
"""
import re
import sys
import os

KDIR = sys.argv[1] if len(sys.argv) > 1 else "."

PROBE_C = r'''
// SPDX-License-Identifier: GPL-2.0
/* DALI early boot logger -> ramoops (persistent_ram_buffer) + RGU warm reset */
#include <linux/kernel.h>
#include <linux/types.h>
#include <linux/io.h>
#include <linux/string.h>
#include <asm/memory.h>

#define DALI_SIG		0x43474244u	/* "DBGC" */
#define DALI_HDR		12u
#define DALI_CAP		0x8000u		/* 32 KiB per zone */
#define DALI_NZONES		2
#define DALI_RGU		0x1c010000UL
#define DALI_RGU_SWRST		0x14
#define DALI_RGU_SWRST_KEY	0x22000000u
#define DALI_RESET_SECS		15

static const unsigned long dali_pa[DALI_NZONES] = {
	/* zone 顺序按 fs/pstore/ram.c：record(无) -> console -> ftrace(无) -> pmsg
	 * bootargs: ramoops.mem_address=0xaec00000 mem_size=0x410000
	 *           console_size=0x200000 pmsg_size=0x200000
	 * => console=0xaec00000, pmsg=0xaee00000（A 槽 pmsg 仅用 547B，不覆盖尾部）
	 * 旧表里的 0xaed00000/0xaef00000 全是错址，p312 因此啥也没留下 */
	0xaee00000UL, 0xaec00000UL,
};
static volatile u32 *dali_va[DALI_NZONES];
static void __iomem *dali_rgu;
static int dali_ready, dali_dead, dali_rgu_ready;
static u64 dali_hz = 24000000ULL, dali_t0, dali_tlast;

static inline u64 dali_cnt(void)
{
	u64 v;
	asm volatile("isb; mrs %0, cntvct_el0" : "=r"(v));
	return v;
}

static void dali_zone_write(int z, const char *s, unsigned int len)
{
	volatile u32 *b = dali_va[z];
	u32 sz;

	if (!b)
		return;
	if (b[0] != DALI_SIG) {
		b[0] = DALI_SIG;
		b[1] = 0;
		b[2] = 0;
	}
	sz = b[2];
	if (sz > DALI_CAP || sz + len > DALI_CAP)
		return;
	memcpy((u8 *)b + DALI_HDR + sz, s, len);
	b[2] = sz + len;
	b[1] = sz + len;	/* start == size -> 未回绕，读从 data[0] 起 */
}

void dali_mark(const char *tag, unsigned long v)
{
	char o[64];
	unsigned int n = 0, i;
	int z;

	if (!dali_ready || dali_dead)
		return;
	while (tag[n] && n < 40) {
		o[n] = tag[n];
		n++;
	}
	o[n++] = ' ';
	for (i = 16; i > 0; i--) {
		unsigned int d = (v >> ((i - 1) * 4)) & 0xf;
		o[n++] = (d < 10) ? ('0' + d) : ('a' + d - 10);
	}
	o[n++] = '\n';
	for (z = 0; z < DALI_NZONES; z++)
		dali_zone_write(z, o, n);
}

/* setup_arch 之后调用：线性映射可用，才能 __va() 写保留内存 */
void dali_arm(void)
{
	u64 frq = 0;
	int z;

	if (dali_ready)
		return;
	asm volatile("mrs %0, cntfrq_el0" : "=r"(frq));
	if (frq > 1000)
		dali_hz = frq;
	for (z = 0; z < DALI_NZONES; z++) {
		dali_va[z] = (volatile u32 *)__va(dali_pa[z]);
		dali_va[z][0] = DALI_SIG;
		dali_va[z][1] = 0;
		dali_va[z][2] = 0;
	}
	dali_t0 = dali_cnt();
	dali_ready = 1;
	dali_mark("ARM", (unsigned long)dali_hz);
}

/* rest_init 之前调用：此时 vmalloc 就绪，ioremap 可用 */
void dali_arm_rgu(void)
{
	if (dali_rgu_ready)
		return;
	dali_rgu = ioremap(DALI_RGU, 0x1000);
	dali_rgu_ready = 1;
	dali_mark("RGU", dali_rgu ? 1 : 0);
}

/* 由 __delay() 自旋循环调用：caller = 陷入自旋的调用者返回地址 */
void dali_hook_delay(unsigned long caller)
{
	u64 t;

	if (!dali_ready || dali_dead)
		return;
	t = dali_cnt() - dali_t0;
	if (t > dali_tlast + (dali_hz / 2)) {
		dali_tlast = t;
		dali_mark("SPIN", caller);
	}
	if (t > (u64)DALI_RESET_SECS * dali_hz) {
		dali_mark("RESET", caller);
		dali_dead = 1;
		if (dali_rgu)
			writel(DALI_RGU_SWRST_KEY,
			       (char __iomem *)dali_rgu + DALI_RGU_SWRST);
		for (;;)
			asm volatile("yield");
	}
}
'''

MAIN_MARKS = [
    ("setup_arch", r"^([ \t]*)setup_arch\(&\w+\);[ \t]*$",
     "dali_arm();\n%sdali_mark(\"SETUP\", 0);\n"),
    ("time_init", r"^([ \t]*)time_init\(\);[ \t]*$", "dali_mark(\"TIME\", 0);\n"),
    ("rest_init", r"^([ \t]*)rest_init\(\);[ \t]*$", "dali_arm_rgu();\n%sdali_mark(\"PREREST\", 0);\n"),
    ("basic_setup", r"^([ \t]*)do_basic_setup\(\);[ \t]*$", "dali_mark(\"BASIC\", 0);\n"),
    ("initcalls", r"^([ \t]*)for \(level = 0; level < ARRAY_SIZE\(initcall_levels\) - 1; level\+\+\) \{[ \t]*$",
     "dali_mark(\"LVL\", (unsigned long)level);\n"),
]


def patch_main(kdir):
    p = os.path.join(kdir, "init/main.c")
    s = open(p).read()
    if "dali_mark" in s:
        print("main.c already patched")
        return
    decl = ('\nextern void dali_mark(const char *tag, unsigned long v);\n'
            'extern void dali_arm(void);\n'
            'extern void dali_arm_rgu(void);\n\n')
    m = re.search(r"^#include <[^>]+>[ \t]*$", s, re.M)
    s = s[: m.end()] + "\n" + decl + s[m.end():]

    for name, pat, body in MAIN_MARKS:
        mm = re.search(pat, s, re.M)
        if not mm:
            print("  skip anchor:", name)
            continue
        indent = mm.group(1)
        # body: lines starting with %s get indent; plain lines get indent too
        lines = []
        for ln in body.splitlines():
            lines.append(indent + (ln % indent if "%s" in ln else ln))
        ins = "\n".join(lines) + "\n"
        if name in ("setup_arch", "basic_setup"):
            pos = mm.end()
            s = s[:pos] + "\n" + ins.rstrip("\n") + s[pos:]
        elif name == "initcalls":
            pos = mm.end()
            s = s[:pos] + "\n" + ins + s[pos:]
        else:
            s = s[: mm.start()] + ins + s[mm.start():]
        print("  patched:", name)
    open(p, "w").write(s)


WAIT_STMTS = ("cpu_relax();", "wfe();", "wfet(end);")


def patch_delay(kdir):
    p = os.path.join(kdir, "arch/arm64/lib/delay.c")
    s = open(p).read()
    if "dali_hook_delay" in s:
        print("delay.c already patched")
        return
    m = re.search(r"^void __delay\(unsigned long cycles\)\n\{\n", s, re.M)
    if not m:
        print("!! __delay anchor missing; head:")
        print(s[:1500])
        return
    s = s[:m.end()] + "\textern void dali_hook_delay(unsigned long);\n" + s[m.end():]

    # while (<cond>) <stmt>;  ->  while (<cond>) { hook; <stmt>; }
    n = [0]

    def repl(mm):
        ind, cond, stmt = mm.group(1), mm.group(2), mm.group(3)
        n[0] += 1
        return ("%swhile (%s) {\n%sdali_hook_delay((unsigned long)__builtin_return_address(0));\n"
                "%s%s\n%s}") % (ind, cond, ind + "\t", ind + "\t", stmt, ind)

    pat = r"([ \t]*)while \((.*? < cycles)\)\n[ \t]*(cpu_relax\(\);|wfe\(\);|wfet\(end\);)"
    s, k = re.subn(pat, repl, s)

    m3 = re.search(r"inline void __const_udelay\(unsigned long xloops\)\n\{\n", s)
    if m3:
        s = s[:m3.end()] + "\tdali_hook_delay((unsigned long)__builtin_return_address(0));\n" + s[m3.end():]
    else:
        print("!! __const_udelay anchor missing")
    open(p, "w").write(s)
    print("  patched: delay.c loops=%d const_udelay=%s" % (k, bool(m3)))


def add_file(kdir):
    p = os.path.join(kdir, "arch/arm64/lib/dali_probe.c")
    open(p, "w").write(PROBE_C)
    mk = os.path.join(kdir, "arch/arm64/lib/Makefile")
    s = open(mk).read()
    if "dali_probe" not in s:
        s += "\nobj-y\t\t+= dali_probe.o\n"
        open(mk, "w").write(s)
    print("  added dali_probe.c + Makefile")


if __name__ == "__main__":
    add_file(KDIR)
    patch_delay(KDIR)
    patch_main(KDIR)
    print("dalilog patched")
