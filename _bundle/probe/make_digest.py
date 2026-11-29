#!/usr/bin/env python3
"""把 expdb 原始镜像压成可读的日志摘要（只保留关键行 + 记录统计）。"""
import os
import re
import sys

KEYS = [b'kernel_sz=', b'decompress kernel image', b'decompress_kernel takes',
        b'No magic number', b'Trigger SYSTEM_RESET2', b'Ready to boot linux',
        b'HALT: action', b'panic', b'[AVB]', b'avb_slot_verify', b'boot_linux_from_storage',
        b'boot_linux_fdt', b'boot_reason =', b'boot_ctrl magic number is match']


def digest(path, out):
    d = open(path, 'rb').read()
    lines = []
    lines.append('# %s  (%d bytes)' % (os.path.basename(path), len(d)))
    lines.append('# decompress=%d  panic=%d  reset2=%d  ready=%d' % (
        d.count(b'decompress kernel image'),
        d.count(b'No magic number of compression'),
        d.count(b'Trigger SYSTEM_RESET2'),
        d.count(b'Ready to boot linux')))
    lines.append('')
    seen = 0
    for m in re.finditer(rb'[\x20-\x7e]{5,}', d):
        s = m.group()
        if any(k in s for k in KEYS):
            lines.append('%08x  %s' % (m.start(), s.decode('latin-1')[:140]))
            seen += 1
            if seen > 1500:
                lines.append('... (truncated)')
                break
    open(out, 'w', encoding='utf-8').write('\n'.join(lines) + '\n')
    return seen


if __name__ == '__main__':
    src_dir, out_dir = sys.argv[1], sys.argv[2]
    os.makedirs(out_dir, exist_ok=True)
    for name in ('expdb_after_gzip.img', 'expdb_stock.img'):
        p = os.path.join(src_dir, name)
        if os.path.exists(p):
            n = digest(p, os.path.join(out_dir, name.replace('.img', '_digest.txt')))
            print('%s -> %d lines' % (name, n))
