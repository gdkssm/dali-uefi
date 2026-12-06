#!/usr/bin/env python3
"""把 ramoops 的 4MB 物理区加进 init idmap（MMU 一开就能写，不用等线性映射）。

create_init_idmap() 只映射内核镜像自己（_stext.._end），所以 MMU 打开后
写 0xaec00000 会直接 translation fault —— 之前所有 post-MMU 面包屑
（DDG22/DDG23/DDML/M1BB…）写不进去，结论都不成立。

补丁点：map_range.c 里两条 map_range 之后，再加一条把
0xaec00000..0xaec40000 以 MT_NORMAL 身份映射进去。
"""
import sys

SRC = sys.argv[1] if len(sys.argv) > 1 else "arch/arm64/kernel/pi/map_range.c"
s = open(SRC).read()

if "DALI_MAPRO" in s:
    print("already patched")
    sys.exit(0)

ANCHOR = '''	map_range(&ptep, (u64)__initdata_begin, (u64)_end,
		  (phys_addr_t)__initdata_begin, data_prot, IDMAP_ROOT_LEVEL,
		  (pte_t *)pg_dir, false, 0);
'''
if ANCHOR not in s:
    print("anchor not found")
    sys.exit(1)

BODY = ANCHOR + '''
	/* DALI_MAPRO: 让 MMU 一开就能往 ramoops 写面包屑 */
	map_range(&ptep, 0xaec00000UL, 0xaf000000UL, 0xaec00000UL,
		  data_prot, IDMAP_ROOT_LEVEL, (pte_t *)pg_dir, false, 0);
'''
s = s.replace(ANCHOR, BODY, 1)
open(SRC, "w").write(s)
print("patched: ramoops in init idmap")
