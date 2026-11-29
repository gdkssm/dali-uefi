#!/usr/bin/env python3
"""在 expdb / boot_para 里扫描关键字，定位 LK 的启动失败记录。"""
import re
import sys

KEYS = ('fail', 'FAIL', 'error', 'Error', 'verify', 'VERIFY', 'signature',
        'avb', 'AVB', 'image', 'Image', 'kernel', 'checksum', 'boot',
        'fastboot', 'aboot', 'load', 'reject', 'denied')


def runs(data, minlen=6):
    return [(m.start(), m.group().decode('latin-1'))
            for m in re.finditer(rb'[\x20-\x7e]{%d,}' % minlen, data)]


def main():
    path = sys.argv[1]
    data = open(path, 'rb').read()
    hits = [(o, s) for o, s in runs(data) if any(k in s for k in KEYS)]
    print('%s: %d bytes, %d printable runs, %d hits' % (path, len(data), len(runs(data)), len(hits)))
    for o, s in hits[-60:]:
        print('  0x%08x  %s' % (o, s[:110]))


if __name__ == '__main__':
    main()
