#!/usr/bin/env python3
"""按 write_expdb_blackbox end 切分 expdb 记录并打印关键行。"""
import re
import sys

KEYS = ('kernel_sz', 'decompress kernel', 'invalid boot image', 'boot image header',
        'vendor_boot image', 'init_boot image', 'avb_ret', 'logo_index',
        'ERROR:', 'DALI', 'jump', 'Ready to boot')

path = sys.argv[1]
d = open(path, 'rb').read()
ends = [m.start() for m in re.finditer(rb'write_expdb_blackbox end', d)]
print('records:', len(ends))
for n in range(len(ends)):
    a = d[(ends[n - 1] if n else 0):ends[n] + 40]
    lines = [m.group().decode('latin-1') for m in re.finditer(rb'[ -~]{6,}', a)]
    hits = [l for l in lines if any(k in l for k in KEYS)]
    print()
    print('== record %d (%d lines) ==' % (n + 1, len(lines)))
    for l in hits[:12]:
        print('  ', l[:150])
