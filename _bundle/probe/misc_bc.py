#!/usr/bin/env python3
"""解析 / 修改 misc 分区里的 Android bootloader_control 结构 (ABR)。

结构 (4096 字节, misc 内偏移 0x800):
  0x00 magic "BOOT"        0x04 version
  0x08 slot_suffix[4]      0x0c nb_slot  0x0d recovery_tries
  0x0e merge_status[2]     0x10 slot_info[4] (每槽 1 字节)
  0x14 crc32_le (覆盖 0x00..0x13)

slot_metadata: bit0..3 priority, bit4..6 tries_remaining, bit7 successful_boot
"""
import struct
import sys
import zlib

MISC_OFF = 0x800
STRUCT_LEN = 4096


def decode_slot(b):
    return {'priority': b & 0x0F,
            'tries': (b >> 4) & 0x07,
            'successful': (b >> 7) & 0x01}


def encode_slot(priority, tries, successful):
    return (priority & 0x0F) | ((tries & 0x07) << 4) | ((successful & 0x01) << 7)


def parse(buf):
    s = buf[MISC_OFF:MISC_OFF + STRUCT_LEN]
    magic = s[0:4]
    version = struct.unpack_from('<I', s, 4)[0]
    suffix = s[8:12]
    nb = s[12]
    rec = s[13]
    slots = [decode_slot(s[16 + i]) for i in range(4)]
    crc_stored = struct.unpack_from('<I', s, 20)[0]
    crc_calc = zlib.crc32(bytes(s[0:20])) & 0xFFFFFFFF
    return {'magic': magic, 'version': version, 'suffix': suffix, 'nb_slot': nb,
            'recovery_tries': rec, 'slots': slots,
            'crc_stored': crc_stored, 'crc_calc': crc_calc,
            'crc_ok': crc_stored == crc_calc}


def main():
    path = sys.argv[1]
    buf = bytearray(open(path, 'rb').read())
    info = parse(buf)
    print('magic      :', info['magic'])
    print('version    : 0x%08x' % info['version'])
    print('slot_suffix:', info['suffix'])
    print('nb_slot    :', info['nb_slot'], ' recovery_tries:', info['recovery_tries'])
    for i, sl in enumerate(info['slots'][:max(2, info['nb_slot'])]):
        print('  slot %s : priority=%d tries=%d successful=%d  -> bootable=%s'
              % ('ab'[i], sl['priority'], sl['tries'], sl['successful'],
                 bool(sl['tries'] or sl['successful'])))
    print('crc        : stored=0x%08x calc=0x%08x %s'
          % (info['crc_stored'], info['crc_calc'], 'OK' if info['crc_ok'] else 'MISMATCH'))

    if len(sys.argv) > 2 and sys.argv[2] == 'force-b':
        s = bytearray(buf[MISC_OFF:MISC_OFF + STRUCT_LEN])
        s[8:12] = b'_b\x00\x00'
        s[16 + 0] = encode_slot(0, 0, 0)     # a: priority 0, 不可启动
        s[16 + 1] = encode_slot(15, 3, 0)    # b: priority 15, tries 3
        s[20:24] = b'\x00\x00\x00\x00'
        struct.pack_into('<I', s, 20, zlib.crc32(bytes(s[0:20])) & 0xFFFFFFFF)
        buf[MISC_OFF:MISC_OFF + STRUCT_LEN] = s
        out = sys.argv[3]
        open(out, 'wb').write(buf)
        print('forced slot b ->', out)
        print(parse(bytes(buf))['slots'][:2])


if __name__ == '__main__':
    main()
