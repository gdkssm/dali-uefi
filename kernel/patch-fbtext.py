#!/usr/bin/env python3
"""fbtext：早期阶梯数字打点（替代色块）。

统一编号 1..9，白色大号数字（5x7 点阵 x24 倍），每个数字画两份：
  y=16（帧缓冲顶部）和 y=2500（底部），防止位置/裁切误判。

stub 侧（C，MMU 开、缓存开，写后 dc cvac 刷到 PoC）：
  1  efi_pe_entry 入口（抓到 GOP fb 地址后立刻画）
  2  efi_exit_boot_services() 返回后（allocate_new_fdt_and_exit_boot 内）
  3  efi_boot_kernel 里 efi_enter_kernel() 调用前（ExBS + svam 都过了）
内核侧（asm，MMU 关，直写）：
  4  primary_entry 入口
  5  bl __pi_create_init_idmap 之后
  6  bl init_kernel_el 之后
  7  __primary_switch 入口
  8  __cpu_setup 入口
  9  __cpu_setup 尾部（mov_q x0, INIT_SCTLR_EL1_MMU_ON 之后）

帧缓冲：0xFC990000, 1280x2772, stride 0x1400, a8r8g8b8，白色。
内核 asm 例程只动 x9-x16，不碰 x0..x8、x19..x29。
"""
import re
import sys

FB = 0xFC990000
STRIDE = 0x1400
SCALE = 24
TOP = 16
TOP2 = 2500
LEFT = 8
STEPX = 138
STEP_OFFSET = 3  # 内核步骤 n → 数字 n+3

FONT = [
    0x0E, 0x11, 0x13, 0x15, 0x19, 0x11, 0x0E,  # 0
    0x04, 0x0C, 0x04, 0x04, 0x04, 0x04, 0x0E,  # 1
    0x0E, 0x11, 0x01, 0x02, 0x04, 0x08, 0x1F,  # 2
    0x1F, 0x02, 0x04, 0x02, 0x01, 0x11, 0x0E,  # 3
    0x02, 0x06, 0x0A, 0x12, 0x1F, 0x02, 0x02,  # 4
    0x1F, 0x10, 0x1E, 0x01, 0x01, 0x11, 0x0E,  # 5
    0x06, 0x08, 0x10, 0x1E, 0x11, 0x11, 0x0E,  # 6
    0x1F, 0x01, 0x02, 0x04, 0x08, 0x08, 0x08,  # 7
    0x0E, 0x11, 0x11, 0x0E, 0x11, 0x11, 0x0E,  # 8
    0x0E, 0x11, 0x11, 0x0F, 0x01, 0x02, 0x0C,  # 9
]

ROW_BLOCK = """
	ldrb	w10, [x12], #1
	mov	x14, #%(sc)d
30:	mov	x11, #0x10
	mov	x9, x13
31:	tst	w10, w11
	b.eq	33f
	mov	x15, #%(sc)d
32:	str	w16, [x9], #4
	subs	x15, x15, #1
	b.ne	32b
	b	34f
33:	add	x9, x9, #%(sc4)d
34:	lsr	x11, x11, #1
	cbnz	x11, 31b
	mov	x11, #%(stride)d
	add	x13, x13, x11
	subs	x14, x14, #1
	b.ne	30b
""" % {'sc': SCALE, 'sc4': SCALE * 4, 'stride': STRIDE}

ROUTINE = (
    "\n\t.text\n"
    "// DALI FBTEXT helper\n"
    "\t.globl\tdali_fb_digit\n"
    "dali_fb_digit:\n"
    "\tadr\tx12, dali_fb_font_d\n"
    "\tmov\tx13, #7\n"
    "\tmul\tx13, x10, x13\n"
    "\tadd\tx12, x12, x13\n"
    "\tmov\tx13, x9\n"
    + ROW_BLOCK * 7 +
    "%(helper_probe)s"
    "\tret\n"
    "dali_fb_font_d:\n"
    + "".join("\t.byte " + ",".join("0x%02X" % b for b in FONT[i * 7:(i + 1) * 7]) + "\n" for i in range(10))
)


def draw_asm(digit, x, y, color):
    """kernel-side tiny draw block (uses x9,x10,w16,x12-x15; caller LR in x17 untouched)."""
    addr = FB + y * STRIDE + x * 4
    return (
        "\tmovz\tw16, #%d\n"
        "\tmovk\tw16, #%d, lsl #16\n"
        "\tmovz\tx9, #%d\n"
        "\tmovk\tx9, #%d, lsl #16\n"
        "\tmovk\tx9, #%d, lsl #32\n"
        "\tmov\tw10, #%d\n"
        "\tbl\tdali_fb_digit\n"
    ) % (color & 0xFFFF, (color >> 16) & 0xFFFF,
         addr & 0xFFFF, (addr >> 16) & 0xFFFF, (addr >> 32) & 0xFFFF, digit)


def bare_block(x, y, color, size=24):
    """纯内联色块（不调用任何函数）：只证「这几条指令真的执行到了」。
    用 w16/x9/x10/x11/x13/x14，不碰 x17（调用者 LR）。"""
    addr = FB + y * STRIDE + x * 4
    return (
        "\t/* DALI FBTEXT bare block (%d,%d) */\n"
        "\tmovz\tw16, #%d\n"
        "\tmovk\tw16, #%d, lsl #16\n"
        "\tmovz\tx9, #%d\n"
        "\tmovk\tx9, #%d, lsl #16\n"
        "\tmovk\tx9, #%d, lsl #32\n"
        "\tmov\tx11, #%d\n"
        "\tmov\tx10, #%d\n"
        "71:\tmov\tx13, x9\n"
        "\tmov\tx14, #%d\n"
        "72:\tstr\tw16, [x13]\n"
        "\tadd\tx13, x13, #4\n"
        "\tsubs\tx14, x14, #1\n"
        "\tb.ne\t72b\n"
        "\tadd\tx9, x9, x10\n"
        "\tsubs\tx11, x11, #1\n"
        "\tb.ne\t71b\n"
    ) % (x, y, color & 0xFFFF, (color >> 16) & 0xFFFF,
         addr & 0xFFFF, (addr >> 16) & 0xFFFF, (addr >> 32) & 0xFFFF,
         size, STRIDE, size)


# k73: helper 在 ret 前画白块 (500,2300)，证明 helper 走到最后（避开数字/橙7）
ROUTINE = ROUTINE % {'helper_probe': bare_block(500, 2300, 0xFFFFFFFF)}


def marker(step=None, digit=None, ys=(TOP, TOP2), color=-1, x=None,
           label=None, tail=None, pre=None):
    if digit is None:
        digit = step + STEP_OFFSET
    if x is None:
        x = LEFT + (digit - 1) * STEPX
    code = (pre or "") + "\t/* DALI FBTEXT step %s (digit %d) */\n" % (step, digit)
    if label:
        code = "\t.globl\t%s\n%s:\n" % (label, label) + code
    # bl dali_fb_digit clobbers x30: save caller LR in x17 (scratch in early asm)
    # so __cpu_setup's `ret` still returns to primary_entry.
    code += "\tmov\tx17, x30\n"
    # 颜色：ARGB8888，-1 = 0xFFFFFFFF 白；x16 由 helper 保留
    if color == -1:
        code += "\tmov\tx16, #-1\n"
    else:
        code += "\tmovz\tw16, #%d\n" % (color & 0xFFFF)
        if (color >> 16) & 0xFFFF:
            code += "\tmovk\tw16, #%d, lsl #16\n" % ((color >> 16) & 0xFFFF)
    for y in ys:
        addr = FB + y * STRIDE + x * 4
        code += (
            "\tmovz\tx9, #%(a0)d\n"
            "\tmovk\tx9, #%(a1)d, lsl #16\n"
            "\tmovk\tx9, #%(a2)d, lsl #32\n"
            "\tmov\tw10, #%(n)d\n"
            "\tbl\tdali_fb_digit\n"
        ) % {
            'n': digit,
            'a0': addr & 0xFFFF,
            'a1': (addr >> 16) & 0xFFFF,
            'a2': (addr >> 32) & 0xFFFF,
        }
    code += tail if tail is not None else "\tmov\tx30, x17\n"
    return code


VBAR_INSTALL = (
    "\t/* DALI FBTEXT k70: exception capture (row y=1600/2500 x=8) */\n"
    "\tadrp\tx17, minis_exc_vectors\n"
    "\tadd\tx17, x17, :lo12:minis_exc_vectors\n"
    "\tmrs\tx16, CurrentEL\n"
    "\tlsr\tx16, x16, #2\n"
    "\tcmp\tx16, #2\n"
    "\tb.lo\t38f\n"
    "\tmsr\tvbar_el2, x17\n"
    "38:\tmsr\tvbar_el1, x17\n"
    "\tisb\n"
)

def exc_block():
    # vector table (2KB aligned, 16 entries x 128B):
    # slot group g=slot//4: 0=EL1t(SP0) 1=EL1h(SPx) 2=lower-EL AArch64 3=lower-EL AArch32 -> digit g+1
    # exception type t=slot%4: sync=red irq=green fiq=blue serror=yellow
    cols = (0xFFFF0000, 0xFF00FF00, 0xFF0000FF, 0xFFFFFF00)
    c = "\n\t.text\n\t.balign 2048\n\t.globl\tminis_exc_vectors\nminis_exc_vectors:\n"
    for i in range(16):
        if i:
            c += "\t.balign 128\n"
        c += "\tb\tminis_exc_%d\n" % i
    for i in range(16):
        g, t = i // 4, i % 4
        c += "\t/* exc slot %d (group %d type %d) */\nminis_exc_%d:\n" % (i, g, t, i)
        c += bare_block(800, 1600, cols[t])  # 纯内联色块，不依赖 bl
        c += draw_asm(g + 1, LEFT, 1600, cols[t])
        c += draw_asm(g + 1, LEFT, 2500, cols[t])
        c += "99:\tb\t99b\n"
    return c

def patch_asm(path, anchors):
    s = open(path).read()
    if 'DALI FBTEXT' in s:
        print('%s already patched' % path)
        return s
    for pat, spec in anchors:
        m = re.search(pat, s, re.M)
        if not m:
            sys.exit('anchor not found in %s: %s' % (path, pat))
        if isinstance(spec, dict):
            s = s[: m.end()] + marker(**spec) + s[m.end():]
        else:
            s = s[: m.end()] + marker(step=spec) + s[m.end():]
    open(path, 'w').write(s)
    print('%s patched: %s' % (path, '/'.join(
        ('F%d' % sp) if not isinstance(sp, dict) else 'D%s' % sp.get('digit')
        for _, sp in anchors)))
    return s


# 诊断色：红 = bl __cpu_setup 返回后（位于 b __primary_switch 之前），
#         绿 = __enable_mmu 返回后（y=1900）。
head_anchors = [
    (r"SYM_CODE_START\(primary_entry\)\n", dict(step=1, pre=VBAR_INSTALL)),
    (r"^[ \t]*bl[ \t]+__pi_create_init_idmap\n", 2),
    (r"^[ \t]*bl[ \t]+init_kernel_el[^\n]*\n", 3),
    (r"SYM_FUNC_START_LOCAL\(__primary_switch\)\n", dict(step=4, digit=2, x=850)),
    (r"^[ \t]*bl[ \t]+__cpu_setup[^\n]*\n(?=[ \t]*b[ \t]+__primary_switch\b)",
     dict(step='cpu_setup_ret', digit=2, ys=(1200, 2500), color=0xFFFF0000, x=650,
          label='minis_cpu_setup_ret',
          pre=bare_block(400, 2300, 0xFF00FFFF))),
    (r"^[ \t]*adrp[ \t]+x2, __pi_init_idmap_pg_dir\n[ \t]*bl[ \t]+__enable_mmu\n",
     dict(step='enable_mmu_ret', digit=2, ys=(1900, 2500), color=0xFF00FF00, x=650)),
]
patch_asm('arch/arm64/kernel/head.S', head_anchors)

patch_asm('arch/arm64/mm/proc.S', [
    (r"SYM_FUNC_START\(__cpu_setup\)\n", dict(step=5, color=0xFFFFFF00,
        pre=bare_block(200, 2500, 0xFFFF0000))),        # k72: 裸写显示自检（红，y=2500）
    (r"^[ \t]*mov_q[ \t]+x0, INIT_SCTLR_EL1_MMU_ON\n",
     dict(step=6, digit=9, color=0xFFFF00FF,
          tail=bare_block(100, 2300, 0xFF00FF00)         # k73 A: 第2次 bl 返回后第一条（绿，y=2300 空带）
             + bare_block(200, 2300, 0xFF00FFFF)          # k73 A2: 同上（青）
             + "\tmov\tx30, x17\n"
             + bare_block(300, 2300, 0xFF0000FF)          # k73 C: mov x30,x17 之后（蓝）
             + "\tb\tminis_cpu_setup_ret\n")),
])

# 公共绘制例程 + 字模追加到 head.S 末尾（只加一次）
s = open('arch/arm64/kernel/head.S').read()
if 'DALI FBTEXT helper' not in s:
    s = s + ROUTINE + exc_block()
    open('arch/arm64/kernel/head.S', 'w').write(s)
    print('helper appended to head.S')

# ---------------- stub 侧（C） ----------------

STUB_HELPER = r'''
/* DALI FBTEXT stub helper: 直写 GOP 帧缓冲画白色大号数字 */
static unsigned long minis_fbd_base;
static unsigned long minis_fbd_stride;
static int minis_fbd_ready;
static int minis_fbd_tried;

static const unsigned char minis_fbd_font[10][7] = {
	{0x0E,0x11,0x13,0x15,0x19,0x11,0x0E},
	{0x04,0x0C,0x04,0x04,0x04,0x04,0x0E},
	{0x0E,0x11,0x01,0x02,0x04,0x08,0x1F},
	{0x1F,0x02,0x04,0x02,0x01,0x11,0x0E},
	{0x02,0x06,0x0A,0x12,0x1F,0x02,0x02},
	{0x1F,0x10,0x1E,0x01,0x01,0x11,0x0E},
	{0x06,0x08,0x10,0x1E,0x11,0x11,0x0E},
	{0x1F,0x01,0x02,0x04,0x08,0x08,0x08},
	{0x0E,0x11,0x11,0x0E,0x11,0x11,0x0E},
	{0x0E,0x11,0x11,0x0F,0x01,0x02,0x0C},
};

void minis_fbd_capture(void)
{
	efi_graphics_output_protocol_t *gop;
	efi_status_t st;

	if (minis_fbd_tried)
		return;
	minis_fbd_tried = 1;
	st = efi_bs_call(locate_protocol, &EFI_GRAPHICS_OUTPUT_PROTOCOL_GUID,
			 NULL, (void **)&gop);
	if (st != EFI_SUCCESS || !gop || !gop->mode || !gop->mode->info)
		return;
	if (!gop->mode->frame_buffer_base)
		return;
	minis_fbd_base = gop->mode->frame_buffer_base;
	minis_fbd_stride = gop->mode->info->pixels_per_scan_line * 4;
	if (!minis_fbd_stride)
		return;
	minis_fbd_ready = 1;
}

static void minis_fbd_flush(unsigned long a0, unsigned long a1)
{
	a0 &= ~63UL;
	for (; a0 < a1; a0 += 64)
		asm volatile("dc cvac, %0" : : "r"(a0) : "memory");
	asm volatile("dsb sy" ::: "memory");
}

void minis_fbd_mark(int digit)
{
	unsigned long x, y;
	int r, c, sy, sx;

	if (!minis_fbd_ready || digit < 0 || digit > 9)
		return;
	x = 8 + (unsigned long)(digit - 1) * 138;
	for (y = 16; ; y = 2500) {
		for (r = 0; r < 7; r++) {
			unsigned char bits = minis_fbd_font[digit][r];
			for (c = 0; c < 5; c++) {
				volatile u32 *p;
				if (!(bits & (0x10 >> c)))
					continue;
				p = (volatile u32 *)(minis_fbd_base + (y + r * 24) * minis_fbd_stride + (x + c * 24) * 4);
				for (sy = 0; sy < 24; sy++) {
					u32 col = (digit == 1) ? 0xff00ffff : 0xffffffff;
					for (sx = 0; sx < 24; sx++)
						p[sx] = col;
					p += minis_fbd_stride / 4;
				}
			}
		}
		minis_fbd_flush(minis_fbd_base + y * minis_fbd_stride + x * 4,
				minis_fbd_base + (y + 7 * 24) * minis_fbd_stride + (x + 5 * 24) * 4);
		if (y == 2500)
			break;
	}
	/* k68: 独立验证数字 7 本身能否显示（stub 侧画在 y=2300, x=650，橙色） */
	if (digit == 1) {
		x = 650; y = 2300;
		for (r = 0; r < 7; r++) {
			unsigned char bits = minis_fbd_font[7][r];
			for (c = 0; c < 5; c++) {
				volatile u32 *p;
				if (!(bits & (0x10 >> c)))
					continue;
				p = (volatile u32 *)(minis_fbd_base + (y + r * 24) * minis_fbd_stride + (x + c * 24) * 4);
				for (sy = 0; sy < 24; sy++) {
					for (sx = 0; sx < 24; sx++)
						p[sx] = 0xffff8000;
					p += minis_fbd_stride / 4;
				}
			}
		}
		minis_fbd_flush(minis_fbd_base + y * minis_fbd_stride + x * 4,
				minis_fbd_base + (y + 7 * 24) * minis_fbd_stride + (x + 5 * 24) * 4);
	}
}
/* k77: stub staircase — 24x24 white blocks at y=2100, x=900+30*(n-1), n=1..12
 * k82: n=13..16 on a second row y=2130, x=900+30*(n-13) */
void minis_fbd_step(int n)
{
	unsigned long x, y;
	int i, j;

	if (!minis_fbd_ready || n < 1 || n > 16)
		return;
	if (n <= 12) {
		x = 900 + (unsigned long)(n - 1) * 30;
		y = 2100;
	} else {
		x = 900 + (unsigned long)(n - 13) * 30;
		y = 2130;
	}
	for (i = 0; i < 24; i++) {
		volatile u32 *p = (volatile u32 *)(minis_fbd_base + (y + i) * minis_fbd_stride + x * 4);
		for (j = 0; j < 24; j++)
			p[j] = 0xffffffff;
	}
	minis_fbd_flush(minis_fbd_base + y * minis_fbd_stride + x * 4,
			minis_fbd_base + (y + 24) * minis_fbd_stride + x * 4);
}
/* k83: 16-hex-digit readout rows at y=2170+25*row, x=650 */
static const unsigned char minis_fbd_hexfont[16][7] = {
	{0x0E,0x11,0x13,0x15,0x19,0x11,0x0E},
	{0x04,0x0C,0x04,0x04,0x04,0x04,0x0E},
	{0x0E,0x11,0x01,0x02,0x04,0x08,0x1F},
	{0x1F,0x02,0x04,0x02,0x01,0x11,0x0E},
	{0x02,0x06,0x0A,0x12,0x1F,0x02,0x02},
	{0x1F,0x10,0x1E,0x01,0x01,0x11,0x0E},
	{0x06,0x08,0x10,0x1E,0x11,0x11,0x0E},
	{0x1F,0x01,0x02,0x04,0x08,0x08,0x08},
	{0x0E,0x11,0x11,0x0E,0x11,0x11,0x0E},
	{0x0E,0x11,0x11,0x0F,0x01,0x02,0x0C},
	{0x0E,0x11,0x11,0x1F,0x11,0x11,0x11},
	{0x1E,0x11,0x11,0x1E,0x11,0x11,0x1E},
	{0x0E,0x11,0x10,0x10,0x10,0x11,0x0E},
	{0x1E,0x11,0x11,0x11,0x11,0x11,0x1E},
	{0x1F,0x10,0x10,0x1E,0x10,0x10,0x1F},
	{0x1F,0x10,0x10,0x1E,0x10,0x10,0x10},
};

void minis_fbd_hex(int row, unsigned long v)
{
	unsigned long x = 650;
	unsigned long y = (row < 6) ? 2170 + (unsigned long)row * 25
			       : 1660 + (unsigned long)(row - 6) * 25;
	int i, r, c, sy, sx;

	if (!minis_fbd_ready || row < 0 || row > 11)
		return;
	for (sy = 0; sy < 16; sy++) {
		volatile u32 *p = (volatile u32 *)(minis_fbd_base + (y + sy) * minis_fbd_stride + x * 4);
		for (sx = 0; sx < 16 * 12; sx++)
			p[sx] = 0;
	}
	for (i = 0; i < 16; i++) {
		unsigned int d = (unsigned int)((v >> (60 - 4 * i)) & 0xF);
		unsigned long gx = x + (unsigned long)i * 12;
		for (r = 0; r < 7; r++) {
			unsigned char bits = minis_fbd_hexfont[d][r];
			for (c = 0; c < 5; c++) {
				volatile u32 *p;
				if (!(bits & (0x10 >> c)))
					continue;
				p = (volatile u32 *)(minis_fbd_base + (y + r * 2) * minis_fbd_stride + (gx + c * 2) * 4);
				for (sy = 0; sy < 2; sy++) {
					p[0] = 0xffffffff;
					p[1] = 0xffffffff;
					p += minis_fbd_stride / 4;
				}
			}
		}
	}
	minis_fbd_flush(minis_fbd_base + y * minis_fbd_stride + x * 4,
			minis_fbd_base + (y + 16) * minis_fbd_stride + (x + 16 * 12) * 4);
}

/* k86: two phases + elapsed ms, 4MB chunk draw (row3 read / row4 write / row5 ms) */
static unsigned long minis_fbd_cntpct(void)
{
	unsigned long v;
	__asm__ volatile("mrs %0, cntpct_el0" : "=r"(v));
	return v;
}
static unsigned long minis_fbd_cntfrq(void)
{
	unsigned long v;
	__asm__ volatile("mrs %0, cntfrq_el0" : "=r"(v));
	return v;
}
static void minis_fbd_ms(unsigned long p0, unsigned long frq)
{
	unsigned long d = minis_fbd_cntpct() - p0;
	minis_fbd_hex(5, frq ? (d * 1000UL) / frq : d);
}
/* k90: EL1 vector catches IRQ during copy, logs ESR/FAR/ELR/SPSR/CNTV,
 * masks IRQ in SPSR and eret to resume the copy (k89 showed idx=5 IRQ). */
extern char minis_exc_vectors[];
static unsigned long minis_old_vbar;
static void minis_exc_set_vbar(unsigned long v)
{
	__asm__ volatile("msr vbar_el1, %0" :: "r"(v));
	__asm__ volatile("isb");
}
void minis_exc_dispatch(unsigned long idx, unsigned long *frame)
{
	unsigned long esr, far, elr, spsr = frame[31], daif;
	unsigned long x, y;
	unsigned long col = (idx & 3) == 0 ? 0xFFFF0000UL :
			    (idx & 3) == 1 ? 0xFF00FF00UL :
			    (idx & 3) == 2 ? 0xFF0000FFUL : 0xFFFFFF00UL;
	__asm__ volatile("mrs %0, esr_el1" : "=r"(esr));
	__asm__ volatile("mrs %0, far_el1" : "=r"(far));
	__asm__ volatile("mrs %0, elr_el1" : "=r"(elr));
	__asm__ volatile("mrs %0, daif" : "=r"(daif));
	if (minis_fbd_ready) {
		for (y = 1550; y < 1600; y++) {
			volatile u32 *q = (volatile u32 *)(minis_fbd_base + y * minis_fbd_stride + 600 * 4);
			for (x = 0; x < 400; x++)
				q[x] = (u32)col;
		}
		minis_fbd_hex(0, idx);
		minis_fbd_hex(6, esr);
		minis_fbd_hex(7, far);
		minis_fbd_hex(8, elr);
		minis_fbd_hex(9, spsr);
		minis_fbd_hex(10, daif);
	}
	if ((idx & 3) == 1) {          /* IRQ: mask I and resume */
		frame[31] = spsr | 0x80UL;
		return;
	}
	if ((idx & 3) == 2) {          /* FIQ: mask F and resume */
		frame[31] = spsr | 0x40UL;
		return;
	}
	if ((idx & 3) == 3) {          /* SError: mask A and resume */
		frame[31] = spsr | 0x100UL;
		return;
	}
	for (;;)
		__asm__ volatile("wfi");
}
__asm__(
".text\n"
".balign 2048\n"
".globl minis_exc_vectors\n"
"minis_exc_vectors:\n"
"b minis_exc_e0\n"
".balign 128\n"
"b minis_exc_e1\n"
".balign 128\n"
"b minis_exc_e2\n"
".balign 128\n"
"b minis_exc_e3\n"
".balign 128\n"
"b minis_exc_e4\n"
".balign 128\n"
"b minis_exc_e5\n"
".balign 128\n"
"b minis_exc_e6\n"
".balign 128\n"
"b minis_exc_e7\n"
".balign 128\n"
"b minis_exc_e8\n"
".balign 128\n"
"b minis_exc_e9\n"
".balign 128\n"
"b minis_exc_e10\n"
".balign 128\n"
"b minis_exc_e11\n"
".balign 128\n"
"b minis_exc_e12\n"
".balign 128\n"
"b minis_exc_e13\n"
".balign 128\n"
"b minis_exc_e14\n"
".balign 128\n"
"b minis_exc_e15\n"
"minis_exc_e0:\n"
"sub sp, sp, #256\n"
"stp x0, x1, [sp, #0]\n"
"mov x0, #0\n"
"b minis_exc_common\n"
"minis_exc_e1:\n"
"sub sp, sp, #256\n"
"stp x0, x1, [sp, #0]\n"
"mov x0, #1\n"
"b minis_exc_common\n"
"minis_exc_e2:\n"
"sub sp, sp, #256\n"
"stp x0, x1, [sp, #0]\n"
"mov x0, #2\n"
"b minis_exc_common\n"
"minis_exc_e3:\n"
"sub sp, sp, #256\n"
"stp x0, x1, [sp, #0]\n"
"mov x0, #3\n"
"b minis_exc_common\n"
"minis_exc_e4:\n"
"sub sp, sp, #256\n"
"stp x0, x1, [sp, #0]\n"
"mov x0, #4\n"
"b minis_exc_common\n"
"minis_exc_e5:\n"
"sub sp, sp, #256\n"
"stp x0, x1, [sp, #0]\n"
"mov x0, #5\n"
"b minis_exc_common\n"
"minis_exc_e6:\n"
"sub sp, sp, #256\n"
"stp x0, x1, [sp, #0]\n"
"mov x0, #6\n"
"b minis_exc_common\n"
"minis_exc_e7:\n"
"sub sp, sp, #256\n"
"stp x0, x1, [sp, #0]\n"
"mov x0, #7\n"
"b minis_exc_common\n"
"minis_exc_e8:\n"
"sub sp, sp, #256\n"
"stp x0, x1, [sp, #0]\n"
"mov x0, #8\n"
"b minis_exc_common\n"
"minis_exc_e9:\n"
"sub sp, sp, #256\n"
"stp x0, x1, [sp, #0]\n"
"mov x0, #9\n"
"b minis_exc_common\n"
"minis_exc_e10:\n"
"sub sp, sp, #256\n"
"stp x0, x1, [sp, #0]\n"
"mov x0, #10\n"
"b minis_exc_common\n"
"minis_exc_e11:\n"
"sub sp, sp, #256\n"
"stp x0, x1, [sp, #0]\n"
"mov x0, #11\n"
"b minis_exc_common\n"
"minis_exc_e12:\n"
"sub sp, sp, #256\n"
"stp x0, x1, [sp, #0]\n"
"mov x0, #12\n"
"b minis_exc_common\n"
"minis_exc_e13:\n"
"sub sp, sp, #256\n"
"stp x0, x1, [sp, #0]\n"
"mov x0, #13\n"
"b minis_exc_common\n"
"minis_exc_e14:\n"
"sub sp, sp, #256\n"
"stp x0, x1, [sp, #0]\n"
"mov x0, #14\n"
"b minis_exc_common\n"
"minis_exc_e15:\n"
"sub sp, sp, #256\n"
"stp x0, x1, [sp, #0]\n"
"mov x0, #15\n"
"b minis_exc_common\n"
"minis_exc_common:\n"
"stp x2, x3, [sp, #16]\n"
"stp x4, x5, [sp, #32]\n"
"stp x6, x7, [sp, #48]\n"
"stp x8, x9, [sp, #64]\n"
"stp x10, x11, [sp, #80]\n"
"stp x12, x13, [sp, #96]\n"
"stp x14, x15, [sp, #112]\n"
"stp x16, x17, [sp, #128]\n"
"stp x18, x19, [sp, #144]\n"
"stp x20, x21, [sp, #160]\n"
"stp x22, x23, [sp, #176]\n"
"stp x24, x25, [sp, #192]\n"
"stp x26, x27, [sp, #208]\n"
"stp x28, x29, [sp, #224]\n"
"str x30, [sp, #240]\n"
"mrs x2, spsr_el1\n"
"str x2, [sp, #248]\n"
"mov x1, sp\n"
"bl minis_exc_dispatch\n"
"ldr x2, [sp, #248]\n"
"msr spsr_el1, x2\n"
"isb\n"
"ldp x2, x3, [sp, #16]\n"
"ldp x4, x5, [sp, #32]\n"
"ldp x6, x7, [sp, #48]\n"
"ldp x8, x9, [sp, #64]\n"
"ldp x10, x11, [sp, #80]\n"
"ldp x12, x13, [sp, #96]\n"
"ldp x14, x15, [sp, #112]\n"
"ldp x16, x17, [sp, #128]\n"
"ldp x18, x19, [sp, #144]\n"
"ldp x20, x21, [sp, #160]\n"
"ldp x22, x23, [sp, #176]\n"
"ldp x24, x25, [sp, #192]\n"
"ldp x26, x27, [sp, #208]\n"
"ldp x28, x29, [sp, #224]\n"
"ldr x30, [sp, #240]\n"
"ldp x0, x1, [sp, #0]\n"
"add sp, sp, #256\n"
"eret\n"
);

void minis_fbd_copy(void *dst, const void *src, unsigned long len)
{
	volatile u8 *d = (volatile u8 *)dst;
	const volatile u8 *s = (const volatile u8 *)src;
	unsigned long i = 0, acc = 0, frq = minis_fbd_cntfrq();
	unsigned long p0 = minis_fbd_cntpct();

	__asm__ volatile("mrs %0, vbar_el1" : "=r"(minis_old_vbar));
	minis_exc_set_vbar((unsigned long)minis_exc_vectors);
	__asm__ volatile("msr daifset, #0xf" ::: "memory");
	minis_fbd_hex(3, 0);
	minis_fbd_hex(4, 0);
	minis_fbd_ms(p0, frq);
	while (i < len) {
		unsigned long chunk = len - i, end, j, n8;
		if (i < 0x1800000UL) {
			if (chunk > 0x400000UL)
				chunk = 0x400000UL;
		} else if (chunk > 0x20000UL) {
			chunk = 0x20000UL;
		}
		end = i + chunk;
		if ((((unsigned long)s | i) & 7) == 0) {
			const volatile u64 *s8 = (const volatile u64 *)(s + i);
			n8 = chunk / 8;
			for (j = 0; j < n8; j++)
				acc += s8[j];
			i += n8 * 8;
		}
		for (; i < end; i++)
			acc += s[i];
		minis_fbd_hex(3, i);
		minis_fbd_ms(p0, frq);
	}
	i = 0;
	while (i < len) {
		unsigned long chunk = len - i, end, j, n8;
		/* k93: report destination zero-fill progress every 128 KiB. */
		if (chunk > 0x20000UL)
			chunk = 0x20000UL;
		end = i + chunk;
		if ((((unsigned long)d | i) & 7) == 0) {
			volatile u64 *d8 = (volatile u64 *)(d + i);
			n8 = chunk / 8;
			for (j = 0; j < n8; j++)
				d8[j] = 0;
			i += n8 * 8;
		}
		for (; i < end; i++)
			d[i] = 0;
		minis_fbd_hex(4, i);
		minis_fbd_ms(p0, frq);
	}
	__asm__ volatile("msr daifclr, #0xf" ::: "memory");
	minis_exc_set_vbar(minis_old_vbar);
	if (acc == 0x123456789abcdefULL)
		minis_fbd_hex(0, acc);
}
/* DALI FBTEXT stub helper end */
'''


def patch_stub(path, anchor, insert):
    s = open(path).read()
    if insert in s:
        print('%s already has insert (stub)' % path)
        return
    m = re.search(anchor, s, re.M)
    if not m:
        sys.exit('stub anchor not found in %s: %s' % (path, anchor))
    s = s[: m.end()] + insert + s[m.end():]
    open(path, 'w').write(s)
    print('stub patched: %s' % path)


esrc = 'drivers/firmware/efi/libstub/efi-stub-entry.c'
patch_stub(esrc, r"#include \"efistub\.h\"\n", STUB_HELPER)
patch_stub(esrc, r"^[ \t]*WRITE_ONCE\(efi_system_table, systab\);\n",
           "\n\tminis_fbd_capture();\n\tminis_fbd_mark(1);\n")

fsrc = 'drivers/firmware/efi/libstub/fdt.c'
patch_stub(fsrc, r"#include \"efistub\.h\"\n",
           "\nextern void minis_fbd_capture(void);\nextern void minis_fbd_mark(int digit);\nextern void minis_fbd_step(int n);\n")
patch_stub(fsrc, r"^[ \t]*efi_info\(\"Exiting boot services\.\.\.\\n\"\);\n",
           "\tminis_fbd_mark(2);\n")
patch_stub(fsrc, r"^[ \t]*status = efi_exit_boot_services\(handle, &priv, exit_boot_func\);\n",
           "\tminis_fbd_mark(3);\n")

# k77: stub staircase probes — 白块 (24x24) @ y=2100, x=900+30*(n-1)
c2src = 'drivers/firmware/efi/libstub/efi-stub.c'
patch_stub(c2src, r"#include \"efistub\.h\"\n", "\nextern void minis_fbd_step(int n);\n")
patch_stub(esrc, r"^\tstatus = efi_handle_cmdline\(image, &cmdline_ptr\);\n", "\tminis_fbd_step(1);\n")
patch_stub(esrc, r"^\tkernel_image_offset = image_addr - \(unsigned long\)image->image_base;\n", "\tminis_fbd_step(2);\n")
patch_stub(c2src, r"^\tdpy = setup_primary_display\(\);\n", "\tminis_fbd_step(3);\n")
patch_stub(c2src, r"^\tefi_load_initrd\(image, ULONG_MAX, efi_get_max_initrd_addr\(image_addr\),\n\t\t\tNULL\);\n", "\tminis_fbd_step(4);\n")
patch_stub(c2src, r"^\tinstall_memreserve_table\(\);\n", "\tminis_fbd_step(5);\n")
patch_stub(fsrc, r"^[ \t]*efi_info\(\"Exiting boot services\.\.\.\\n\"\);\n", "\tminis_fbd_step(6);\n")

# k80: staircase steps 7..12 — locate hang inside handle_kernel_image / efi_kaslr_relocate_kernel
asrc = 'drivers/firmware/efi/libstub/arm64-stub.c'
ksrc = 'drivers/firmware/efi/libstub/kaslr.c'
patch_stub(asrc, r"#include \"efistub\.h\"\n", "\nextern void minis_fbd_step(int n);\n")
patch_stub(ksrc, r"#include \"efistub\.h\"\n", "\nextern void minis_fbd_step(int n);\nextern void minis_fbd_hex(int row, unsigned long v);\nextern void minis_fbd_copy(void *dst, const void *src, unsigned long len);\n")
patch_stub(asrc, r"^[ \t]*unsigned long kernel_size, kernel_codesize, kernel_memsize;\n", "\tminis_fbd_step(7);\n")
patch_stub(asrc, r"^[ \t]*\*image_addr = \(unsigned long\)_text;\n", "\tminis_fbd_step(8);\n")
patch_stub(ksrc, r"^[ \t]*u64 min_kimg_align = efi_get_kimg_min_align\(\);\n", "\tminis_fbd_step(9);\n")
patch_stub(ksrc, r"^[ \t]*int map_offset;\n", "\tminis_fbd_step(10);\n")
patch_stub(ksrc, r"^[ \t]*status = efi_get_memory_map\(&map, false\);\n", "\tminis_fbd_step(11);\n")
patch_stub(ksrc, r"status = efi_allocate_pages_aligned\(\*reserve_size, reserve_addr,\n\s+ULONG_MAX, min_kimg_align,\n\s+EFI_LOADER_CODE\);\n", "\tminis_fbd_step(12);\n")

# k82: steps 13..16 — split memcpy / efi_icache_sync / efi_remap_image after step12
_mk = open(ksrc).read()
if 'minis_fbd_step(13)' not in _mk:
    _mk = _mk.replace("\n\tmemcpy((void *)*reserve_addr",
                      "\n\tminis_fbd_step(13);\n\tmemcpy((void *)*reserve_addr", 1)
    open(ksrc, 'w').write(_mk)
    print('stub patched: %s (step13)' % ksrc)
# k83: replace memcpy with instrumented copy; dump reserve_addr/image_addr/kernel_size
_mk = open(ksrc).read()
_old = "\tmemcpy((void *)*reserve_addr, (void *)*image_addr, kernel_size);\n"
if _old in _mk:
    _mk = _mk.replace(_old,
        "\tminis_fbd_hex(0, (unsigned long)*reserve_addr);\n"
        "\tminis_fbd_hex(1, (unsigned long)*image_addr);\n"
        "\tminis_fbd_hex(2, (unsigned long)kernel_size);\n"
        "\tminis_fbd_copy((void *)*reserve_addr, (void *)*image_addr, kernel_size);\n"
        "\tminis_fbd_step(14);\n", 1)
    open(ksrc, 'w').write(_mk)
    print('stub patched: %s (k83 hex+copy)' % ksrc)
patch_stub(ksrc, r"^\tefi_icache_sync\(\*image_addr, \*image_addr \+ kernel_codesize\);\n", "\tminis_fbd_step(15);\n")
patch_stub(ksrc, r"^\tefi_remap_image\(\*image_addr, \*reserve_size, kernel_codesize\);\n", "\tminis_fbd_step(16);\n")
