#!/usr/bin/env python3
"""Boot a dali arm64 Image under qemu-system-aarch64 (virt machine, TCG)
for offline early-boot debugging (no device, no flashing).

Usage:
  python3 kernel/qemu_earlyboot_debug.py <Image> [-dtb x.dtb] [--zip build.zip]
                                         [--outdir /tmp/qemu] [--seconds 25]

What it does:
  1. Copies <Image> to <outdir>/Image_nofb and patches the fbtext marker helper
     `dali_fb_digit`: the 7 `str w16,[x9],#4` stores (bytes 30 45 00 b8) are
     replaced by NOPs.  The framebuffer at 0xFC990000 is not RAM on the QEMU
     virt machine, so the very first marker write would otherwise take a Data
     Abort (and the kernel would die before doing anything useful).  With the
     writes nop'ed the marker *code paths* still run, the control flow is
     identical, and we get a clean trace.
  2. Runs qemu-system-aarch64 -M virt -cpu max -m 2G -smp 1 with
     -d int,guest_errors,in_asm and prints where execution ends up.

Note: KVM is deliberately not used - it needs /dev/kvm (SELinux blocks the
app sandbox) and native guest execution gives no per-instruction / exception
trace.  TCG reaches the C code in under a second, so speed is not a concern.
"""
import argparse
import os
import shutil
import struct
import subprocess
import sys
import time
import zipfile

HELPER_PROLOGUE = bytes.fromhex('8c100010ed0080d24d7d0d9b')  # adr x12,font; mov x13,#7; mul
FB_STORES = (bytes.fromhex('304500b8'),   # str w16,[x9],#4   (helper)
             bytes.fromhex('b04500b8'))   # str w16,[x13],#4  (bare block)
NOP = bytes.fromhex('1f2003d5')


def patch_image(src, dst):
    d = bytearray(open(src, 'rb').read())
    off = d.find(HELPER_PROLOGUE)
    if off < 0:
        off, end = 0, len(d)
    else:
        end = min(len(d), off + 0x1000)
    n = 0
    for i in range(off, end - 3, 4):
        if d[i:i + 4] in FB_STORES:
            d[i:i + 4] = NOP
            n += 1
    open(dst, 'wb').write(d)
    return n, off


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('image')
    ap.add_argument('-dtb')
    ap.add_argument('--zip', help='build zip containing arch/arm64/boot/dts/mediatek/*.dtb')
    ap.add_argument('--outdir', default='/tmp/qemu')
    ap.add_argument('--seconds', type=int, default=25)
    a = ap.parse_args()

    os.makedirs(a.outdir, exist_ok=True)
    dtb = a.dtb
    if a.zip:
        with zipfile.ZipFile(a.zip) as z:
            name = [n for n in z.namelist()
                    if n.endswith('.dtb') and 'mediatek' in n]
            if not name:
                sys.exit('no mediatek dtb in zip')
            dtb = os.path.join(a.outdir, os.path.basename(name[0]))
            with open(dtb, 'wb') as f:
                f.write(z.read(name[0]))
    if not dtb or not os.path.exists(dtb):
        sys.exit('need -dtb or --zip')

    img = os.path.join(a.outdir, 'Image_nofb')
    n, off = patch_image(a.image, img)
    print('patched %d fb stores to nop (helper @ file 0x%x)' % (n, off))
    if n == 0:
        print('WARNING: no fbtext helper found, running unpatched image')

    log = os.path.join(a.outdir, 'q.log')
    con = os.path.join(a.outdir, 'console.log')
    cmd = ['qemu-system-aarch64', '-M', 'virt', '-cpu', 'max', '-m', '2G', '-smp', '1',
           '-nographic', '-kernel', img, '-dtb', dtb,
           '-append', 'console=ttyAMA0 earlycon=pl011,0x9000000',
           '-d', 'int,guest_errors,in_asm', '-D', log]
    print(' '.join(cmd))
    with open(con, 'wb') as f:
        p = subprocess.Popen(cmd, stdout=f, stderr=subprocess.STDOUT)
        t0 = time.time()
        while p.poll() is None and time.time() - t0 < a.seconds:
            time.sleep(0.5)
        if p.poll() is None:
            p.terminate()
            try:
                p.wait(5)
            except Exception:
                p.kill()
    print('log: %s (%d bytes), console: %s' % (log, os.path.getsize(log), con))
    # summarise exceptions seen
    try:
        with open(log, 'r', errors='replace') as f:
            lines = []
            for ln in f:
                if 'Taking exception' in ln:
                    lines.append(ln.strip())
                    if len(lines) >= 10:
                        break
        for ln in lines:
            print(' ', ln)
        if not lines:
            print('  no exceptions in trace')
    except FileNotFoundError:
        pass


if __name__ == '__main__':
    main()
