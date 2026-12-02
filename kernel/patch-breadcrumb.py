#!/usr/bin/env python3
"""在 head.S 的 primary_entry 开头插入面包屑：把一段 ASCII 写进 ramoops 的
console 区（persistent_ram 格式），这样即使内核在极早期死掉，重启回 Android
后仍能从 /sys/fs/pstore/console-ramoops-0 读出来。

ramoops 布局（本机 Android 实测参数）：
  mem_address = 0xaec00000, mem_size = 0x410000,
  record_size = 0x1000, console_size = 0x200000,
  pmsg_size = 0x200000, ftrace_size = 0x1000
  => dump zones 占 0x410000-0x200000-0x200000-0x1000 = 0xF000（15 个 4K）
  => console 区从 0x aec0f000 开始
"""
import os
import sys

ANCHOR = "SYM_CODE_START(primary_entry)\n"

ASM = r"""SYM_CODE_START(primary_entry)
	/* DALI breadcrumb: 写调试串到 ramoops console 区（MMU 关闭，直写物理内存） */
	movz	w9, #0xaec0, lsl #16
	add	w9, w9, #0xf000
	movz	w10, #0x4244
	movk	w10, #0x4347, lsl #16
	str	w10, [x9]			// persistent_ram_buffer.sig = 'DBGC'
	str	wzr, [x9, #4]			// start = 0
	adrp	x11, .Ldali_msg
	add	x11, x11, :lo12:.Ldali_msg
	adrp	x12, .Ldali_msg_end
	add	x12, x12, :lo12:.Ldali_msg_end
	sub	x12, x12, x11
	str	w12, [x9, #8]			// size = 消息长度
	add	x9, x9, #12
	mov	x13, #0
.Ldali_loop:
	cmp	x13, x12
	b.hs	.Ldali_done
	ldrb	w14, [x11, x13]
	strb	w14, [x9, x13]
	add	x13, x13, #1
	b	.Ldali_loop
.Ldali_done:

	.pushsection .rodata, "a"
.Ldali_msg:
	.ascii	"DALI: head.S entry reached; LK jump OK\n"
.Ldali_msg_end:
	.popsection
"""


def main():
    root = sys.argv[1] if len(sys.argv) > 1 else "."
    path = os.path.join(root, "arch/arm64/kernel/head.S")
    s = open(path).read()
    if "DALI breadcrumb" in s:
        print("already patched")
        return
    if ANCHOR not in s:
        print("anchor not found in", path, file=sys.stderr)
        sys.exit(1)
    s = s.replace(ANCHOR, ASM, 1)
    open(path, "w").write(s)
    print("patched", path)


if __name__ == "__main__":
    main()
