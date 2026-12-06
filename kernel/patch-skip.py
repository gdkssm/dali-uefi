#!/usr/bin/env python3
"""按 TUNE 变量跳过 __primary_switched 里的某一个早期调用（p193 系列）。

可选值（env TUNE）：
  skip_finalise   —— 把 `bl finalise_el2` 换成 nop
  skip_bootmode   —— 把 `bl set_cpu_boot_mode_flag` 换成 nop
  skip_inittask   —— 把开头的 `init_cpu_task x4, x5, x6` 换成 nop
  skip_all3       —— 上面三个全跳过

目的：这三个是 `__primary_switched` 里最先执行、且都在设 VBAR 之前的调用；
      逐个跳过，看内核能否走到 `start_kernel`（由 `DDML` 标记判定）。
"""
import os
import re
import sys

HEAD = 'arch/arm64/kernel/head.S'
tune = (os.environ.get('TUNE') or '').strip()
if tune not in ('skip_finalise', 'skip_bootmode', 'skip_inittask', 'skip_all3'):
    print('tune=%r: nothing to do' % tune)
    sys.exit(0)

s = open(HEAD).read()
if 'DALI skip' in s:
    print('already patched')
    sys.exit(0)


def nop_out(pattern, text, tag):
    global s
    s2, n = re.subn(pattern, '\t/* DALI skip %s */\n\tnop\n' % tag, s, count=1)
    if n != 1:
        sys.exit('anchor not found: %s' % pattern)
    s = s2


if tune in ('skip_finalise', 'skip_all3'):
    nop_out(r'[ \t]*bl[ \t]+finalise_el2\n', s, 'finalise_el2')
if tune in ('skip_bootmode', 'skip_all3'):
    nop_out(r'[ \t]*bl[ \t]+set_cpu_boot_mode_flag\n', s, 'set_cpu_boot_mode_flag')
if tune in ('skip_inittask', 'skip_all3'):
    nop_out(r'[ \t]*init_cpu_task[ \t]+x4, x5, x6\n', s, 'init_cpu_task')

open(HEAD, 'w').write(s)
print('skip patched: %s' % tune)
