# localhosts-A / dali 调研纪要

调研对象：`github.com/localhosts-A` 下与 REDMI K80 Ultra（dali / MT6991）相关的仓库。分两部分：UEFI 与 Linux。详细依据在末尾列出。

---

# 第一部分：UEFI

## 仓库分工

**UEFI-Dali** 是主体，基于 Project Mu / Silicium 的固件端口，包含 BootShim、MT6991 平台驱动、诊断菜单和 boot-v4 镜像打包。**DarwinBoot** 是一个 UEFI 驱动，按顺序加载 payload、kernel、FDT、trust cache 再起 XNU，编进 FV。**UniXNU-Dali** 放设备 payload 配置和自动化循环脚本，**UniXNU** 是上游通用引导器。固件仓库 125MB 以上且带多层 submodule，直接克隆会撑爆沙箱，用 API 取树、raw 拉单文件更稳。

## 已通过的硬件里程碑

实机跑过 SEC/MMU/DXE/BDS、内存映射、定时器与 `WaitForEvent`、UniXNU 菜单与配置、SampleDriver、HelloPayload 返回、Exit 回固件；GOP 文本彩条和 GPIO60 的 UP/ENTER 输入也物理验证过。Runs7 与 Run8 通过「提示式 RGU 软复位」保住了完整日志，恢复后原 Android B、root 和全部备份分区哈希都校验通过。

作者把「约 35 秒倒计时卡死」定位为继承来的 RGU 看门狗还开着，SEC 现在会先校验 RGU 节点再用带 key 的写操作关它。按键用 MT6363 的 PMIF SWINF2/SID4 读状态寄存器，实测空闲 `0x1e`、音量- `0x16`、电源 `0x1c`，低有效，20ms 去抖。

## 硬件契约

| 项 | 值 |
|---|---|
| 固件区 FD | `0xc1000000 + 0x4000000` |
| 栈 / FDT 副本 / DXE heap | `0xc5000000+0x40000` / `0xc5080000+0x100000` / `0xc5200000+0x8000000` |
| 启动协议 | Android boot header **v4** + legacy LZ4 + `BootShim/DaliShim.S`，LK 的 FDT 保留在 x0 |
| 中断 | GICv3 dist `0x0c400000`、redist `0x0c440000`，PSCI SMC，13MHz 架构 timer，只启 boot CPU |
| 帧缓冲 | `0xfc990000 + 0x3660000`，1280×2772 BGRX，pitch 5120 |
| 按键 | GPIO60 = 音量+（FDT 节点却叫 `volumedown`）；PM651 `0x1c01a000`，ACC `+0x880`、RDATA `+0x894`、VLD_CLR `+0x8a4`、STA `+0x8a8` |
| 看门狗 | RGU `0x1c010000`，清 `MODE.EN` 需 key `0x22000000`，reload `0x1971` |
| 日志环 | ramoops console `0xAEC0F000`，2 MiB |

面板是命令模式，**CPU 读回帧缓冲不能当作显示成功的证据**。现有 `CpuLib` 用轮询 YIELD 代替 WFI，属能效妥协。

## 构建与验证

```sh
python3 -m venv mu-venv && mu-venv/bin/pip install -r pip-requirements.txt
mu-venv/bin/stuart_update -c Platforms/Xiaomi/daliPkg/DeviceBuild.py
MU_PYTHON=mu-venv/bin/python bash build-dali.sh <备份目录> ../UniXNU ../UniXNU-Dali
```

构建不重启、不刷机。验证先跑 `tools/dali` 的单元测试和 `qemu_sec_smoke.py`，但 QEMU 不模拟 MT6991 MMIO，新加的严格 RGU 回读会拒绝它的全 1 寄存器值——那是「不支持」，不是通过。

实机测试前必须核对设备型号、运行中 FDT、活动 B 槽与原始 `boot_b` 哈希，备份两个槽和启动元数据。因为不支持 `fastboot boot`，只能直刷 `boot_b`；恢复走硬件键进 fastboot，起 Android B 后立刻用 `collect.py` 采集。**从不盲目恢复 misc，不动 LK/preloader/AVB。**

## 尚未完成

物理 UFS、USB device 传输、触摸、面板冷初始化都没做；DarwinBoot 与 XNU 集成代码在位但没过硬件检查点；七参数构建形式加的 PID1 与 trust cache 只是打包校验，**源码内核目前没有 Image4/AMFI 运行时**，那份测试 trust cache 不是 Apple 认证链。

---

# 第二部分：Linux

## 参考源码钉点

| 来源 | commit | 用途 |
|---|---|---|
| `MiCode/Xiaomi_Kernel_OpenSource` | `f089d58` | 6.6.56 基线、UFS core、USB gadget/configfs ACM |
| `MiCode/MTK_kernel_device_modules` | `e45c319` | `dali.dts`、`mt6991.dts`、`mgk_64_k66_defconfig`、`dali.config`、`ufs-mediatek.c`、`mtu3`、`tcpc_mt6379` |
| `MiCode/MTK_kernel_modules` | `fe0fa7f` | 伴随模块；`udc_lib` 是 ECCCI 压缩模块，**不是** USB device controller |

`f089d58` 不能用来识别机上的 Android 17 / 6.6.118 构建，**模块 ABI 绝不能混用**。

## ramoops 写入格式（最值得复用）

写的不是裸魔数，而是合法的 `persistent_ram_buffer`：

```
偏移 0  : sig   = 0x43474244（"DBGC"）
偏移 4  : start = 下一个可写偏移
偏移 8  : size  = 已写长度
偏移 12 : data[...]
```

`0x43474244` 即 `fs/pstore/ram_core.c` 的 `PERSISTENT_RAM_SIG`。写前校验 `sig` 和 `start == size`，追加时递增 `start`，写满 2MiB 回绕。**MMU 未开可直接写物理地址**；开启后必须建映射，属性用 Device-nGnRnE + PXN/UXN，复用现有 identity L2 表且要求目标项为空——不能用普通内存属性，该区没有 `struct page`。

## 复位保留性（决定性结论）

| 复位方式 | pstore |
|---|---|
| RGU 带 key 的 SWRST | 保留（唯一成功） |
| PSCI `SYSTEM_RESET` / `SYSTEM_RESET2` | 能回 fastboot，但无记录 |
| 手动电源键复位 | console 为空 |

原文：**Empty pstore is inconclusive.** 空 pstore 不能反证没写进去。普通 `reboot` 走冷复位，ramoops 会被 LK/MTK AEE 抹掉；只有 panic 路径（mrdump 接管）能留住标记。

## 两条读回路径

一条是起 Android 后 `ls /sys/fs/pstore` 逐个 `cat`，简单但受体型限制；另一条是自建精简 Linux reader（UFS core + CDC ACM），把日志先拷进 RAM 再通过 USB 导出，不受 pstore 与 Android 约束，代价是多一层构建。作者倾向「同一启动内的 reader」，因为切换镜像可能破坏 scratch，且 `scratch_survives_reader_switch` 目前仍标 `unknown`，reader 的构建与硬件都 `pending`。

## 实验纪律

只碰 `boot_b`，每轮结束立即恢复原镜像（失败路径也恢复）；每轮生成 128 位随机 token 同时写进恢复臂与 checkpoint，旧 ramoops 无法冒充新结果；采集端还校验候选产物的 2–31 秒看门狗值与镜像一致；120 秒是主机等待上限，不是设备看门狗。私有镜像、runtime DTB 和设备标识不入库。

## 对当前主线调试的三条结论

一、日志环地址以 `0xAEC0F000` 为准，不是按 cmdline 推算的 `0xaec10000`，差一页。

二、必须 warm reset 才能读回。B 槽内核想自动完成「打点→复位→读回」，得自己实现 RGU `0x1c010000` 的 `MODE.EN` 清位（key `0x22000000`），否则读回必然为空。

三、写入格式必须合规。裸魔数永远不会被 pstore 解析，必须写成 `sig/start/size + data` 的追加结构。

---

依据：`README.md`、`DALI.md`、`docs/unattended-cycle.md`、`references/mt6991-linux.toml`、`patches/xnu/zzzz-dali-bootstrap-console.patch`、`patches/xnu/dali-entry-breadcrumb.patch`、`drivers/DaliBootLog/DaliBootLog.cpp`、`tools/dali/collect.py`、`scripts/run-bootb-cycles.py`。
