# 进度：B 槽跑 Linux — 已越过 rootfs 关，卡在 UFS probe（2026-12-04）

## 一、已确证的启动事实

| 项 | 结论 |
|---|---|
| 真正生效的 ramdisk | **`init_boot_b` 的 ramdisk**（boot 内建 initramfs 被 LK 忽略，vendor_boot_b 被 AVB 拒） |
| LK 传给内核的 ramdisk | 恒为 vendor ramdisk + init_boot ramdisk 拼接（63120062 / 63233091 / 63234197 等） |
| 实测可跑 `/init` 的内核 | **`boot_b_p35.img`** = 6.6.118-android15，md5 `060fe15f256fe9a5938e5324750489d7` |
| 主线 7.3.5 内核 | LK 能加载（expdb `kernel_sz` 有记录），但 60s 内 0 printk、0 panic，随后 WDT 复位，**到不了 mount_root**，暂时搁置 |
| bootconfig / cmdline | 由 LK 硬编码传入，含 `initcall_blacklist=ufshcd_core_init`，写在 `lk_a`/`lk_b` 里，不可改 |
| 每次写入后 misc 会被 Android 关机流程重置 | 只有 `misc_b_try1.img`（`0fc826b5aa2633a000a2466abceff922`）能稳定切 B 槽，**固定只用它** |

## 二、rootfs 侧（p118–p130）

- `init_boot_b` 的 ramdisk 由 `kernel/mkinitsboot.py <模板init_boot_b.img> <rootfs.cpio.gz> <out.img>` 打出。
  模板用原厂 `init_boot_b`（md5 `120e7d3e…`，kernel_size=0、header_size=1584）。
- rootfs = 静态 busybox 1.1MB + `init` 脚本，cpio+gzip ≈ 660KB。
- **p118 起 `/init` 稳定以 PID1 执行**，`/proc` `/sys` `/dev(devtmpfs)` `/sys/kernel/debug` 均可挂载，日志走 `/dev/kmsg` → `console-ramoops-0`。
  （注意：写 boot_b 分区尾部做持久日志这条路走不通——UFS 没起来时找不到该分区。）
- rootfs 缺目录会导致 `/proc` `/sys` 挂载失败，p119 已修正（补 `dev proc run sys tmp`）。

## 三、UFS：当前唯一卡点（p129/p130）

原生 6.6.118 内核里 `CONFIG_SCSI_UFS_MEDIATEK` 不是内建，走的是 vendor ramdisk 的 .ko：

```
/lib/modules/{aee_aed,mrdump,irq-dbg,tinysys-scmi,miev,ise_lpm,mtk-ise-mailbox,
              rpmb,blocktag,mpbe,ufs-mediatek-dbg,phy-mtk-ufs,ufs-mediatek-mod-ise}.ko
```

p129（`init_boot_b` `e9d9d108031a95224e5a03ba0b74a391`）实测：

- 13 个模块 insmod 全部 `rc=0`
- `/sys/bus/platform/drivers` 出现 `ufs_mtk_phy`、`ufshcd-mtk`、`ufshcd-hisi`
- `16800000.ufsphy` → 绑定 `ufs_mtk_phy`
- `16810000.ufshci` → driver 目录已生成（已绑定/已附加）
- 但 **无任何 `sd*`/ufs 块设备**，`/proc/partitions` 只有 ram/loop
- 10.7s：`platform 16810000.ufshci: deferred probe pending`
- 10.72s：Oops 来自 `mrdump` 的 UFS dump（`failed to dump UFS: null AEE buffer`，二次崩溃，非根因）

→ p130 起跳过 `aee_aed/mrdump/irq-dbg`，改挂 debugfs 输出 `devices_deferred`、ufshci 的 supplier 链，定位“谁还没就绪”。

### p130（`1d2f9c78a74e1537059d5026dc0b48dc`）真正的根因：模块加载顺序 + 符号依赖

跳过 dump 模块后，`blocktag / mpbe / ufs-mediatek-dbg / ufs-mediatek-mod-ise` 全部 `rc=2`，
`dmesg` 里是 **Unknown symbol**：

```
blocktag:  Unknown symbol mrdump_set_extra_dump            (err -2)
mpbe:      Unknown symbol mrdump_set_extra_dump            (err -2)
ufs_mediatek_dbg: aee_is_printk_too_much / aee_kernel_warning_api_func /
                  mt_irq_dump_status / mrdump_mini_add_extra_file / mrdump_set_extra_dump
ufs_mediatek_mod_ise: ufs_mtk_dbg_register / ufs_mtk_dbg_dump / ufs_mtk_dbg_tp_register /
                  __ufs_mtk_dbg_tp_register / ufs_mtk_eh_unipro_set_lpm / ufs_mtk_eh_err_cnt /
                  ufs_mtk_eh_abort / mpbe_ufs_transfer_trace / mtk_btag_ufs_* /
                  vh_for_xiaomi_ufs_tracepoint_register / mt_irq_dump_status
```

即依赖是**分层**的：

```
mrdump.ko ─┬─> blocktag.ko ─┬─> ufs-mediatek-mod-ise.ko
aee_aed.ko ┤  mpbe.ko ──────┘
irq-dbg.ko ┴─> ufs-mediatek-dbg.ko ──> (ise 的所有 ufs_mtk_dbg_* 符号)
```

p127 全量 `modules.load` 顺序把 `ise` 排在 `dbg` 前面，p130 又漏了 `mrdump/aee/irq-dbg`，
两次都因符号缺失失败。**正确顺序（p131 已实现）**：

```
tinysys-scmi → mtk_tinysys_ipi → miev → ise_lpm → mtk-ise-mailbox
→ aee_aed → irq-dbg → mrdump → blocktag → mpbe
→ ufs-mediatek-dbg → phy-mtk-ufs → ufs-mediatek-mod-ise
```

p130 同时确认：`16810000.ufshci` 的 supplier 是 `ufsphy` + `168a0000.syscon` +
`10000000.syscon`，`waiting_for_supplier` 未置位；`clocks=[]`（说明时钟由 LK 侧已开）。

### p131（`cce8d7e19645daf63a76621aa3f70e86`，未验证）

按上面正确顺序加载，并追加：`readlink driver`、手动 `bind`、`/sys/class/block`、`/proc/partitions`。
init 源在同仓库 `kernel/initramfs/init.p130` 的基础上现场改的（见 git 历史 / 本文档）。
打包：`python3 kernel/mkinitsboot.py <模板> <rootfs.cpio.gz> /tmp/init_boot_b_p131.img`

## 四、镜像清单

```
boot_b_p35.img            060fe15f256fe9a5938e5324750489d7   6.6.118 内核，已验证可跑 /init
init_boot_b_orig.img      120e7d3e1ca84348531ad015dbe1c71a   模板
misc_b_try1.img           0fc826b5aa2633a000a2466abceff922   固定用它切 B 槽
vendor_boot_b_orig        872d75bb280ce6c96f42878d6cb184b1   必须保持原厂（自制品被 AVB 拒）
```

本轮 init_boot_b：
```
p118 ed3072a0f26538b9bbabc7676d7089d3   busybox init，DALI-MARK 首次跑通
p119 6670be095e7aba920147092d409c8312   补 /proc /sys 等目录
p121 d5f0b4420e5d6043bbd8b94df062c83c   探测 vendor ramdisk 内容
p122 256aae39c20e42c331c079f7fd3ae286   modules.dep 依赖链
p123 01b7639470126840668f3ad31ffc80cb   按 dep 顺序 modprobe（ise panic）
p124 a067a537a5197ff271eeb5ffd421576e   按 modules.load 顺序
p125 b8f98889ffd86c912962c0cf6ae46372   全量 249 模块（vcp_aed BUG）
p126 3750689eed081ba9dbf2434f19ffb6cd   只加载 UFS 闭包 13 个
p127 ce179b332794bb087fc76d56a9fd4512   全量但跳过 vcp*
p128 e3fe8cc87e8f0d1ec01debf1e7ec845e   尝试手动 bind
p129 e9d9d108031a95224e5a03ba0b74a391   全量 insmod 结果打到 kmsg（关键证据）
p130 1d2f9c78a74e1537059d5026dc0b48dc   跳 dump 模块 + debugfs deferred 列表
```

## 五、交接给下一个 AI：操作手册

### 环境
- 设备 Redmi K80 Ultra（dali / MT6991 / Android 17），已 KSU root。
- 操作都在 Minis 沙箱里：`android-shizuku-cli exec "su -c '...'"` 可读写分区。
- 仓库 `github.com/gdkssm/dali-k80-uefi`（私有）。工作副本 `/var/minis/workspace/dali-k80-uefi/src/repo`。
- 刷机中转：`/var/minis/mounts/Minis/TMP/` ↔ 设备 `/sdcard/Documents/Minis/TMP/`。
  该挂载点在**每次重启后变只读**，`cp` 要用 for 循环重试 4–6 次，别急着报错。

### 铁律
1. 只碰 B 槽：`boot_b`、`init_boot_b`、`misc`。`lk_a/lk_b/vbmeta` 永不写；A 槽不动。
2. **每次写分区前必须单独征得用户同意**（用户通常只回一个“写”字）。
3. 绝不主动 reboot，由用户手动重启。
4. `vendor_boot_b` 必须保持原厂 `872d75bb280ce6c96f42878d6cb184b1`（自制品被 AVB 拒）。
5. `misc` 固定只用 `misc_b_try1.img`（`0fc826b5aa2633a000a2466abceff922`）。
6. Android 关机流程会重写 misc，所以刷完立刻重启；重启没进 B 槽就再刷一次 misc。

### 刷写 + 验证循环（每轮）
```sh
# 写（用户同意后）
su -c 'dd if=/sdcard/Documents/Minis/TMP/init_boot_b_pXXX.img of=/dev/block/by-name/init_boot_b bs=1M'
su -c 'dd if=/sdcard/Documents/Minis/TMP/misc_b_try1.img       of=/dev/block/by-name/misc bs=1M'
su -c 'md5sum /dev/block/by-name/init_boot_b /dev/block/by-name/misc'
# 用户重启后，读日志（console-ramoops 会被 Android 启动覆盖，要尽快读）
su -c 'grep -a DALI /sys/fs/pstore/console-ramoops-0'
su -c 'grep -a Unknown /sys/fs/pstore/console-ramoops-0'
su -c 'cat /proc/uptime; getprop ro.boot.bootreason'
```
- `bootreason`：`kernel_panic` / `Watchdog` / `reboot` 分别对应内核 panic、看门狗复位、自己主动重启。
- init 里所有诊断都用 `echo "DALI-MARK: ..." > /dev/kmsg`，会进 console-ramoops。
- `expdb` 里能查每次 LK 加载的内核大小与 ramdisk 长度：`kernel_sz=0x...` / `ramdisk @ ... (N)`，
  N 应等于 `62458368 + 我们 ramdisk 大小`，可确认 LK 确实用了新镜像。

### 打包
```sh
# rootfs（busybox + init）
cd <rootfs 目录> && find . -print0 | cpio --null -o -H newc -R 0:0 | gzip -9 > /tmp/rootfs.cpio.gz
# init_boot_b 镜像（模板 = 原厂 init_boot_b 或上一版 pXXX）
python3 kernel/mkinitsboot.py <模板.img> /tmp/rootfs.cpio.gz /tmp/init_boot_b_pXXX.img
```
- 内核侧不需要再改：`boot_b_p35.img`（6.6.118）已验证可跑 /init，长期复用。
- `boot_b` 当前内容就应为 p35；若被换过，刷回 `images/boot_b_p35.img`。

### 磁盘上的镜像
`TMP/` 里有 `boot_b_p35.img`、`misc_b_try1.img`、各版 `init_boot_b_pXXX.img`、`vendor_boot_b_orig.img`；
仓库 `images/*.xz` 存了历史镜像（`boot_b_p35`、`init_boot_b_p37/p50/p54–p57/p130`）。

## 五点五、2026-12-04 晚 p131–p142：UFS 打通 ✅

| 版本 | 改动 | 结果 |
|---|---|---|
| p131 | 按 dbg→ise 顺序 | 仅 `mtk_tinysys_ipi`（缺 `mtk_mbox_*`/`mtk_rpmsg_*`）与 `ufs-mediatek-mod-ise`（缺 `rpmb_dev_register`）失败 |
| p132 | 补 `mtk-mbox` 系 + `rpmb` | 模块基本全绿；新卡点：`16810000.ufshci` 等 `/spmi@1c01a000/pmic@4/regulators/vemc` |
| p133 | 补 SPMI/PMIC/regulator | `mt6363/6316/6373/6379-regulator` 均 `rc=0`，但只有 2 个 regulator 注册 |
| p134 | 加诊断（driver 列表、SPMI 绑定、deferred 切片） | 定位：`1c01a000.spmi` 自己在等 `1002d000.pinctrl` |
| p135 | 专攻 pinctrl | **加载顺序坑**：`pinctrl-mt6991` 在 `pinctrl-mtk-v2` 之前（字母序）→ 缺符号；v2 放前面后 `rc=0` |
| p136 | v2 → mt6991 → spmi/PMIC | `mt6991-pinctrl`、`spmi-mtk` 都绑定成功，regulator 仍只有 2 个 |
| p137 | 补 PMIC mfd `mtk-spmi-pmic` | **81 个 regulator**（含 `mt6363_vemc`）；ufshci 转为等 `dvfsrc-vcore` |
| p138–p140 | 追 DVFSRC 依赖 | 链路太深：`mtk-dvfsrc` ← `scpsys` ← `clkchk` ← …，单点补依赖不收敛 |
| p141 | 改多遍全量 `insmod`（跳过 `vcp*`） | **UFS 控制器首次 probe 成功**（`device reset done`、IRQ 申请），但 pass2 被 `bq28z610` 空指针崩溃打断 |
| p142 | 多遍 + 危险模块黑名单 + 提前检测块设备 | **成功**：`pass2 blocks=[sda sdb sdc sdc1…sdc96]`，`sdc = 516,636,672 KB ≈ 492 GB`，`ufshci_drv=[…/ufshcd-mtk]` |

关键结论：
1. UFS 不只需要 `ufs-mediatek-mod-ise`，还依赖 **pinctrl → SPMI → PMIC mfd → regulator → DVFSRC** 整条供电/时钟链。
2. 按字母序逐个 `insmod` 会踩顺序坑（`pinctrl-mt6991` 必须先加载 `pinctrl-mtk-v2`；`ufs-mediatek-mod-ise` 必须在 `rpmb`/`ufs-mediatek-dbg` 之后）。
3. DVFSRC 依赖不可能手工逐个补齐，**多遍重试 + 黑名单**是可行解；黑名单至少要有 `vcp*`、`bq28z610`。
4. 一旦 `ufshcd-mtk` 绑定，`/dev/sdc` 直接是整盘（96 个分区），`sda`/`sdb` 是 4 KiB 的 LUN。

镜像：`images/init_boot_b_p142.img.xz`（`2a94a8a8ab90f498b57c8903b48ebc07`），脚本 `kernel/initramfs/init.p142`，p132–p142 全过程脚本同目录。

## 六、下一步

1. **立刻要做**：刷 `init_boot_b_p131.img`（`cce8d7e1…`）+ `misc_b_try1`，重启，读 console-ramoops：
   - 13 个模块应全部 `rc=0`；`ufshcd-mtk` 驱动应绑定 `16810000.ufshci`；
   - 目标出现 `blocks=sd*` 与 `/proc/partitions` 里的 `sdX`/分区表；
   - 若仍无块设备，看 `deferred=` 里是否还列 `16810000.ufshci`，以及 `bind_try` 的返回文本。
2. 若 `phy-mtk-ufs` 也失败 → 看它缺的符号，继续往前补依赖（`mtk-ise-mailbox` / `tinysys` 系）。
3. UFS 起来后：`super` 是 dynamic partitions，需 dm-linear 才能挂；也可直接只读读 `boot_b`/`userdata` 分区验证。
4. `/data` 是 FBE（文件级加密），密钥经 keymaster 包裹存 `/metadata/vold/metadata_encryption`，
   A 槽以外基本读不到明文；验证点：A 槽下已建 `/data/dali/t.txt`。
5. 主线 7.3.5（`CONFIG_SCSI_UFS_MEDIATEK=y` 内建）是另一条潜在更省事的路，但当前它进不到 mount_root
   （无 printk、WDT 复位），需要先解决早期启动问题才值得回头。

