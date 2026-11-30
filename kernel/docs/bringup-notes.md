# dali 自编 GKI 打通记录（实测证据版）

设备：Redmi K80 Ultra（dali），OS4.0.3.0.XONCNXM / Android 17，A/B，无独立 recovery。
目标：ACK `android15-6.6.118` 自编内核 + DroidSpaces（SYSVIPC / IPC_NS / PID_NS / USER_NS / UTS_NS）。
成功产物：commit `aa23e17`，`boot_aa23e17.img`，sha256 `db8be3e371aebd25fad8ef7e1bb25c7159bed63af05330bdc651a85c3904dfe6`。

## 时间线：每一步的现象与结论

| # | 改动 | 现象 | 结论 |
|---|---|---|---|
| 1 | 纯 ACK 6.6.118 | 卡 logo，无日志 | stock 内核是 MTK BSP（vermagic `-abogki`），ACK 缺 MTK 私有导出 |
| 2 | stock kernel 用 lz4 重压塞回原厂 boot | 正常开机 | 打包/压缩链路本身无害 |
| 3 | 原厂 boot padding 改 1 字节 | 正常开机 | orange 状态不校验镜像完整性 |
| 4 | 注入 MTK 兼容符号（gateic 桩 + 5 个 vendor hook）+ 关 `TRIM_UNUSED_KSYMS` | 能跑到 init，panic | 卡 logo 的真身是模块加载失败后 `Attempted to kill init` |
| 5 | 补 `EXPORT_TRACEPOINT_SYMBOL_GPL` + `CONFIG_LZ4_COMPRESS` | panic 收窄到 5 个符号 | tracepoint 需显式导出，LZ4 需 CONFIG |
| 6 | 用 `vmlinux-to-elf` 静态探针 | 符号存在但 `__ksymtab_*` 缺失 | `CONFIG_TRIM_UNUSED_KSYMS` 剪掉了无人引用的导出 |
| 7 | 往 `android/abi_symbollist.raw` 追加符号 | 无效，日志 `0 行` | 该文件由 Kleaf 每次生成，追加白费 |
| 8 | 构建加 `--notrim` | 符号全导出（16340 个 `__ksymtab_`），但**卡 logo 且完全没有日志** | 内核体积 17525420 B，越过了 boot 内的 vbmeta 位置 0x1088000 |
| 9 | 搬移 vbmeta 到内核末尾 | 有日志：`disagrees about version of symbol ... (err -22)` | 两个独立的坑，先把 vbmeta 坑解决 |
| 10 | gateic 桩补 `char func` 参数，对齐 MTK 原型 | **正常开机** | CRC 由类型签名算出，必须逐字一致 |

## 坑 1：boot 分区内的 AVB 结构

```
0x0        header(4096)                        kernel_size / kernel_addr ...
0x1000     Image.lz4（stock 17312820 B）
0x1082c34  stock kernel 结束
0x1084000  hashtree
0x1088000  vbmeta（2432 B，带签名）
末尾 -64   AVBf footer
```

- kernel lz4 > 0x1084000 就开始破坏 hashtree，> 0x1088000 就抹掉 vbmeta
- LK 解析 vbmeta 失败 → 不启动内核 → 卡 logo，`/data/local/bootlogs` 不产生新目录，
  `/data/local/bootlogs/pstore/*` 里只有上一次正常启动的日志（很容易误判成"内核早期崩"）
- 判定依据：`/data/aee_exp/bootlog/pl_lk` 里 `boot_linux_fdt: kernel_sz=0x...`，
  stock 是 `0x01082c34`；我们的镜像该值 = 自己的 lz4 大小

修法（`scripts/mkboot.py`）：

1. 用 stock boot 做模板，写新内核到 4096
2. 先 `b[0x1088000:0x1088000+2432]` 清 0（注意要在写内核**之前**，否则把内核数据清掉）
3. vbmeta 原样复制到 `align_up(4096 + len(k))`
4. footer 的 `original_image_size`（偏移 12）与 `vbmeta_offset`（偏移 20）改成新位置，
   footer 仍在分区最后 64 B
5. 签名不动：vbmeta 内容字节不变，签名依旧有效；hash 与新内核不匹配，orange 下只警告

## 坑 2：`CONFIG_MODVERSIONS` 的符号 CRC

报错形态：

```
leds_mtk_disp: disagrees about version of symbol mtk_drm_gateic_set_backlight
leds_mtk_disp: Unknown symbol mtk_drm_gateic_set_backlight (err -22)
```

- `err -2`（ENOENT）= 符号真的不存在 / 没导出
- `err -22`（EINVAL）= 符号找到了，但 `check_version()` 判定 CRC 不符
- CRC 由 genksyms 按**参数类型签名**计算，桩函数必须与 MTK 源码逐字一致：

```c
/* drivers/gpu/drm/panel/mtk_drm_gateic.c */
int mtk_drm_gateic_set_backlight(unsigned int level, char func);
```

原桩写成 `(unsigned int level)`，少一个参数，CRC 必定不同 —— 这种错误不会编译报错，
只会在 insmod 时炸。

## 其它踩过的点

- `--notrim` 才是关 `CONFIG_TRIM_UNUSED_KSYMS` 的开关；`--lto=none` 对齐 stock 的 `CONFIG_LTO_NONE=y`
- 校验导出：`nm bazel-bin/common/kernel_aarch64/vmlinux | grep __ksymtab_<sym>`；
  `System.map` 里没有 `__kstrtab_*`，grep 它必定假阴性
- 不要用 `//common:kernel_aarch64_dist` 取产物：它和 `//common:kernel_aarch64/Image`
  不是同一条 action 链，bazel 缓存不共享，等于再编一遍（+38 分钟）
- 日志来源：`/data/local/bootlogs/<YYYYMMDD-HHMMSS>/pstore/console-ramoops-0`
- `/data/aee_exp/bootlog/pl_lk` 是 LK 日志，含 `kernel_sz`、`mb_kernel` 等引导细节
- vermagic 必须等于 stock：`6.6.118-android15-8-gf72a02f47f4b-abogki551678766-4k`
  （Kleaf 强注 `maybe-dirty`，只能产物内等长改写）

## 成功后校验

```bash
uname -r                                   # 6.6.118-android15-8-gf72a02f47f4b-abogki551678766-4k
grep -c . /proc/modules                    # 597
lsmod | grep -E 'leds_mtk_disp|node_cache' # 都要在
dmesg | grep -i 'unknown symbol'           # 空
ls /proc/sysvipc                           # msg sem shm
ls /proc/self/ns                           # ipc pid user net uts 齐备
```
