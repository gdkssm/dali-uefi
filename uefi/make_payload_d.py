#!/usr/bin/env python3
"""d 系列 payload 卷构建。

和 UEFI-Dali 自带的 tools/make_payload.py 干同样的事（组一个 FAT 卷塞进 FV），
但多两件事：
  1. 允许把任意文件放进 Payloads/（内核 Image）；
  2. 卷大小可调（默认 32 MiB，装得下 26 MB 的裸 Image）。

卷结构：
  /EFI/UniXNU/unixnu.toml   UniXNU 配置（决定菜单和启动项）
  /Payloads/*.efi           可选的 EFI payload（SampleDriver / HelloPayload）
  /Payloads/Image           Linux 内核（带 EFI stub 的 PE 头才能被 LoadImage）
"""
import argparse
import os
import shutil
import subprocess
import sys
import tempfile


def run(cmd):
    p = subprocess.run(cmd, capture_output=True, text=True)
    if p.returncode != 0:
        sys.exit('FAILED: %s\n%s\n%s' % (' '.join(cmd), p.stdout.strip(), p.stderr.strip()))
    return p.stdout


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--config', required=True, help='unixnu.toml')
    ap.add_argument('--kernel', default='', help='Linux Image（可省略，纯 EFI payload 卷）')
    ap.add_argument('--efi-dir', default='', help='从该目录收集 *.efi 放进 Payloads/')
    ap.add_argument('--dtb', default='', help='设备树，放进 EFI/UniXNU/dali.dtb（配合 toml dtb="dali.dtb"）')
    ap.add_argument('--size-mib', type=int, default=32)
    ap.add_argument('--label', default='DALIUEFI')
    ap.add_argument('--output', required=True)
    a = ap.parse_args()

    stage = tempfile.mkdtemp(prefix='dpayload-')
    os.makedirs(os.path.join(stage, 'EFI', 'UniXNU'))
    os.makedirs(os.path.join(stage, 'Payloads'))
    shutil.copy(a.config, os.path.join(stage, 'EFI', 'UniXNU', 'unixnu.toml'))

    if a.efi_dir and os.path.isdir(a.efi_dir):
        for f in sorted(os.listdir(a.efi_dir)):
            if f.lower().endswith('.efi'):
                shutil.copy(os.path.join(a.efi_dir, f), os.path.join(stage, 'Payloads', f))

    if a.dtb:
        shutil.copy(a.dtb, os.path.join(stage, 'EFI', 'UniXNU', 'dali.dtb'))
        print('dtb %d bytes -> /EFI/UniXNU/dali.dtb' % os.path.getsize(a.dtb))

    if a.kernel:
        dst = os.path.join(stage, 'Payloads', 'Image')
        shutil.copy(a.kernel, dst)
        print('kernel Image %d bytes -> /Payloads/Image' % os.path.getsize(dst))

    used = 0
    for root, _, files in os.walk(stage):
        for f in files:
            used += os.path.getsize(os.path.join(root, f))
    total = a.size_mib * 1024 * 1024
    if used > total - 512 * 1024:
        sys.exit('payload 内容 %d B 塞不进 %d MiB 卷（留 512 KiB 给 FAT 元数据）' % (used, a.size_mib))

    out = os.path.abspath(a.output)
    with open(out, 'wb') as fh:
        fh.truncate(total)
    run(['mformat', '-i', out, '-v', a.label, '::'])
    run(['mcopy', '-s', '-i', out, os.path.join(stage, 'EFI'), os.path.join(stage, 'Payloads'), '::'])
    print(run(['mdir', '-/', '-i', out, '::']).strip())
    if a.kernel:
        want = os.path.getsize(os.path.join(stage, 'Payloads', 'Image'))
        back = os.path.join(stage, '.readback')
        run(['mcopy', '-i', out, '::/Payloads/Image', back])
        got = os.path.getsize(back)
        if got != want:
            sys.exit('回读校验失败：Payloads/Image %d B != %d B' % (got, want))
        print('回读 Payloads/Image 一致：%d B' % got)
    print('payload volume %s  %d MiB  used %d B' % (out, a.size_mib, used))


if __name__ == '__main__':
    main()
