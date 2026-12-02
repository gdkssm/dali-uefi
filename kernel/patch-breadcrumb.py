#!/usr/bin/env python3
"""在 arm64 早期启动路径插入 ramoops 面包屑。

MMU 关闭阶段：直接写物理地址 0xaec0f000（ramoops console 区）。
MMU 开启后：必须走虚拟地址，改为调用 C 侧 dali_mark()（在 setup_arch 前后），
            C 函数里直接用 ioremap 前的恒等映射 —— 太复杂，所以 MMU 之后
            统一用固定偏移映射的虚拟地址 __va(0xaec0f000)。

本脚本只在 head.S 的 primary_entry 入口（MMU 关）和 __primary_switched
（MMU 开，虚拟地址）各写一条，用不同 sig 区分。
"""
import os
import sys

ANCHOR = "SYM_CODE_START(primary_entry)\n"
ANCHOR2 = "SYM_FUNC_START_LOCAL(__primary_switched)\n"

# 虚拟地址：内核线性映射直接等于物理地址（VA_BITS=48, PAGE_OFFSET 在
# 早期恒等映射 idmap 下也覆盖），在 __primary_switched 里 MMU 已开，
# 但 MMU 之后 ramoops 区仍可经线性映射访问：__va(x) = x + PAGE_OFFSET。
ASM1 = r"""SYM_CODE_START(primary_entry)
	/* DALI mark1: MMU 关，直写 ramoops console 区 */
	movz	w9, #0xaec0, lsl #16
	add	w9, w9, #0xf000
	movz	w10, #0x3144
	movk	w10, #0x4744, lsl #16		// 'DDG1'
	str	w10, [x9]
	str	wzr, [x9, #4]
	adrp	x11, .Ldali_m1
	add	x11, x11, :lo12:.Ldali_m1
	adrp	x12, .Ldali_m1_end
	add	x12, x12, :lo12:.Ldali_m1_end
	sub	x12, x12, x11
	str	w12, [x9, #8]
	add	x9, x9, #12
	mov	x13, #0
.Ldali_l1:
	cmp	x13, x12
	b.hs	.Ldali_d1
	ldrb	w14, [x11, x13]
	strb	w14, [x9, x13]
	add	x13, x13, #1
	b	.Ldali_l1
.Ldali_d1:

	.pushsection .rodata, "a"
.Ldali_m1:
	.ascii	"DALI mark1: head.S entry (MMU off), LK jump OK\n"
.Ldali_m1_end:
	.popsection
"""

ASM2 = r"""SYM_FUNC_START_LOCAL(__primary_switched)
	/* DALI mark2: MMU 已开、内核已重定位，进入 C 之前。
	   此时必须用线性映射虚拟地址 __va(0xaec0f000)。 */
	movz	x9, #0xaec0, lsl #16
	add	x9, x9, #0xf000
	movk	x9, #0xffff, lsl #48		// PAGE_OFFSET(48bit VA) + 0xaec0f000
	movz	w10, #0x3244
	movk	w10, #0x4744, lsl #16		// 'DDG2'
	str	w10, [x9]
	str	wzr, [x9, #4]
	adrp	x11, .Ldali_m2
	add	x11, x11, :lo12:.Ldali_m2
	adrp	x12, .Ldali_m2_end
	add	x12, x12, :lo12:.Ldali_m2_end
	sub	x12, x12, x11
	str	w12, [x9, #8]
	add	x9, x9, #12
	mov	x13, #0
.Ldali_l2:
	cmp	x13, x12
	b.hs	.Ldali_d2
	ldrb	w14, [x11, x13]
	strb	w14, [x9, x13]
	add	x13, x13, #1
	b	.Ldali_l2
.Ldali_d2:

	.pushsection .rodata, "a"
.Ldali_m2:
	.ascii	"DALI mark2: __primary_switched (MMU on, relocated)\n"
.Ldali_m2_end:
	.popsection
"""


def main():
    root = sys.argv[1] if len(sys.argv) > 1 else "."
    path = os.path.join(root, "arch/arm64/kernel/head.S")
    s = open(path).read()
    if "DALI mark1" in s:
        print("already patched")
        return
    for a in (ANCHOR, ANCHOR2):
        if a not in s:
            print("anchor not found:", a.strip(), file=sys.stderr)
            sys.exit(1)
    s = s.replace(ANCHOR, ASM1, 1)
    s = s.replace(ANCHOR2, ASM2, 1)
    open(path, "w").write(s)
    print("patched", path)


if __name__ == "__main__":
    main()
