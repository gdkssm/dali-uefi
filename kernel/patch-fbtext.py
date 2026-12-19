#!/usr/bin/env python3
"""fbtext：早期阶梯数字打点 → MMU 关时直写 GOP 帧缓冲 0xFC990000。

与 fbmark 同样的锚点，但不画色块，改画大号十进制数字（5x7 点阵，每像素放大 24x）：
步骤 n 在屏幕左上 y=16 处、x=16+(n-1)*160 画数字 n。
数到几就是走到第几步：
  1 primary_entry 入口
  2 __pi_create_init_idmap 之后
  3 init_kernel_el 之后
  4 __primary_switch 入口
  5 __cpu_setup 入口
  6 __cpu_setup 尾部（mov_q x0, INIT_SCTLR_EL1_MMU_ON 之后，开 MMU 前最后一步）

寄存器只动 x9-x16（x0..x8、x19..x29 不碰，与 fbmark 一致）。
帧缓冲：1280x2772, stride 0x1400, a8r8g8b8，白色。
"""
import re
import sys

FB = 0xFC990000
STRIDE = 0x1400
SCALE = 24
TOP = 16
LEFT = 16
STEPX = 160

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
    "\tmov\tx16, #-1\n"
    + ROW_BLOCK * 7 +
    "\tret\n"
    "dali_fb_font_d:\n"
    + "".join("\t.byte " + ",".join("0x%02X" % b for b in FONT[i * 7:(i + 1) * 7]) + "\n" for i in range(10))
)


def marker(step):
    x = LEFT + (step - 1) * STEPX
    addr = FB + TOP * STRIDE + x * 4
    return (
        "\t/* DALI FBTEXT step %(n)d */\n"
        "\tmovz\tx9, #%(a0)d\n"
        "\tmovk\tx9, #%(a1)d, lsl #16\n"
        "\tmovk\tx9, #%(a2)d, lsl #32\n"
        "\tmov\tw10, #%(n)d\n"
        "\tbl\tdali_fb_digit\n"
    ) % {
        'n': step,
        'a0': addr & 0xFFFF,
        'a1': (addr >> 16) & 0xFFFF,
        'a2': (addr >> 32) & 0xFFFF,
    }


def patch(path, anchors):
    s = open(path).read()
    if 'DALI FBTEXT' in s:
        print('%s already patched' % path)
        return s
    for pat, step in anchors:
        m = re.search(pat, s, re.M)
        if not m:
            sys.exit('anchor not found in %s: %s' % (path, pat))
        s = s[: m.end()] + marker(step) + s[m.end():]
    open(path, 'w').write(s)
    print('%s patched: %s' % (path, '/'.join('F%d' % x for _, x in anchors)))
    return s


patch('arch/arm64/kernel/head.S', [
    (r"SYM_CODE_START\(primary_entry\)\n", 1),
    (r"^[ \t]*bl[ \t]+__pi_create_init_idmap\n", 2),
    (r"^[ \t]*bl[ \t]+init_kernel_el[^\n]*\n", 3),
    (r"SYM_FUNC_START_LOCAL\(__primary_switch\)\n", 4),
])

patch('arch/arm64/mm/proc.S', [
    (r"SYM_FUNC_START\(__cpu_setup\)\n", 5),
    (r"^[ \t]*mov_q[ \t]+x0, INIT_SCTLR_EL1_MMU_ON\n", 6),
])

# 公共绘制例程 + 字模追加到 head.S 末尾（只加一次）
s = open('arch/arm64/kernel/head.S').read()
if 'DALI FBTEXT helper' not in s:
    s = s + ROUTINE
    open('arch/arm64/kernel/head.S', 'w').write(s)
    print('helper appended to head.S')
