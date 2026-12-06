#!/usr/bin/env python3
"""地址阶梯探针（p192）：一次性判定 ramoops 里哪一段物理地址不会被 Android 覆盖。

做法：在 __primary_switch 入口（MMU 关、PC 是物理地址）用一个 8 条指令的循环，把
"LDR\\0" + 槽位号 写到 0xaec00100 起、每 0x10000 一个槽位，共 64 个槽位
（0xaec00000 ~ 0xaec3F000，全部落在 ramoops 的 0x410000 之内）。
起始偏置 +0x100，避开各 zone 的 persistent_ram 头（写坏头会让 pstore 整个注册失败）。
另外把本次构建 id 写到 0xaec3FF00（+0x00）。

读法：dump console-ramoops 后搜字节 "LDR\\0"，后面 4 字节就是槽位号；
      能读到的槽位就是本轮没被覆盖的地址段，同时也是 pstore 文件偏移与物理地址的映射证据。
"""
import os
import re
import sys

HEAD = 'arch/arm64/kernel/head.S'
s = open(HEAD).read()

if 'DALI ladder' in s:
    print('already patched')
    sys.exit(0)

_bid = int((os.environ.get('BUILD_ID') or '0')[:8] or '0', 16) & 0xFFFFFFFF
BID0 = _bid & 0xFFFF
BID1 = (_bid >> 16) & 0xFFFF

ANCHOR = r"SYM_FUNC_START_LOCAL\(__primary_switch\)\n"

BODY = '''	/* DALI ladder: 每 64KB 一个槽位，判定哪段 ramoops 不被覆盖 */
	movz	x9, #0x0100
	movk	x9, #0xaec0, lsl #16
	movz	w10, #0x4c44
	movk	w10, #0x5200, lsl #16
	mov	x11, #0
1:	str	w10, [x9]
	str	w11, [x9, #4]
	add	x9, x9, #0x10000
	add	x11, x11, #1
	cmp	x11, #64
	b.lo	1b
	movz	x9, #0xff00
	movk	x9, #0xaec3, lsl #16
	movz	w10, #0x%x
	movk	w10, #0x%x, lsl #16
	str	w10, [x9]
''' % (BID0, BID1)

s, n = re.subn(ANCHOR, lambda m: m.group(0) + BODY, s, count=1)
if n != 1:
    sys.exit('anchor not found: __primary_switch')

open(HEAD, 'w').write(s)
print('ladder patched (bid 0x%08x)' % _bid)
