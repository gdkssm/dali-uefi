# dali (Redmi K80 Ultra / MT6991) UEFI 探针实测报告

日期：2026-11-28　执行环境：Windows PC（platform-tools 37.0.0）＋ 实机 dali
设备状态：`unlocked: yes`、`secure: no`、`anti: 1`、`slot a`、面板 `panel-o12-42-02-0a-dsc-cmd`

---

## 一、结论速览

| # | 结论 | 证据强度 |
|---|---|---|
| 1 | **`fastboot boot` 被 LK 禁用**，`Sending OKAY` 后 `Booting FAILED (remote: 'unknown command')`；`oem` 动词同样不可用 | 实测，确定 |
| 2 | **`fastboot flash` 通道正常**，`boot_a/boot_b` 均可写、回读 md5 一致 | 实测 4 次，确定 |
| 3 | **载荷必须 gzip 压缩**：裸 `Image` 与自造 LZ4 legacy 流都会让 LK `panic: No magic number of compression is found!`；gzip 版可通过并在 5 ms 内解压完成 | expdb 日志，确定 |
| 3.1 | **gzip 载荷已被 LK 解压并跳转执行**（`decompress_kernel takes 5 ms`，无 panic），随后 `wfi` 挂起到 31 s 被看门狗复位 | expdb + 周期 ~60 s，强 |
| 4 | **涂屏不可行**：面板是 DSI **command mode**（`dsc-cmd`），改主机内存不会刷新屏；`/sys/class/graphics` 不存在（纯 DRM） | 实测 + 内核 cmdline，确定 |
| 5 | **fb 实际地址是 `0xFC990000`**，旧笔记的 `0x99FC0000` 是字节序读错 | ATAG + `/proc/iomem` 双向核对，确定 |
| 6 | **~30 s 复位循环 = LK panic 后 BL31 复位**，不是看门狗 | 11/11 panic 记录 |
| 7 | 看门狗 `1c010000` 31 s 确实存在（内核日志），但**与本次循环无关**，是后续 BootShim 才会遇到的问题 | dmesg |
| 8 | `CurrentEL` 仍未取到（载荷根本没跑） | 未完成 |

---

## 二、测试矩阵

| 版本 | 载荷行为 | 目标槽 | 观测量 | 结果 |
|---|---|---|---|---|
| v1 (`Image_probe`) | 涂 fb + 延时 + PSCI reset | `boot_b` | 屏幕颜色 | 无颜色；3 次重启后 fastboot，B 标 `unbootable` |
| v2 | 修正 fb = `0xFC990000` | `boot_b` | 屏幕颜色 | 仍无颜色（证明不是地址问题，而是 command mode） |
| v3 | 纯循环驻留 30/75/150 | `boot_b` | fastboot 出现时间 | B 已被标 unbootable，91 s 直接进 fastboot，未执行 |
| v4(旧) | CNTPCT 计时 90/150/210 s | `boot_a` | 循环周期 | 25 s（`cmp x6,x6` 编码错误，立即退出） |
| v4(修) | 同上，`cmp x7,x6` | `boot_a` | 循环周期 | 30 s（看门狗截断，驻留未体现） |
| v5 | 纯循环 60/150/300 | `boot_a` | 循环周期 | 仍 30 s（看门狗；非计时逻辑问题） |
| v6 | 写 `0x1971` 到 `0x10007008` 喂狗 + 死循环 | `boot_a` | 循环周期 | **40–60 s**（明显变长，随载荷内容变化） |

**A 槽特性**：`slot-successful:a=yes` ⇒ LK 无限重试 A 槽，不会自动进 fastboot，必须「电源+音量下」手动进入。
**B 槽特性**：失败 3 次后 `slot-unbootable:b=yes`，而 `fastboot --set-active=b` **清不掉**该标志（LK 返回 OKAY 但 getvar 仍是 yes，且不再尝试该槽）。

---

## 三、关键日志（expdb，共 11 条启动记录）

```
[AVB] img_auth_required = 0
avb_slot_verify.c:452: ERROR: boot_a: Hash of data does not match digest in descriptor.
boot_linux_from_storage:846: Secure id Check Out.
boot_linux_fdt:481: kernel_sz=0x00100000          ← 我们的 1 MiB 载荷
DT hdr detected (141304)                           ← dtbo 校验通过
after overlay, fdt size(673498)
boot_linux_fdt:683: decompress kernel image...     ← 关键：LK 要解压内核
panic (caller 0xffff000090711e60): No magic number of compression is found!
Crash regs saved
HALT: action = 0, reason = 9
Trigger SYSTEM_RESET2 with BL33 crash!             ← BL31 复位，形成循环
```

**11 条记录 11 次 panic**，全部停在解压阶段，从未走到 `Ready to boot linux`。

### 3.2 gzip 修复验证（2026-11-28 13:19）

`boot_hang.img`（`gzip(1 MiB Image)`，`kernel_size=0x43e`）刷入 `boot_a` 后：

```
boot_linux_fdt:683: decompress kernel image...
[PROFILE] ::: decompress_kernel takes 5 ms        ← 解压成功
mblock_free_with_size ... name: mb_avb
[ATM] is disabled
[SEC] Bypass Write Protect!
...（后续 SCP/串号/AEE 初始化正常继续）
```

- **没有 panic 记录**（对比：裸 Image / LZ4 流 100% panic）
- 设备随后以 ~60 s 周期复位 = LK 启动 ~25 s + 载荷 `wfi` 挂起 → 31 s 看门狗复位
- ⇒ **载荷被真正执行了**

### 3.3 格式结论

| 内核格式 | LK 行为 |
|---|---|
| 裸 arm64 `Image` | panic `No magic number of compression is found!` |
| LZ4 legacy（本工具造的 `02 21 4c 18` 流） | 同样 panic（原因未查明，原厂内核虽是此格式却能启动） |
| **gzip（`1f 8b`）** | **正常解压（5 ms）并跳转** ✓ |

⇒ 后续所有载荷统一用 **gzip** 打包（`Image` → `gzip -9` → `mkboot.py`）。

### 3.5 看门狗喂狗：已验证有效（2026-11-28 14:12）

`v9` 载荷（pstore 写入 + 每轮 `*(u32*)0x1C010008 = 0x1971`，30 轮后复位）：

- 实测周期 **~3 分 30 秒**（30 轮 × ~6 s + LK 启动 ~25 s）
- 对比无喂狗版本恒为 **~31 s**
- ⇒ 喂狗写入生效，**31 s 硬约束可以解除**
- 寄存器布局按 DT compatible（`mediatek,mt6589-wdt`）+ `mtk_wdt.c` 推定：`0x00 MODE / 0x08 RESTART / 0x14 SWRST`，写入 `0x1971` 无需 key

### 3.6 pstore 通道：在 dali 上不可用

| 观察 | 结论 |
|---|---|
| 正常启动后 `/sys/fs/pstore` 恒为空（内核自己也从未产生 `console-ramoops-0`） | console 前端未真正挂载/写入被丢弃 |
| v7（sig `0x43415d53`，单地址）、v9（sig `0x43474244`，三地址）均无输出 | 与我们的写入格式无关 |
| 无 `/dev/mem` | 无法直接读物理内存验证 |

⇒ 调试输出不能依赖 pstore，只能走**计时通道**（已验证可行）或 USB/显示（工作量大）。

### 3.7 CurrentEL = EL1（已测定，2026-11-28 14:15）

`v10` 载荷按 EL 决定驻留轮数（每轮含一次喂狗，~6 s），实测周期：

| 观测周期 | 对应 | 结论 |
|---|---|---|
| **25 s** | EL1（0 轮，立即复位） | ✅ 命中 |
| ~60 s | EL2（6 轮） | 未出现 |
| ~95 s | EL3（12 轮） | 未出现 |

⇒ **LK 在 EL1 交接**，与 GenieZone（pKVM）占据 EL2 的事实一致。
对 UEFI 是好事：不需要写 EL2→EL1 的降级代码；也说明 EL1 发出的 `smc`（PSCI 复位）能正常穿透。

### 3.8 一天下来，探针链路的已验证结论

| 能力 | 状态 |
|---|---|
| LK 接受自定义载荷并跳转 | ✅ gzip 打包即可 |
| 载荷能长期存活 | ✅ 喂 `0x1971 → 0x1C010008` |
| 异常级 | ✅ EL1 |
| 复位（PSCI SYSTEM_RESET） | ✅ 生效 |
| 屏幕输出 | ❌ DSI command mode，不可行 |
| pstore/内存留证 | ❌ 本机不可用 |

---

## 四、两个必须修正的旧认知

### 4.1 framebuffer 地址（字节序）

```
ATAG 原始字节: atag,videolfb-fb_base_h = 00 00 00 00
              atag,videolfb-fb_base_l = fc 99 00 00   → 大端 0xFC990000
DT   reg     : 00 00 00 00 | fc 99 00 00 | 00 00 00 00 | 03 66 00 00
               ⇒ base 0xFC990000, size 0x03660000 (56.9 MB)
/proc/iomem  : fc990000-fffeffff : reserved           ← 完全吻合
```
旧笔记按小端读成 `0x000099FC` 再挪位成 `0x99FC0000`，**地址是错的**。

### 4.2 屏幕不可能“写显存就亮”

面板名 `o12_42_02_0a_dsc_cmd`（DSI command mode + DSC 压缩）。LK 用
`(ddp_dsi_start) DSI_SetMode` / `fill_rect_with_content` 主动推帧才显示了 logo 和解锁警告。
改主机内存里的 fb 不会有任何变化 —— v1/v2 现象一致即为佐证。

**影响**：UEFI 要在本机 OLED 出字，必须把 LK 的 DSI command-mode + DSC 推帧搬进 UEFI（GOP 每次刷新都要编码下发），即原评估中「2–4 周、成功率 < 40%」那一项。

---

## 五、下一步（按优先级）

1. **喂狗验证**：MTK TOPRGU 通常 `0x10007000`，`WDT_RESTART=0x08` 写入 `0x1971`。若载荷喂狗后设备存活 > 2 分钟，则结论 3/6 同时被坐实。
2. **任何 BootShim/UEFI 必须内置 WDT 喂狗**，否则 30 s 必死。
3. **`CurrentEL`**：看门狗解除后，用纯循环或 CNTPCT 计时即可测；也可让 BootShim 自己打印。
4. **显示路线**需要单独决策：移植 DSI/DSC，或改走 Type-C DP alt mode（需 USB/DP 驱动）。
5. **WoA 仍受 GZ 占用 EL2 限制**（`gz_a` 32 MB，`hypervisor/compatible=mediatek,geniezone-hyp`）。

---

## 六、产物与 md5

| 文件 | 说明 | md5 |
|---|---|---|
| `backup/boot_a_orig.img` | A 槽原内核（当前系统内核） | `81C950645831008984F232B05A4350AD` |
| `backup/boot_b_orig.img` | B 槽原内容 | `58747C4073FBA65F5F8844C24A5ABF08` |
| `backup/misc_orig.img` | misc 原始备份（4 MiB） | `AC67A286FA079984D86387047F78E066` |
| `probe/gen_probe.py` | 探针生成器（含 v1 逐字节自校验） | — |
| `probe/boot_probe_v2.img` | 修地址版（涂屏） | `80FE917844704491841A7CCDC1C2ABA6` |
| `probe/boot_probe_v4.img` | CNTPCT 计时版 | （见生成日志） |
| `probe/boot_probe_v5.img` | 纯循环版 | `BE65A230FD34B8E3BB911EED951716F6` |
| `logs/expdb.img` | LK 启动日志全量（128 MiB） | — |

## 七、恢复纪律（已验证有效）

```powershell
# 进 fastboot：长按「电源 + 音量下」
fastboot flash boot_a backup\boot_a_orig.img
fastboot reboot
# 回读校验
adb shell "su -c 'dd if=/dev/block/by-name/boot_a of=/data/local/tmp/a.img bs=1M'"
adb pull /data/local/tmp/a.img
Get-FileHash a.img -Algorithm MD5   # 应等于 81C950645831008984F232B05A4350AD
```

> A 槽被 `slot-successful` 标记后 LK 会无限重试，**不会自动回退 fastboot**，必须手动按键组合。
