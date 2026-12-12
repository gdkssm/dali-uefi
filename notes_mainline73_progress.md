﻿# dali（Redmi K80 Ultra / MT6991）主线 Linux 7.3 内核 —— 交接手册

> ⚠️ **2026-12-06 23:35 更新：本文档"一句话现状"等结论已被打点实测取代。请先读 [`notes_handoff_20261206_night.md`](notes_handoff_20261206_night.md)**——崩点已实测定位到 `__cpu_setup`，`arm64.nohafdbs` 假说不成立，p227 对照实验已派发。



最后更新：2026-12-06 10:5x（本轮 agent 交接给下一个 AI）

> ⚠️ 本文档已**完全重写**。旧版本里「TGran4 不支持 4K → 必须用 16K 页」的结论是**读错寄存器字段**得出的，已作废（见「已排除的假设」）。

---

## 一句话现状

自编主线内核能被 LK 加载、能进 `primary_entry`、能一路走到 `__enable_mmu` 里 `msr sctlr_el1` 开 MMU，**之后立刻静默停机**：无 printk、无 panic、无 pstore record，几十秒后由 PMIC watchdog 复位，回落 A 槽 Android。

死点窗口已精确缩小到：**`msr sctlr_el1`（开 MMU）之后、`__primary_switched` 里 `msr vbar_el1` 之前**。这段窗口内任何异常都会跳到 LK 留下的无效向量表 → 既不 panic 也不打印 → 只能等 WDT。这正是「什么都看不到」的原因。

因此下一版内核装了**裸异常向量探针**（`faultvec`），把异常现场（ESR/FAR/ELR/SPSR）抓出来。这是当前唯一有决定性的实验。

---

## 硬件 / 环境

- 设备：Redmi K80 Ultra（`dali`，MT6991，Android 17，KSU root）
- A 槽只跑 Android；实验全在 B 槽
- 沙箱：Minis（Alpine + PRoot），宿主就是设备本人，root 命令用
  `android-shizuku-cli exec "su -c '<cmd>'"`，输出是 JSON（取 `.data.stdout`）
- 仓库：`https://github.com/gdkssm/dali-k80-uefi`（**2026-12-06 起已公开**，Actions 免费无限；旧名 `yo-www/dali-k80-uefi` 会 301 跳转）
- 上游内核源码：`https://github.com/liudaoziwa/mainline-mt6991`，分支 `linux-7.3`
  （CI 每次 `git clone --depth 1` 这个仓库，**我们仓库里的 `kernel/xxx` 只有 patch 脚本和 dts 会覆盖进去**）

---

## 🔴 铁律（违反会变砖 / 用户明确要求）

1. **绝不写 `lk_a` / `lk_b`**。只碰 `boot_b`、`vendor_boot_b`、`init_boot_b`、`misc`。`vbmeta_b` 保持签名原版。
2. **每次 `dd` 写分区前必须单独征得用户同意**（用户只回一个字「写」）。上次同意过不算。
3. **绝不主动 reboot**。写完让用户手动重启，然后等用户说「读」/「查」。
4. misc 固定只用 `misc_b_v2.img`（md5 `adb713ce96446b9eba4f8187af0e2efd`，`_b`/BCAB/A=0x9E/B=0x1F）。Android 关机时会写回原厂 misc，所以写完立刻重启抢竞态。
5. 拷文件到 `/var/minis/mounts/Minis/TMP/` 要用 `for` 循环重试（重启后挂载点会变只读，报 `read-only mounted folder`）。
6. 不手动取消旧 CI 构建，直接 dispatch 新的。
7. 构建产物 agent 自己下载，不要让用户手动传 artifact。
8. 回复简短：先给结论和下一步；用户说「查/读」时才查，不建定时任务、不等构建。
9. **保持 7.3 主线**，不要改成 6.x 内核。
10. 打包必须 **gzip**（用户实测 LZ4 版起不来）。

---

## 关键结论（本轮新增，务必先读）

### 1. CI 的 config 由 workflow 控制，`kernel/rmx6688.fragment` 无效

`.github/workflows/build-mainline.yml` 的 `config` 步骤里 `echo` 了一堆 `CONFIG_*` 到 `/tmp/frag.config`，位置在 `sed ... rmx6688.fragment` **之后**，所以后面这些硬编码行会覆盖一切：
`CONFIG_CMDLINE_FORCE=y`、`CONFIG_RELOCATABLE not set`、`CONFIG_RANDOMIZE_BASE not set`、`CONFIG_ARM64_VA_BITS_*(39/48/52)`、`PSTORE*`、`DEBUG_INFO_NONE` 等。

**改配置就改 workflow 那一段**，改 `kernel/rmx6688.fragment` 是白费（p177/p178 就是这样白跑的：内嵌 `.config` 里仍是 VA48/BTI=y）。

验证办法：从 Image 里解内嵌 config —— 找 `IKCFG_ST`/`IKCFG_ED`，中间是 gzip：
```python
import zlib
d=open('Image','rb').read(); i=d.find(b'IKCFG_ST'); j=d.find(b'IKCFG_ED')
print(zlib.decompressobj(31).decompress(d[i+8:j]).decode())
```

### 2. `CONFIG_ARM64_PA_BITS_40` 这个符号不存在

只有 `_48` 和 `_52`。之前 fragment 里写的 `PA_BITS_40=y` 一直是无效符号（`olddefconfig` 丢弃）。PA range 由 `ID_AA64MMFR0_EL1.PARange` 运行时决定，不用配。

### 3. `ID_AA64MMFR0` 旧结论读错了字段

实测 `ID_AA64MMFR0_EL1 = 0x2100022200101122`：
- `TGran4` 在 **bit[31:28] = 0b0000 = 支持 4K**
- 旧文档写的「TGran4=0b0010」是把 `TGran16`（bit[23:20]）之类的字段看串了

**4K 页是正确的**，设备上跑的 Android 6.6.118 自身就是 `CONFIG_ARM64_4K_PAGES=y` + `PAGE_SIZE=4096`。

### 4. 安卓 6.6.118 与我们的 7.3 的真实差异（全量比对过）

设备上 `zcat /proc/config.gz` 导出到 `TMP/k66.config`（7756 行 / 6185 个符号），7.3 是 9255 行 / 7334 个符号，差异 4865 项，绝大多数是驱动噪声。真正相关的：

| 项 | 6.6.118 | 7.3 | 状态 |
|---|---|---|---|
| `ARM64_VA_BITS` / `PGTABLE_LEVELS` | 39 / 3 | 48 / 4 | ✅ p179 已改 39，**无变化** |
| `ARM64_BTI_KERNEL` | not set | y | ⏸ 基本可排除：`INIT_SCTLR_EL1_MMU_ON` 里没有 BT0/BT1，BTI 的 SCTLR 位在 cpufeature 阶段才开，那时 VBAR 已设好，真出错会有 panic |
| `RELOCATABLE` / `RANDOMIZE_BASE` | y / y | n / n | 我们也已关，固定加载地址正确 |
| `ARM64_GCS` / `POE` / `HAFT` | 无此符号 | 关掉了 | ✅ p179 已关 |
| `ARM64_SME` | ? | y | 未试，可能在 `__cpu_setup` 早期路径 |
| `ARM64_PAN` / `SW_TTBR0_PAN` | y / y | 未设 / not set | 未试 |
| `ARM64_USE_LSE_ATOMICS` | y | 未设 | 未试 |

> ⚠️ `CONFIG_ARM64_BTI_KERNEL` **关不掉**：它有 `default y`，`merge_config` 之后 `olddefconfig` 又还原。要真关得改 defconfig 或加 Kconfig 依赖，不值当。

---

## 已排除的假设（不要再花时间）

| 假设 | 结论 | 证据 |
|---|---|---|
| FDT 不合法 | ❌ 排除 | p172 在 `primary_entry` 抓 x0=`0x87c80000`，头部 `d0 0d fe ed`，totalsize `0x9e2a9` 合法 |
| 加载地址不对 | ❌ 排除 | p175 用 `adr x11, .` 抓运行时 PC = `0x81c130c0`，链接偏移 `0x1c130c0`，差 `0x80000000`，完全正确 |
| UART 是瓶颈 | ❌ 排除 | p173 关掉 uart0 + 精简 cmdline，两个标记依旧出现，行为无变化 |
| 页粒度 4K 不支持 | ❌ 排除 | 见上文第 3 条 |
| VA_BITS=48 是根因 | ❌ 排除 | p179（VA39/3 级页表）结果与 p176 完全一致，`DDGNG` 依然不出现 |
| `mm_init` 处能写标记 | ❌ 探针本身错了 | `mm_init` 在 `setup_arch` 之前，线性映射还没建立 |
| `__primary_switched` 能写 `__va()` | ❌ 探针本身错了 | 那时只有 idmap，没有线性映射，必然缺页（marks6 已删） |

---

## 探针现状（CI inputs 已精简为 7 个）

`dtb` / `initramfs` / `nokaslr` / `faultvec` / `marks4` / `rdinit` / `markkl`

已删除：`breadcrumb`、`marks2`、`marks3`、`marks5`、`marks6`、`pages16`、`pscireset`（脚本文件还在 `kernel/`，需要可从 workflow 加回）。

### marks4（唯一长期可用的面包屑）
`kernel/patch-marks4.py`，物理基址 `0xaec3f000`，全部用 `movz/movk` 构造物理地址（MMU 还没开，VA==PA）：

| 标记 | 位置 | 偏移 |
|---|---|---|
| `DDG21` | `__primary_switch` 入口 | +0x00 |
| `DDG22` | `__enable_mmu` 入口 | +0x08 |
| `DDG23` | `set_sctlr_el1 x0` 之前 | +0x10 |
| `DDGNG` | `__no_granule_support` | +0x18 |
| FDT 指针 / LK mb_dtb 头 / 运行时 PC | `primary_entry` | +0x20/+0x28/+0x2c/+0x30 |

**实测：DDG21/22/23 每次都有，DDGNG 永远没有** → 4K 粒度检查通过，死在开 MMU 之后的执行中（不是被 `__no_granule_support` 卡住）。

### markkl
`kernel/patch-markkl.py`，锚 `start_kernel()` 里 `setup_arch(&command_line);` **之后**，用 `__va(0xaec3f800)` 写 `DDML`+`INIT`。
**从未出现过** → 内核根本没走到 `setup_arch`。

### faultvec（本轮新增，重点）
`kernel/patch-faultvec.py`：
1. 在 `__primary_switch` 入口（marks4 的 DDG21 之前）把 `VBAR_EL1` 指向自带的 16 项向量表，并往 **`0xaec3f100`** 写 `TXVB`；
2. 任何异常进 `dali_fault`：先 `msr sctlr_el1, xzr` 关 MMU 回平面物理地址，再把 `ESR/FAR/ELR/SPSR` 和魔数 `TXCP` 写到 **`0xaec3f900`**（ESR@+0, FAR@+8, ELR@+16, SPSR@+24, TXCP@+32），然后 `wfe` 死循环。

**已知坑（已修，p182 起有效）：**
- 第一版 `TXVB` 写在 `0xaec3f000`，**正好撞上 marks4 的 DDG21**，被覆盖 → 永远读不到。已挪到 `0xaec3f100`。
- 向量表放在 `head.S` 末尾，离 `__primary_switch` 超过 `adr` 的 ±1MB 范围 → 必须用 `adrp x9, dali_vectors` + `add x9, x9, :lo12:dali_vectors`。
- 锚点不要写太死（第一版要求紧跟两行 `adrp x1, reserved_pg_dir` / `adrp x2, __pi_init_idmap_pg_dir`，上游改过后直接 `anchor not found`，构建 2 分钟失败）。现在只认 `SYM_FUNC_START_LOCAL(__primary_switch)\n`。

**如何判读：**
- 有 `TXVB` + 有 `TXCP` → 确实发生了异常，ESR 会告诉你是哪种（translation fault / permission fault / undefined instruction），FAR 给出出错地址。
- 有 `TXVB` + 无 `TXCP` → 不是异常，是死循环/挂死，换思路（查时钟、PSCI、cache 一致性）。
- 无 `TXVB` → 探针没生效（脚本没打上、地址被覆盖、或根本没执行到该点）。

---

## 最近几版镜像（均在 `/sdcard/Documents/Minis/TMP/`）

| 版本 | md5 | 内容 | 结果 |
|---|---|---|---|
| `boot_b_p176.img` | `c185fd860c245610846b3970222592ef` | 基线（VA48、markkl 锚 `setup_arch` 后） | DDG21/22/23 有，DDML 无 |
| `boot_b_p177.img` | （无效） | fragment 改 VA39 —— 被 workflow 覆盖 | 未刷 |
| `boot_b_p178.img` | （无效） | fragment 关 BTI —— 同上 | 未刷 |
| `boot_b_p179.img` | `a9b4fd7fad132816566e5e0b946fbe3e` | workflow 改 VA39 + 关 GCS/POE/HAFT | 与 p176 完全一样，**VA 不是根因** |
| `boot_b_p181.img` | `48d538b556ce1f0789a14638213b70eb` | p179 + faultvec（TXVB 撞地址版） | 有 DDG21/22/23，**TXVB 无**（被 DDG21 覆盖，探针 bug） |
| p182 | 待构建 | TXVB→`0xaec3f100`、TXCP→`0xaec3f900` | **本地已 commit `c99c1ee`，尚未 push / dispatch** |

---

## 下一步（按优先级）

1. **push commit `c99c1ee` 并 dispatch p182**（payload 在 `/tmp/disp17.json`），这是最有决定性的一版：
   `{"dtb":"mt6991-xiaomi-dali","initramfs":"off","rdinit":"/nope","marks4":"on","nokaslr":"on","markkl":"on","faultvec":"on"}`
2. 读到 `TXCP` → 按 ESR 分类处理：`0x82000006/0x82000007` translation fault 看 FAR 指向哪；`0x96000021/0x96000061` 权限；`0x00000000` 类 undefined instruction 查指令。
3. 没 `TXCP` → 认为不是异常，改查：中断/时钟（`CNTFRQ`、generic timer 有没有初始化）、cache 一致性、`IC IALLU` 缺失。
4. 备选配置项（仍未试）：`ARM64_SME`、`ARM64_PAN`、`SW_TTBR0_PAN`、`USE_LSE_ATOMICS` —— 都在 `__cpu_setup` 早期路径上，按 6.6.118 的值对齐。

---

## 操作手册

### 构建
```bash
cd /var/minis/workspace/dali-k80-uefi/src/repo
git add -A && git commit -m "..." && git push origin main   # 网络抖就重试 3 次
A=***REDACTED***
curl -s -X POST -H "Authorization: Bearer $A" -H "Accept: application/vnd.github+json" \
  -d @/tmp/disp17.json \
  'https://api.github.com/repos/gdkssm/dali-k80-uefi/actions/workflows/build-mainline.yml/dispatches' -w ' disp=%{http_code}\n'
```
> dispatch 的 `inputs` **只能包含 workflow 里现存的 input 名**，多一个字段就 422 `Unexpected inputs provided`。

### 下载 + 打包
```bash
A=...; cd /tmp
id=$(curl -s -H "Authorization: Bearer $A" "https://api.github.com/repos/gdkssm/dali-k80-uefi/actions/runs/<RUNID>/artifacts" \
     | python3 -c "import json,sys;print(json.load(sys.stdin)['artifacts'][0]['id'])")
curl -sL -H "Authorization: Bearer $A" -o aN.zip ".../artifacts/$id/zip"   # 校验 >1MB，否则重下
mkdir aN && (cd aN && unzip -oq ../aN.zip)
gzip -9 -c aN/Image > ImageN.gz
python3 kernel/mkboot.py /var/minis/mounts/Minis/dali-k80-uefi/backup/boot_b_orig_20261129.img ImageN.gz /tmp/boot_b_pN.img
```
原厂模板：`/var/minis/mounts/Minis/dali-k80-uefi/backup/boot_b_orig_20261129.img`（md5 `6c7640b978282acde08ab63907bc603f`）。
**不在 `TMP/` 里**，别去 TMP 找。`mkboot.py` 期望输出 `OK 内核 N + ramdisk 0 (...) < vbmeta 0x1088000`。

### 刷写（必须先问用户，用户回「写」才执行）
```bash
android-shizuku-cli exec "su -c 'dd if=/sdcard/Documents/Minis/TMP/boot_b_pN.img of=/dev/block/by-name/boot_b bs=1M; sync; dd if=/sdcard/Documents/Minis/TMP/misc_b_v2.img of=/dev/block/by-name/misc bs=1M; sync; dd if=/dev/block/by-name/boot_b bs=1M count=64 2>/dev/null | md5sum; dd if=/dev/block/by-name/misc bs=4k 2>/dev/null | md5sum'"
```
写完让用户手动重启。

### 读日志（用户重启并说「读」之后）
```bash
android-shizuku-cli exec "su -c 'D=/data/local/bootlog/latest; cd \$D/raw; f=\$(ls -t *.bin | head -1); od -An -tx1 -v \$f | tr -d \" \\n\" > /sdcard/Documents/Minis/TMP/cN.hex'"
```
然后在沙箱里 `bytes.fromhex(...)` 后按魔数 `DDG21/DDG22/DDG23/DDGNG/DDML/TXVB/TXCP` 找。
console 区 2MB（`0xaec00000~0xaec1ffff`），ring buffer 会滚动，标记必须写在尾部可读区（现在用的 `0xaec3fxxx` 一直有效）。

其他：`dmesg-ramoops-0` md5 自 2026-12-05 12:00 起一直是 `064b6550d3ff7e552ae2dfa6140b158b`，从没写出新 record。A 槽 Android 的日志在 `/data/local/bootlog/latest/previous_boot/aee_bootlog/`（`pl_lk` 要用 `strings` 读）。

---

## 分区基线（恢复用）

| 分区 | md5 |
|---|---|
| `boot_a` | `81c950645831008984f232b05a4350ad` |
| `boot_b` 原厂 | `6c7640b978282acde08ab63907bc603f` |
| `vendor_boot_a` | `13ad7d83cfac00fcffb00425c9735b8b` |
| `vendor_boot_b` | `872d75bb280ce6c96f42878d6cb184b1` |
| `misc` 原厂 | `bde14390e4d79369fdd4acdd6e0a7a16` |
| `misc_b_v2.img` | `adb713ce96446b9eba4f8187af0e2efd` |

内核 Image 头统一：`code0=0xd503201f text_offset=0x0 image_size=0x2780000 flags=0xa magic='ARMd'`。

---

## 历史背景（UFS 阶段，已完成）

更早的 UFS M-PHY 加载顺序问题已在 `notes_ufs_progress.md` 里记录并通过（`ufs-mediatek-mod-ise` + pinctrl→SPMI→PMIC mfd→regulator→DVFSRC 链，多遍全量 insmod + 黑名单 `vcp*`、`bq28z610`，得 `sdc ≈ 492GB`）。当前 7.3 内核尚未到该阶段。

## 2026-12-06 下午（p183–p189）：探针读数不可靠，改用「DDML 二分」

### 结论先说

**ramoops console 环形区不能作为可靠证据通道。** 同一组探针（`marks4` 的 `DDG21/22/23`）在
p188 能读到、p189（只把数据块从 `0xaec3f040` 挪到 `0xaec3f000`）就读不到；`ptdump` 的
`PTDP` 魔数无论放在 `f040`、`1e040` 还是 `f000`，p188/p189 两次都没读到。屏幕之外唯一的
持久通道带随机性，继续在上面堆地址只会得到互相矛盾的读数。

### 已确认的事实（p188）

- `DDG21+0xf0` 读到构建 id `0xfb549b75` → **标记确实是本轮写的**（此前无法区分残留）；
- 因此 `DDG21/22/23` 恒有、`DDGNG` 恒无是可信的：**4K 粒度检查通过**，死在
  `msr sctlr_el1`（开 MMU）之后；
- `faultvec` 路线彻底作废：`.idmap.text` 受链接脚本 4KB 页限制（`ASSERT(<= SZ_4K)`），
  塞不进 2KB 对齐的向量表；而关 MMU 的 handler 必须位于 VA==PA 的段才能继续执行。

### 已排除的假设（累计）

FDT 不合法、加载地址错、UART 瓶颈、4K 粒度不支持、VA_BITS=48、`ARM64_SME`、`ARM64_SVE`
（p186 关掉后行为完全一致，仍无 `DDML`）。

### 新的推进方式：只看 `DDML`

`markkl` 探针在 `start_kernel()` 的 `setup_arch()` 之后写 `DDML`——这是**唯一不需要
猜地址、位置固定、含义明确**的信号：

- 有 `DDML` → 内核进 C 阶段了，问题在更后面；
- 无 `DDML` → 仍死在 `__primary_switched` 之前的那一小段汇编。

所以后续改成「一次改一个 config 开关 → 构建 → 刷 → 看有没有 `DDML`」的二分法，
不再依赖 `ptdump` 的读数。

### 下一批候选（按嫌疑排序）

| 候选 | 6.6.118 取值 | 7.3 现状 | 备选动作 |
|---|---|---|---|
| `CONFIG_ARM64_PAN` | y | 未设 | 打开 |
| `CONFIG_ARM64_SW_TTBR0_PAN` | y | not set | 打开 |
| `CONFIG_ARM64_USE_LSE_ATOMICS` | y | 未设 | 打开 |
| `CONFIG_ARM64_BTI` | 未设 | y | 关掉（`BTI_KERNEL` 关不掉，只能看 BTI 本身） |

### 归档

- `kernel/patch-ptdump.py`：页表转储探针（数据块 `0xaec3f000` + 镜像 `0xaec3f800`，带构建 id）
- `kernel/patch-marks4.py` v5：DDG 标记双份 + 构建 id（`+0xf0`）
- 本轮镜像：`boot_b_p186/p187/p188/p189`（未全部入库，需要时按 commit 重建）

---

# 交接：2026-12-06 深夜（给下一个 AI）

## 一句话现状

主线 7.3 内核能被 LK 加载、能跑进 `primary_entry`、能到 `__enable_mmu` 里
`msr sctlr_el1`（开 MMU），**之后静默停机**，无 printk / 无 panic，AP WDT 复位回落 A 槽。
已排除 8 类假设，目前同时在跑 **10 个并行构建**做二分，等结果即可。

## 今天（12-06）做过什么、得到什么

| 版本 | 内容 | 结果 |
|---|---|---|
| p183 | `faultvec`（.text 版向量） | 有 `TXVB`、无 `TXCP`——但后来发现 handler 关 MMU 后仍在 VA 取指，**必然二次挂死**，`TXCP` 读不到是假阴性 |
| p184/p185 | `faultvec` 挪进 `.idmap.text` | **构建两次失败**：先是段 flags（要 `"a"` 不是 `"ax"`），后是链接脚本硬限制 `ASSERT(__idmap_text_end - (__idmap_text_start & ~(SZ_4K-1)) <= SZ_4K)`——**这条路彻底作废** |
| p186 | 关 `ARM64_SME` + `ARM64_SVE` | 行为不变，仍无 `DDML` |
| p187/p188 | `ptdump`（页表转储）+ marks4 带构建 id | 构建 id 验证成功（`0xfb549b75` 对得上 `fb549b7`）；但 `PTDP` 读不到，`f040`/`1e040` 都被 console 覆盖 |
| p189 | marks4 关、`ptdump` 挪到 `0xaec3f000` | 仍然读不到 `PTDP`（连 DDG 也没有，因为 marks4 关了） |
| p190 | 开 `ARM64_SW_TTBR0_PAN`（对齐 6.6.118） | 仍无 `DDML`，PAN 不是根因 |

## 关键认知：ramoops console 不能当可靠通道

- 我们写的物理地址都在 console 环形区**前 12%**（`0xaec3f000` ≈ 258KB、`0xaec1e000` ≈ 122KB，而 zone 有 2MB）；
- Android 启动后从上次写指针回卷到 0、再往前写，很快就把这段覆盖；
- 所以同一组标记会“这轮能读到、下轮读不到”，**不能据此下结论**；
- 需要一个「地址阶梯」实验来确定哪一段地址不被覆盖（run 121 就是干这个的）。

## 正在跑的 10 个构建（等结果）

### A. config 变体（run 116–120，workflow 已裁剪 DRM/SOUND/MEDIA/BT/WIFI/NFC/IIO/INFINIBAND 以缩短编译）

| run | tune | 假设 |
|---|---|---|
| 116 | `base` | 裁剪后基线 |
| 117 | `lse` | `CONFIG_ARM64_USE_LSE_ATOMICS=y` |
| 118 | `nobti` | `# CONFIG_ARM64_BTI is not set` |
| 119 | `lse_nobti` | 两者叠加 |
| 120 | `pseudo_nmi` | `CONFIG_ARM64_PSEUDO_NMI=y` |

### B. 代码路径变体（run 122–125，跳过 `__primary_switched` 里的早期调用）

| run | tune | 动作 |
|---|---|---|
| 122 | `skip_finalise` | `bl finalise_el2` → nop |
| 123 | `skip_bootmode` | `bl set_cpu_boot_mode_flag` → nop |
| 124 | `skip_inittask` | `init_cpu_task x4,x5,x6` → nop |
| 125 | `skip_all3` | 三个全 nop |

### C. 地址阶梯（run 121）

`patch-marks4.py` 已**改为阶梯探针**（注意：不再写 DDG21/22/23！）：
在 `__primary_switch` 入口用循环把 `"LDR\0" + 槽位号` 写到
`0xaec00000 + i*0x10000`（i=0..63），另在 `0xaec3FF00` 写构建 id。

**判定**：dump 出 console-ramoops 后搜字节 `LDR\0`，紧跟 4 字节是槽位号；
能读到哪些槽位 → 哪些地址段没被覆盖 + pstore 文件偏移与物理地址的映射关系。

## 判定方法（唯一硬指标）

`markkl` 探针在 `start_kernel()` 的 `setup_arch()` 之后写 `DDML`。
**有 `DDML` = 内核进 C 阶段了**；没有 = 仍死在 `__primary_switched` 之前。

## 构建 / 刷机 / 读日志（照做即可）

### 构建
```bash
# 触发（inputs 名必须与 workflow 里现存的一致，多一个就 422）
curl -s -X POST -H "Authorization: Bearer $A" -H 'Accept: application/vnd.github+json' \
 -d '{"ref":"main","inputs":{"dtb":"mt6991-xiaomi-dali","initramfs":"off","rdinit":"/nope",
      "marks4":"off","markkl":"on","nokaslr":"on","faultvec":"off","tune":"base"}}' \
 https://api.github.com/repos/gdkssm/dali-k80-uefi/actions/workflows/build-mainline.yml/dispatches -w '%{http_code}\n'
```

- workflow 里 `tune` 的 9 个选项：`base/lse/nobti/lse_nobti/pseudo_nmi/skip_finalise/skip_bootmode/skip_inittask/skip_all3`
- **ccache key 已带 `hashFiles(workflow, fragment)`**：改 workflow → 全量重编（~40–70 分钟）；
  只改 `kernel/*.py`（探针脚本）→ 命中缓存，约 6–10 分钟。
- 产物：`mainline-Image-mt6991-xiaomi-dali-off`

### 打包
```bash
gzip -9 -c Image > Image.gz
python3 kernel/mkboot.py boot_b_p35.img Image.gz boot_b_pNNN.img
```
（`boot_b_p35.img` 当模板没问题，布局与出厂一致；vbmeta 原位不动）

### 刷机（**先问用户，用户回「写」**）
```bash
adb push boot_b_pNNN.img /data/local/tmp/
adb shell "su -c 'dd if=/data/local/tmp/boot_b_pNNN.img of=/dev/block/by-name/boot_b bs=1M; \
  sync; dd if=/sdcard/Documents/Minis/TMP/misc_b_v2.img of=/dev/block/by-name/misc bs=1M; sync'"
```
- **用户要求：所有要改的分区在一条命令里 dd 完**；不用 fastboot。
- 写完让用户手动重启（除非他明确说「写重启」）。
- `misc_b_v2.img`（`adb713ce…`）在 `/sdcard/Documents/Minis/TMP/`。

### 读日志
```bash
adb shell "su -c 'cp /data/local/bootlog/latest/raw/console_*.bin /data/local/tmp/raw.bin; chmod 644 /data/local/tmp/raw.bin'"
adb pull /data/local/tmp/raw.bin
```
- `/data/local/bootlog/` 是用户写的 bootlog 模块（KSU 模块）：post-fs-data 阶段抓 pstore、
  aee、dropbox，按哈希去重留 5 份；`latest/raw/console_*.bin` 就是 ramoops console 原始快照。
- 设备可直接 `adb`（Windows 上 `E:\platform-tools\adb.exe`），不一定要走 Minis 沙箱。
- 设备重启后 `adb wait-for-device`，再等 ~15 秒抓，太晚会被 Android 日志冲掉。

## 还没试过的假设（下一批候选）

- `CONFIG_ARM64_PTR_AUTH` / `ARM64_EPAN` / `ARM64_RAS_EXTN` / `ARM64_AMU_EXTN`
- `finalise_el2` 内部（VHE/NVHE 相关，`CONFIG_ARM64_VHE`）
- 关掉 `CONFIG_ARM64_BTI_KERNEL` 需要改 defconfig（有 `default y`，merge_config 后 olddefconfig 会还原）

## 踩过的坑（别再踩）

1. init 脚本不能带 UTF-8 BOM（内核报 `Failed to execute /init (error -8)`）；
2. `/dev/kmsg` 单条写入 >1KB 会被丢弃，长列表要切片；
3. `.idmap.text` 有 4KB 页硬限制（链接期 `ID map text too big or misaligned`）；
4. 关 MMU 的异常 handler 必须放在 VA==PA 的段，否则 PC 取指即挂；
5. `git push` 在本机直连 github.com 不通，用 GitHub Git Data API（blobs→trees→commits→refs）；
6. PowerShell 里 `${{...}}` 会被解析成变量，编辑 YAML 要用 Python 脚本。
