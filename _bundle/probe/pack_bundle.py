#!/usr/bin/env python3
"""把本轮所有资料 + 完整对话记录打包成 zip。

- 导出 session.v4.jsonl.zstd -> 可读的 session_transcript.md + 原始 jsonl
- 收集 docs / scripts / payload / chat / 日志摘要
- 生成 README.md 与 MD5SUMS.txt
"""
import hashlib
import json
import os
import shutil
import zipfile
import zstandard

ROOT = r'C:\Users\Administrator\Documents\ls'
SRC = os.path.join(ROOT, '_bundle')
STAGE = os.path.join(ROOT, 'dali_uefi_bundle_20261128')
ZIP = os.path.join(ROOT, 'dali_uefi_bundle_20261128.zip')
SESS = (r'C:\Users\Administrator\.dsh\sessions\--C-Users-Administrator-Documents-ls--'
        r'\session-30d3e105-053f-477e-bd8c-1d5e4be64e26\session.v4.jsonl.zstd')

TOOL_ARG_LIMIT = 300
TOOL_RESULT_LIMIT = 1200


def read_session():
    with open(SESS, 'rb') as f:
        raw = zstandard.ZstdDecompressor().stream_reader(f).read()
    return raw


def export_transcript(raw, out_md, out_jsonl):
    open(out_jsonl, 'wb').write(raw)
    lines = []
    lines.append('# dali UEFI 探针 —— 完整对话记录\n')
    lines.append('来源：`%s`\n' % os.path.basename(SESS))
    n_user = n_asst = 0
    for blob in raw.split(b'\n'):
        if not blob.strip():
            continue
        r = json.loads(blob)
        t = r.get('type')
        d = r.get('data') or {}
        if t == 'user/message':
            text = '\n'.join(c.get('text', '') for c in d.get('content', [])
                             if c.get('type') == 'text')
            if not text.strip():
                continue
            noise = ('Current runtime context', '<system-reminder>', 'A skill is a reusable set',
                     'Time sampled while preparing', '# Tools', 'You are an AI agent powered by')
            if any(k in text for k in noise) or text.strip().startswith('<'):
                continue
            n_user += 1
            lines.append('\n---\n\n## 👤 用户\n\n' + text.strip() + '\n')
        elif t == 'assistant/message':
            msg = d.get('message') or {}
            text = '\n'.join(c.get('text', '') for c in msg.get('content', [])
                             if c.get('type') == 'text')
            if not text.strip():
                continue
            n_asst += 1
            lines.append('\n## 🤖 助手\n\n' + text.strip() + '\n')
        elif t == 'tool/call':
            args = d.get('arguments') or ''
            try:
                a = json.loads(args)
                brief = a.get('command') or a.get('description') or a.get('file_path') or args
            except Exception:
                brief = args
            brief = str(brief).replace('\n', ' ')[:TOOL_ARG_LIMIT]
            lines.append('\n> **调用 `%s`**：%s\n' % (d.get('name'), brief))
        elif t == 'tool/result':
            msg = d.get('message') or {}
            text = '\n'.join(c.get('text', '') for c in msg.get('content', [])
                             if c.get('type') == 'text')
            text = text.strip()
            if not text:
                continue
            if len(text) > TOOL_RESULT_LIMIT:
                text = text[:TOOL_RESULT_LIMIT] + '\n…（截断）'
            lines.append('\n```\n' + text + '\n```\n')
    open(out_md, 'w', encoding='utf-8').write('\n'.join(lines))
    return n_user, n_asst


def cp(src, dst_dir):
    if not os.path.exists(src):
        return False
    os.makedirs(dst_dir, exist_ok=True)
    shutil.copy2(src, os.path.join(dst_dir, os.path.basename(src)))
    return True


def main():
    if os.path.exists(STAGE):
        shutil.rmtree(STAGE)
    dirs = {k: os.path.join(STAGE, k) for k in ('docs', 'scripts', 'payload', 'chat', 'logs')}
    for d in dirs.values():
        os.makedirs(d, exist_ok=True)

    # docs
    for f in ('findings.md', 'bootshim_plan.md'):
        cp(os.path.join(SRC, 'probe', f), dirs['docs'])
    for f in ('feasibility.md', 'lk_analysis.md', 'probe_review.md', 'github_survey.md'):
        cp(os.path.join(SRC, 'uefi_dali', 'notes', f), dirs['docs'])
    cp(os.path.join(SRC, 'uefi_dali', 'README.md'), dirs['docs'])
    os.rename(os.path.join(dirs['docs'], 'README.md'),
              os.path.join(dirs['docs'], 'original_README.md'))

    # scripts
    for f in os.listdir(os.path.join(SRC, 'probe')):
        if f.endswith(('.py', '.sh', '.ps1')):
            cp(os.path.join(SRC, 'probe', f), dirs['scripts'])
    for f in os.listdir(os.path.join(SRC, 'uefi_dali', 'scripts')):
        cp(os.path.join(SRC, 'uefi_dali', 'scripts', f), dirs['scripts'])

    # payload
    for f in os.listdir(os.path.join(SRC, 'probe')):
        if f.startswith('Image_') or f.endswith(('.gz', '.lz4')):
            cp(os.path.join(SRC, 'probe', f), dirs['payload'])
    cp(os.path.join(SRC, 'uefi_dali', 'images', 'probe.bin'), dirs['payload'])
    cp(os.path.join(SRC, 'uefi_dali', 'images', 'Image_probe'), dirs['payload'])

    # chat（上一轮对话）
    for f in os.listdir(os.path.join(SRC, 'uefi_dali', 'chat')):
        cp(os.path.join(SRC, 'uefi_dali', 'chat', f), dirs['chat'])

    # 日志摘要
    import make_digest
    for name in ('expdb_after_gzip.img', 'expdb_stock.img'):
        p = os.path.join(SRC, 'logs', name)
        if os.path.exists(p):
            make_digest.digest(p, os.path.join(dirs['logs'], name.replace('.img', '_digest.txt')))

    # 本轮对话
    raw = read_session()
    n_user, n_asst = export_transcript(raw,
                                       os.path.join(STAGE, 'session_transcript.md'),
                                       os.path.join(STAGE, 'session_raw.jsonl'))

    # README
    readme = f'''# dali UEFI 探针资料包（2026-11-28）

设备：Redmi K80 Ultra / dali / MT6991，Android 17，A 槽，BL 已解锁（orange）。

## 一句话结论

`fastboot boot` 被 LK 禁用；但**把 gzip 压缩的 arm64 载荷当作内核刷进 boot 分区，LK 会解压并跳转执行**。
后续 BootShim/UEFI 必须处理 31 s 看门狗，并且无法直接用 GOP 上屏（DSI command mode）。

## 目录

| 目录 | 内容 |
|---|---|
| `docs/` | findings.md（实测报告）、bootshim_plan.md（适配方案）、早期分析笔记 |
| `scripts/` | gen_probe.py（探针生成器，带 v1 自校验）、mkboot.py（打包）、日志检索工具 |
| `payload/` | 各版 1 MiB 载荷 + gzip/lz4 容器样例 |
| `logs/` | expdb（LK 启动日志）关键行摘要 |
| `chat/` | 2026-11-25~28 上一轮对话（session_readable.md / session_raw.json） |
| `session_transcript.md` | **本轮完整对话**（{n_user} 条用户消息 / {n_asst} 条助手回复，含工具调用） |
| `session_raw.jsonl` | 本轮原始事件流 |

## 已验证的探针链路

| 能力 | 结论 |
|---|---|
| LK 接受自定义载荷并跳转 | ✅ 载荷**必须 gzip**（裸 Image / LZ4 → `panic: No magic number of compression`） |
| 载荷长期存活 | ✅ `*(u32*)0x1C010008 = 0x1971` 喂狗，31 s 超时解除 |
| 异常级 | ✅ **EL1**（LK 在 EL1 交接，GZ 占 EL2） |
| PSCI SYSTEM_RESET | ✅ 生效 |
| 屏幕输出 | ❌ DSI command mode（`o12_42_02_0a_dsc_cmd`），写显存不刷新 |
| pstore / 内存留证 | ❌ 本机不可用（内核自己也不产生 `console-ramoops-0`） |

## 关键数字

- 看门狗：`watchdog@1c010000`，timeout 31 s
- 面板：`o12_42_02_0a_dsc_cmd`（DSI command mode + DSC）
- framebuffer：`0xFC990000`，56.9 MB（旧笔记的 0x99FC0000 是字节序读错）
- ramoops：`0xaec00000`，4.06 MB，ecc=0

## 重新生成 boot 镜像

```
python scripts/gen_probe.py selftest payload/probe.bin   # 先验证编码器
python scripts/gen_probe.py v5 payload/Image_x            # 生成载荷
gzip -9 payload/Image_x                                    # 必须 gzip！
python scripts/mkboot.py newsys_boot.img Image_x.gz out.img
```

裸 `Image` 或自造 LZ4 流会让 LK `panic: No magic number of compression is found!`。

## 恢复纪律

`fastboot flash boot_a backup\\boot_a_orig.img`（备份未入包，md5 见 docs/findings.md）。
A 槽被标记 successful 后 LK 会无限重试，不自动进 fastboot，必须「电源+音量下」。
'''
    open(os.path.join(STAGE, 'README.md'), 'w', encoding='utf-8').write(readme)

    # MD5
    sums = []
    for dirpath, _, files in os.walk(STAGE):
        for f in sorted(files):
            p = os.path.join(dirpath, f)
            rel = os.path.relpath(p, STAGE)
            h = hashlib.md5(open(p, 'rb').read()).hexdigest()
            sums.append('%s  %s' % (h, rel))
    open(os.path.join(STAGE, 'MD5SUMS.txt'), 'w', encoding='utf-8').write('\n'.join(sums) + '\n')

    # zip
    if os.path.exists(ZIP):
        os.remove(ZIP)
    with zipfile.ZipFile(ZIP, 'w', zipfile.ZIP_DEFLATED, compresslevel=9) as z:
        for dirpath, _, files in os.walk(STAGE):
            for f in files:
                p = os.path.join(dirpath, f)
                z.write(p, os.path.relpath(p, STAGE))
    size = os.path.getsize(ZIP)
    count = sum(len(f) for _, _, f in os.walk(STAGE))
    print('zip  : %s' % ZIP)
    print('size : %.2f MB' % (size / 1048576))
    print('files: %d' % count)
    print('chat : %d user / %d assistant messages' % (n_user, n_asst))


if __name__ == '__main__':
    main()
