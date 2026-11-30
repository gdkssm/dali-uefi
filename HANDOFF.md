# 交接：dali-k80-uefi BootShim 现状（2026-11-30 15:5x）

## 目标
不依赖 Android，在 B 槽（`boot_b`）用自己的载荷启动 Linux。
路线：LK 把 boot 分区当内核加载并跳转 → 我们放 aarch64 裸机 shim，自带内核 + initramfs，修 FDT 后跳 Linux。

## 硬约束
- `lk_a` / `lk_b` 一律不写。
- A 槽（boot_a / init_boot_a / vendor_boot_a / vbmeta_a）只跑 Android，禁止写入；只读导出允许。
- 任何写入前先备份；**每次分区写入都必须先经用户确认**。

## 已证实
| 事实 | 证据 |
|---|---|
| LK 会跳进 boot 载荷执行 | P0 shim 使复位周期从 31 s → ~100 s |
| 载荷可原地跑（无 reloc，slide 由 `adr` 求） | start.S + `__slide` |
| 内核入口 = Image 偏移 0（`ccmp` 伪装 `MZ`，+4 是 `b primary_entry`） | 反汇编确认 |
| AVB 容忍哈希不匹配 | 各轮刷写均可引导 |

## 已推翻
- initramfs 注入 B 槽。
- 整镜像重建 vendor_boot（LK 判 `invalid boot image header`）。
- **ramoops / pstore 写日志**：Android 每次启动把 2 MB console 区写满，我们的记录被覆盖（两次尝试，含修正 `persistent_ram_buffer` 布局）。
- 靠"复位耗时"猜阶段（不可靠，已弃）。

## 关键 bug 线索（最后修正，待实测）
- **看门狗语义搞错了**：MTK WDT 超时在 `LENGTH(+0x04)`；`+0x08` 只是 RESTART（写 `0x1971` 重装）；而旧代码把毫秒值写进 `MODE(+0x00)`，`wdt_kick(0xFFFFFFFF)` 根本没延长超时 → 31 s 必复位。这就是 P3–P8 全部 `bootreason=Watchdog` 的原因。
- 新代码：`wdt_kick()` 只写 RESTART；跳转前 `wdt_disable()` 清 `MODE bit0` 关狗，让内核自己接管（内核 mtk_wdt 驱动会重新使能）。
- 代价：内核若不接管，设备会**挂死不自动回退**，需长按电源。这是有意换来的：能区分"内核接管"与"看门狗打死"。

## 当前产物链路
1. `bootshim/` 源码 → GitHub Actions（`.github/workflows/build.yml`）用 `gcc-aarch64-linux-gnu` 编译 → 产出 `Image`（CJK：含内嵌内核与 initrd）。
2. 本机用 `_bundle/probe/mkboot2.py --stock <原厂boot_b> --kernel Image.gz -o boot_b.img` 打包。
3. 用 `misc_slotb_try1.img`（`slotctl` 生成：b prio=15 retry=1，a prio=14）让 LK 试一次 B 槽。
4. 设备侧 `dd` 写入（Shizuku/root），回读 md5 校验。

## 目录约定
- 日常在沙箱 `/var/minis/workspace/dali-k80-uefi/`。
- 跨设备/长期留存放 `/sdcard/Documents/Minis/dali-k80-uefi/`（`backup/` 原厂镜像、`README.md`）；临时共享 `/sdcard/Documents/Minis/TMP/`。
- 原厂备份：`boot_b_orig_20261129.img`（md5 `6c7640b9…`）、`misc_orig_20261129.img`、`boot_a` 只读导出（md5 `81c95064…`）。
- 回滚：`su -c sh /data/local/tmp/rollback_dali.sh`。

## 下一步（按优先级）
1. 实测关狗版（commit `b428612` → CI 产物）：看设备是自行回 Android（`ro.boot.bootreason`）还是挂死。
2. 若仍失败且无任何输出：放弃"猜"，先做一个最小可见通道（P0 式时间指纹：关狗前驻留 N 秒再 PSCI reset，用不同 N 编码不同阶段）。
3. 内核起来后的真实问题还没碰：`/chosen` 修补是否被接受、initramfs 能否展开、UFS 缺失（init 里已避开挂载，只做 `reboot -f linux_ok`）。

## 注意
- GitHub token 曾在聊天中明文出现，务必吊销重建。
