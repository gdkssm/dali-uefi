#!/usr/bin/env python3
"""d13 stub 打点：在 EFI stub 的 C 流程里插 efi_printk 标记（走 gST->ConOut，
不依赖内核 console/帧缓冲映射）。屏幕上出现 MINIS K0..K5 就说明 stub 走到了那一步。

在 kernel 源码目录（src/）里执行：python3 patch-stubmark.py
幂等：已插入则跳过。
"""
import sys, os

ENTRY = 'drivers/firmware/efi/libstub/efi-stub-entry.c'
STUB = 'drivers/firmware/efi/libstub/efi-stub.c'

def mark(tag, extra=''):
    return '\tefi_err("MINIS: %s%s\\n");\n' % (tag, extra)

def ins(path, anchor, text, after=True):
    p = os.path.join(path)
    s = open(p).read()
    if 'MINIS: ' + text.split('"MINIS: ')[1].split('\\n')[0] in s:
        print('  skip (already) %s <- %s' % (os.path.basename(path), anchor.strip()[:40]))
        return
    if s.count(anchor) != 1:
        sys.exit('anchor not unique in %s: %r (%d)' % (path, anchor, s.count(anchor)))
    if after:
        s = s.replace(anchor, anchor + text, 1)
    else:
        s = s.replace(anchor, text + anchor, 1)
    open(p, 'w').write(s)
    print('  ok   %s <- %s' % (os.path.basename(path), anchor.strip()[:40]))

def main():
    # K0: 刚进 PE 入口，EFI 服务全在
    ins(ENTRY, '\tWRITE_ONCE(efi_system_table, systab);\n', mark('K0 pe_entry'))

    # K1: 进 efi_stub_common
    ins(STUB, 'efi_status_t efi_stub_common(efi_handle_t handle,\n'
              '\t\t\t     efi_loaded_image_t *image,\n'
              '\t\t\t     unsigned long image_addr,\n'
              '\t\t\t     char *cmdline_ptr)\n{\n',
        mark('K1 stub_common'))

    # K2/K3: 平台检查、primary display 之后
    ins(STUB, '\t\treturn status;\n\n\tdpy = setup_primary_display();\n',
        mark('K3 dpy ok'))
    ins(STUB, '\tstatus = check_platform_features();\n\tif (status != EFI_SUCCESS)\n\t\treturn status;\n',
        mark('K2 platform ok'))

    # K4/K5: 交给内核 / 从内核返回
    ins(STUB, '\tstatus = efi_boot_kernel(handle, image, image_addr, cmdline_ptr);\n',
        mark('K5 back from kernel'))
    ins(STUB, '\tinstall_memreserve_table();\n', mark('K4 boot_kernel'))

if __name__ == '__main__':
    main()
