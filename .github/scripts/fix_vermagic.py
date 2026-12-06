#!/usr/bin/env python3
"""Image 产物内两处等长二进制修正，都在 .rodata 里就地改写，不移动任何数据。

1) vermagic / UTS_RELEASE 去掉 Kleaf 注入的 "-maybe-dirty-"
   Kleaf 在打过 patch（工作树 dirty）的树上会把 scm 版本写成 "maybe-dirty"：
       6.6.118-android15-8-maybe-dirty-gf72a02f47f4b-abogki551678766-4k
   stock 是
       6.6.118-android15-8-gf72a02f47f4b-abogki551678766-4k
   vermagic 不一致 -> init_boot 里的 kernelsu.ko insmod -ENOEXEC -> root 丢失。
   注意不能填 NUL 截断（那样变成 "...android15-8-"），必须在字符串内部左移补齐。

2) UTS_VERSION 里的编译日期（Kleaf 强制 SOURCE_DATE_EPOCH=0 -> 1970-01-01，
   bazel sandbox 不传环境变量，所以 KBUILD_BUILD_TIMESTAMP 在 CI 里无效）
   ctime 格式定长 28 字符，等长替换即可：
       Thu Jan  1 00:00:00 UTC 1970  ->  <now>
"""
import re
import sys
import time

BAD = b"maybe-dirty-"
MARK = b"android15-8-"
CTIME_RE = re.compile(rb"[A-Z][a-z]{2} [A-Z][a-z]{2} [ 0-9]\d \d\d:\d\d:\d\d UTC \d{4}")

path = sys.argv[1]
now_ctime = sys.argv[2].encode() if len(sys.argv) > 2 else time.strftime(
    "%a %b %e %H:%M:%S UTC %Y", time.gmtime()
).encode()
if len(now_ctime) != 28:
    raise SystemExit(f"[fix_image] 时间串长度必须是 28 (ctime 格式), 实际 {len(now_ctime)}: {now_ctime!r}")

data = bytearray(open(path, "rb").read())
report = {"vermagic": 0, "ctime": 0}

# ── 1) vermagic ──
i = 0
while True:
    i = data.find(BAD, i)
    if i < 0:
        break
    if data[i - len(MARK):i] != MARK:
        raise SystemExit(f"[fix_image] {path}: 偏移 {i} 的 'maybe-dirty-' 前面不是预期 ABI 后缀，中止")
    start = data.rfind(b"\x00", max(0, i - 128), i) + 1
    end = data.find(b"\x00", i)
    if end < 0:
        raise SystemExit(f"[fix_image] {path}: 偏移 {i} 处字符串未以 NUL 结尾，中止")
    seg = bytes(data[start:end])
    if BAD not in seg:
        raise SystemExit(f"[fix_image] {path}: 偏移 {i} 处解析异常，中止")
    newseg = seg.replace(BAD, b"", 1)
    data[start:end] = newseg + b"\x00" * (len(seg) - len(newseg))
    print(f"[fix_image] vermagic: {seg.decode('latin1')} -> {newseg.decode('latin1')}")
    report["vermagic"] += 1
    i = end

# ── 2) UTS_VERSION 时间 ──
for m in list(CTIME_RE.finditer(bytes(data))):
    old = m.group(0)
    if old == now_ctime:
        continue
    data[m.start():m.end()] = now_ctime
    print(f"[fix_image] UTS_VERSION 时间: {old.decode()} -> {now_ctime.decode()}")
    report["ctime"] += 1

open(path, "wb").write(bytes(data))
print(f"[fix_image] {path}: vermagic {report['vermagic']} 处, 时间 {report['ctime']} 处")
