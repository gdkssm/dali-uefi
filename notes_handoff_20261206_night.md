## 🔴 2026-12-06 23:35 —— 最新状态（本轮结束，交接给下一位）

### 一句话
崩点已被打点**实测定位**到 `__cpu_setup`，不再是"`msr sctlr_el1` 之后模糊窗口"。`arm64.nohafdbs` 假说**不成立**（见下）。p227 对照实验已派发、未验证。

### 已实测的崩点（p226，run 47666227649，Image `19ff34c0`，boot `f12e20a7`）
```
dump 里 ALDS 命中 14 份，全部 step=3
marks4 阶梯（LDR\0）：0 份
misc：写前 _b/0x9e → 读时 _a/0x9f  ⇒ LK 确实启动过 B、失败、回落并改写 misc
```
`primary_entry → __pi_create_init_idmap → init_kernel_el` 全过，**死在 `bl __cpu_setup` 里**（S3 与 `__primary_switch` 之间只有 `mov x20,x0` / `bl __cpu_setup` / `b __primary_switch`）。

### 为什么放弃 `arm64.nohafdbs` 路线
`arm64.nohafdbs` 是 `early_param`，在 `setup_arch` 里才解析；崩点在 `__cpu_setup`，比它早几百条指令，**参数那时根本没被读**。所以"p225/p226 崩得更早"不能用它解释，继续沿它加实验就是在错误假设上叠轮次。

### p227（已派发，未验证）—— 对照实验
- 提交 `9e360e2`，run `47667386565`（dispatch 载荷 `/tmp/disp226.json` 同样可用）
- 改动：①去掉了 `CONFIG_CMDLINE` 里的 `arm64.nohafdbs`；②stepmark 扩到 S4/S5/S6
```
S1 primary_entry 入口          S4 __primary_switch 首指令
S2 __pi_create_init_idmap 后   S5 __cpu_setup 入口   (arch/arm64/mm/proc.S)
S3 init_kernel_el 之后         S6 __cpu_setup 尾部（mov_q INIT_SCTLR 之后、ret 之前）
```
读法：dump 里搜 hex `414c4453`（magic "ALDS"），紧随 4 字节 = 被写到过的最大 step。
三种结果对应结论：
1. 出现 S4+ / `CLR0` → 崩点回到 p224 位置 ⇒ 前移确由 nohafdbs 引起（才值得追）；
2. 仍只到 S3 → 与 nohafdbs 无关，是构建/其它改动引起，nohafdbs 路线作废；
3. 停在 S6 之前（有 S5 无 S6）→ 锁死 `__cpu_setup` 内部，下一步直接读它写的 TCR/MAIR。

### 打点通道（重要，踩过坑）
- 探针写 `0xAEC01000` 起、步长 `0x20000`、各 15 份副本；每份 = magic `ALDS` + step 两个 32 位字。
- `marks4` 阶梯：`0xAEC00100` 起、步长 `0x10000`、64 槽，magic `LDR\0` + build id。
- ⚠️ **console-ramoops 只有 2MB，Android 开机约 4.5 分钟就整环覆盖**。回 A 后要**尽快读**（p223 uptime 39s、p224 183s 都拿到了数据；本次 277s/113s 读就全没了）。
- `pmsg-ramoops-0` 只有 547 字节，**不能当备用通道**；`/dev/mem` 不存在，无法直接读物理内存。

### 判断"B 是否真被启动"的唯一可靠证据
`dd if=/dev/block/by-name/misc bs=1M | od -An -tx1 -j 2048 -N 16`
```
_b 版本：5f 61 00 00 42 43 41 42 01 02 00 00 9e 00 00 00   (adb713ce…)
后：     5f 61 00 00 42 43 41 42 01 02 00 00 9f 00 00 00   (1e2cb9a8…)
```
priority `0x9e→0x9f` 且 slot 回 `_a` ⇒ LK 试过 B、失败、回落。**别用 dump 有无打点判断 B 是否被启动。**

### CI 结构（2026-12-06 精简）
`0691b7a` 把 17 个 step 合并成 8 个，脚本全部保留、逻辑不变：
```
setup (deps + clone upstream + install dali dts)
probes (tune-skip + marks4 + stepmark + markkl + mmutest(可选) + 7 个 fix/探针 + dodge initcall)
initramfs / config(+verify dtb) / ccache / build / check
```
`patch-stepmark.py` 现在同时打 `arch/arm64/kernel/head.S`（S1~S4）和 `arch/arm64/mm/proc.S`（S5/S6），无参数调用。

### 本轮镜像 / md5
```
p223  boot fa20d579  （首刷漏 gzip，未进 B；重打后进 B）
p224  boot 73492228  Image 857fbe27  sctlr=34f4d99d ttbr1=8139f000，tlbi 后照旧 AF fault
p225  boot 6a54dfa8  Image d325e27c  加 nohafdbs + 读 ID_AA64MMFR（无打点数据，被覆盖）
p226  boot f12e20a7  Image 19ff34c0  打点 S1/S2/S3 → 落在 __cpu_setup
p227  已派发  9e360e2 / run 47667386565（未取镜像，未刷写）
```

### 用户定稿的操作规则（必须遵守）
1. 每次分区写入前单独确认，一次确认只对一次写入生效；重打包/换镜像后必须重新确认。
2. `lk_a`/`lk_b` 永不写；A 槽只跑 Android；实验只碰 `boot_b`/`vendor_boot_b`/`init_boot_b`/`misc`；`vbmeta_b` 保持签名版。
3. 不主动重启；写 misc 后提示用户立刻重启；重启后 misc 只读。
4. 回复简短：先结论后下一步；用户说「查」/「读」才查。
5. 省钱模式：不在脚本里 sleep 轮询等构建（用 `delay` 或干脆等用户）。
6. 不手动取消旧构建，直接 dispatch 新的。
7. 打包必须 gzip（kern_size 必须远小于 `0x1088000`，否则 mkboot 会搬 vbmeta、LK 判 header 无效）。
8. 只抽关键行（rg），不把大输出塞进上下文。

### 常用命令
```bash
# 取镜像打包
ID=$(curl -s -H "Authorization: Bearer $A" ".../actions/runs/<RUN>/artifacts" | python3 -c "import json,sys;print(json.load(sys.stdin)['artifacts'][0]['id'])")
curl -sL -H "Authorization: Bearer $A" ".../actions/artifacts/$ID/zip" -o a.zip && unzip -oq -d a a.zip
gzip -9 -c a/Image > Image.gz
python3 kernel/mkboot.py /var/minis/mounts/Minis/dali-k80-uefi/backup/boot_b_orig_20261129.img Image.gz out.img

# 推到设备（挂载点只读时）
P=/data/user/0/com.openminis.app/files/minis-sessions/<sid>/workspace/out.img
android-shizuku-cli exec "su -c 'cp $P /sdcard/Documents/Minis/TMP/boot_b_pNNN.img'"

# 读 dump
android-shizuku-cli exec "su -c 'od -An -tx1 -v /data/local/bootlog/latest/raw/console_*.bin'"
```

---

