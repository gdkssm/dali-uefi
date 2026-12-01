#!/usr/bin/env python3
"""把自编内核塞进原厂 boot.img（保留 AVB 结构）。

用法: mkboot.py <stock_boot.img> <Image.lz4> <out.img>

说明（踩过的坑，别删）:
  stock boot 分区布局 = header(4096) + kernel + 填零 + hashtree + vbmeta
                        + 分区末尾 64B 的 `AVBf` footer
  kernel 一旦超过 hashtree 起点（dali 上约 17.3MB），就会盖掉 vbmeta，
  LK 解析失败后直接不启动内核 —— 表现为卡 logo 且没有任何 kernel 日志
  （ramoops 里只有上一次正常启动的旧内容）。
  因此这里把 vbmeta 原样搬到新内核末尾对齐处，并同步改 footer 里的
  vbmeta_offset / original_image_size。签名不动，所以在 orange 状态下
  只会有 hash 不匹配的警告，仍然能启动。
"""
import hashlib
import struct
import sys

PAGE = 4096


def main():
    if len(sys.argv) not in (4, 5):
        sys.exit(__doc__)
    stock, kern, out = sys.argv[1:4]
    rd = open(sys.argv[4], 'rb').read() if len(sys.argv) == 5 else b''

    b = bytearray(open(stock, 'rb').read())
    k = open(kern, 'rb').read()
    assert b[:8] == b'ANDROID!', '不是 Android boot image'
    ks_old = struct.unpack_from('<I', b, 8)[0]

    footer = bytes(b[-64:])
    has_avb = footer[:4] == b'AVBf'
    if has_avb:
        _vmaj, _vmin = struct.unpack('>II', footer[4:12])
        _ois, voff, vsz = struct.unpack('>QQQ', footer[12:36])
        assert voff + vsz <= len(b) - 64, 'vbmeta 越界'
        vbmeta = bytes(b[voff:voff + vsz])

        new_end = PAGE + len(k)
        new_voff = (new_end + PAGE - 1) // PAGE * PAGE
        assert new_voff + vsz < len(b) - 64, '搬到新位置后越界'
        if new_voff != voff:
            print('!! 内核超出原 vbmeta 位置，vbmeta 被搬走:',
                  hex(voff), '->', hex(new_voff),
                  '(LK 可能判 invalid boot image header)')

    if has_avb and PAGE + len(k) + len(rd) <= voff:
        # 内核+ramdisk 塞得下（不碰 vbmeta），布局与原厂一致
        b[PAGE:PAGE + len(k)] = k
        b[PAGE + len(k):PAGE + len(k) + len(rd)] = rd
        used = PAGE + len(k) + len(rd)
        end_old = max(used, PAGE + ks_old)
        b[used:end_old] = b'\x00' * (end_old - used)
        struct.pack_into('<I', b, 8, len(k))
        struct.pack_into('<I', b, 12, len(rd))
        print('OK 内核 %d + ramdisk %d (0x%x) < vbmeta 0x%x，vbmeta 原位不动'
              % (len(k), len(rd), used, voff))
        open(out, 'wb').write(b)
        print('sha256', hashlib.sha256(bytes(b)).hexdigest(), 'size', len(b))
        return

    # 内核会盖住旧 vbmeta / hashtree 区，先清掉旧 vbmeta 再写内核
    if has_avb:
        b[voff:voff + vsz] = b'\x00' * vsz

    # 写内核 + 清掉旧内核尾部残留
    b[PAGE:PAGE + len(k)] = k
    if len(k) < ks_old:
        b[PAGE + len(k):PAGE + ks_old] = b'\x00' * (ks_old - len(k))
    struct.pack_into('<I', b, 8, len(k))

    if has_avb:
        b[new_voff:new_voff + vsz] = vbmeta       # 原样搬走（签名仍有效）
        nf = bytearray(footer)
        struct.pack_into('>Q', nf, 12, new_voff)  # original_image_size
        struct.pack_into('>Q', nf, 20, new_voff)  # vbmeta_offset
        b[-64:] = nf
        print('kernel %d end 0x%x, vbmeta 0x%x -> 0x%x (%d B)'
              % (len(k), new_end, voff, new_voff, vsz))
    else:
        print('kernel %d（无 AVB footer，跳过）' % len(k))

    open(out, 'wb').write(b)
    print('sha256', hashlib.sha256(bytes(b)).hexdigest(), 'size', len(b))


if __name__ == '__main__':
    main()
