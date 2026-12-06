#!/usr/bin/env python3
"""在 __primary_switch 里装一个裸异常向量（物理地址），开 MMU 之前生效。

p184 修正（2026-12-06）：
  * 向量表与 dali_fault 放进 `.idmap.text`——这段在 init idmap 里是 VA==PA，
    所以 handler 里 `msr sctlr_el1, xzr` 关掉 MMU 之后，PC 仍然等于物理地址，
    不会因为「VA 取指、MMU 已关」而二次异常挂死（p183 的 TXCP 永远写不出来就是这个原因）。
  * 记录写两份：0xaec3f900（原来）+ 0xaec1e900（console 可读区尾部之前）。

读法：TXVB 出现 = 向量装上；TXCP 出现 = 真的异常，后 32 字节 ESR/FAR/ELR/SPSR。
"""
import os
import sys

HEAD = 'arch/arm64/kernel/head.S'
ENTER = 'SYM_FUNC_START_LOCAL(__primary_switch)\n'

_bid = int((os.environ.get('BUILD_ID') or '0')[:8] or '0', 16) & 0xFFFFFFFF
BID0 = _bid & 0xFFFF
BID1 = (_bid >> 16) & 0xFFFF

ENTER_NEW = '''SYM_FUNC_START_LOCAL(__primary_switch)
	/* DALI faultvec: 装裸向量（idmap 内，VA==PA），开 MMU 后到 __primary_switched 之间可见 */
	adrp	x9, dali_vectors
	add	x9, x9, :lo12:dali_vectors
	msr	vbar_el1, x9
	isb
	movz	x10, #0x{fb:x}
	movk	x10, #0x{fh:x}, lsl #16
	movz	w11, #0x5854
	movk	w11, #0x4256, lsl #16		// "TXVB"
	str	w11, [x10]
	movz	x12, #0x{mb:x}
	movk	x12, #0x{mh:x}, lsl #16
	str	w11, [x12]			// 镜像：console 可读区尾部之前
	movz	w13, #0x{b0:x}
	movk	w13, #0x{b1:x}, lsl #16		// 构建 id
	str	w13, [x10, #0x40]
	str	w13, [x12, #0x40]
'''.format(fb=0xf100, fh=0xaec3, mb=0xe100, mh=0xaec1, b0=BID0, b1=BID1)

VECTORS = '''
	.pushsection .init.text, "ax"
	.p2align 11
SYM_CODE_START(dali_vectors)
	.rept	16
	b	dali_fault
	.space	0x7c, 0
	.endr
SYM_CODE_END(dali_vectors)

SYM_CODE_START_LOCAL(dali_fault)
	/* DALI faultvec: 保持 MMU 开，0xaec00000 起由 patch-mapramoops 恒等映射 */
	movz	x9, #0xf900
	movk	x9, #0xaec3, lsl #16
	mrs	x10, esr_el1
	str	x10, [x9]
	mrs	x11, far_el1
	str	x11, [x9, #8]
	mrs	x12, elr_el1
	str	x12, [x9, #16]
	mrs	x13, spsr_el1
	str	x13, [x9, #24]
	movz	w14, #0x5854
	movk	w14, #0x5043, lsl #16		// "TXCP"
	str	w14, [x9, #32]
	str	x30, [x9, #40]			// 调用者返回地址
	str	x0,  [x9, #48]			// 出事的指针
	str	x1,  [x9, #56]
	str	x2,  [x9, #64]
	mrs	x15, sp_el1
	str	x15, [x9, #72]
	mrs	x15, ttbr1_el1
	str	x15, [x9, #80]
	mrs	x15, sctlr_el1
	str	x15, [x9, #88]
	movz	x9, #0xe900
	movk	x9, #0xaec1, lsl #16		// 镜像 0xaec1e900
	str	x10, [x9]
	str	x11, [x9, #8]
	str	x12, [x9, #16]
	str	x13, [x9, #24]
	str	w14, [x9, #32]
	str	x30, [x9, #40]
	str	x0,  [x9, #48]
	str	x1,  [x9, #56]
	str	x2,  [x9, #64]
	str	x15, [x9, #88]
	dsb	sy
	isb
1:	wfe
	b	1b
SYM_CODE_END(dali_fault)
	.popsection
'''


SETUP_INJ = '''	/* DALI faultvec: 换裸向量（纯寄存器操作，无映射窗口也安全） */
	asm volatile("adrp x9, dali_vectors\\n\\tadd x9, x9, :lo12:dali_vectors\\n\\tmsr vbar_el1, x9\\n\\tisb" ::: "x9", "memory");
	/* DALI faultvec M23 */
	*(volatile unsigned int *)(0xaec00000UL + 0x10000UL * 23 + 0x100UL) = 0x53485317;

'''
ANCHES = ["\tif (!dali_keep_idmap) {\n", "\tcpu_uninstall_idmap();\n"]


def patch_setup(path):
    t = open(path).read()
    if 'DALI faultvec M23' in t:
        print('setup.c already patched')
        return
    for a in ANCHES:
        if a in t:
            if a is ANCHES[0]:
                t = t.replace(a, SETUP_INJ + a, 1)
            else:
                t = t.replace(a, SETUP_INJ + a, 1)
            break
    else:
        sys.exit('setup.c anchor not found')
    open(path, 'w').write(t)
    print('patched: VBAR -> dali_vectors in setup_arch (M23)')


def main():
    s = open(HEAD).read()
    if 'DALI faultvec' in s:
        print('already patched')
        return
    if ENTER not in s:
        sys.exit('anchor (__primary_switch) not found')
    s = s.replace(ENTER, ENTER_NEW, 1)
    s = s.rstrip('\n') + '\n' + VECTORS
    open(HEAD, 'w').write(s)
    print('patched: idmap vector + dali_fault (build id 0x%08x)' % _bid)
    if len(sys.argv) > 1:
        patch_setup(sys.argv[1])


if __name__ == '__main__':
    main()
