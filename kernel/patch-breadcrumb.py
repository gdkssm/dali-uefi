#!/usr/bin/env python3
"""在内核启动的几个关键点往 LK 留下的活动 framebuffer 里画白色方块。

用来在没有 UART 的前提下判断内核死在哪一步：
  方块 0：刚进入内核入口（head.S，MMU 关）
  方块 1：即将打开 MMU（head.S，MMU 关）
  方块 2：paging_init() 之后（线性映射已建好）
  方块 3：mm_init() 之后
屏幕左上角出现几个方块，就说明跑到了第几步。
"""
import sys

FB = '0xfc990000'
STRIDE = 1280

HELPER = '''
/* dali 面包屑：往 LK 留下的活动 framebuffer 左上角画一个方块 */
void __init dali_mark(unsigned int n)
{
	volatile u32 *fb = (volatile u32 *)(__va(%sULL) + (unsigned long)n * 56 * 4);
	unsigned int x, y;

	if (n > 20)
		return;
	for (y = 0; y < 48; y++)
		for (x = 0; x < 48; x++)
			fb[y * %d + x] = 0xffffffff;
}
''' % (FB, STRIDE)


def patch(path, pairs):
    s = open(path).read()
    for old, new in pairs:
        if old not in s:
            sys.exit('FAILED: pattern not found in %s:\n%s' % (path, old))
        s = s.replace(old, new, 1)
    open(path, 'w').write(s)
    print('patched', path)


def asm_mark(n):
    """MMU 关着时直接用物理地址写（x 偏移 = n*56 像素）。"""
    return (
        '\tmovz\tw9, #0xfc99, lsl #16\n'
        '\tmov\tw10, #0xffff\n'
        '\tmovk\tw10, #0xffff, lsl #16\n'
        '\tstr\tw10, [x9, #%d]\n' % (n * 56 * 4)
    )


# 0) head.S：入口 + 开 MMU 前
patch('arch/arm64/kernel/head.S', [
    ('SYM_CODE_START(primary_entry)\n',
     'SYM_CODE_START(primary_entry)\n' + asm_mark(0)),
    ('SYM_FUNC_START_LOCAL(__primary_switch)\n',
     'SYM_FUNC_START_LOCAL(__primary_switch)\n' + asm_mark(1)),
])

# 1) setup.c：paging_init 之后（此时线性映射可用）
patch('arch/arm64/kernel/setup.c', [
    ('void __init __no_sanitize_address setup_arch(char **cmdline_p)\n{',
     HELPER + 'void __init __no_sanitize_address setup_arch(char **cmdline_p)\n{'),
    ('\tpaging_init();', '\tpaging_init();\n\tdali_mark(2);'),
])

# 2) main.c：mm_init 之后
patch('init/main.c', [
    ('\tmm_core_init();',
     '\t{ extern void dali_mark(unsigned int); dali_mark(3); }\n\tmm_core_init();'),
])

print('breadcrumb ready, marks 0..3')
