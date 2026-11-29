#!/usr/bin/env python3
"""把 expdb 指定区间内的可读字符串按顺序打印出来（还原 LK 启动日志）。"""
import re
import sys

path, start, end = sys.argv[1], int(sys.argv[2], 16), int(sys.argv[3], 16)
data = open(path, 'rb').read()[start:end]
for m in re.finditer(rb'[\x20-\x7e]{4,}', data):
    print('%07x  %s' % (start + m.start(), m.group().decode('latin-1')[:150]))
