#!/usr/bin/env python3
"""按前缀裁剪 GitHub Actions 缓存。

规则（对某个 prefix 单独计算）：
  - 按创建时间从新到旧排序
  - 最多保留 --keep 份
  - 且保留的累计体积不超过 --budget-mb（最新的那份无论多大都先保留）
这样总量永远压在 10 GB 仓库上限之下，避免 GitHub 用 LRU 把源树缓存挤掉。

用法： python3 trim_caches.py kleaflocal-v1 --keep 2 --budget-mb 9000
环境： GH_TOKEN、GITHUB_REPOSITORY
"""
import argparse
import json
import os
import sys
import urllib.request

API = "https://api.github.com"
TOKEN = os.environ.get("GH_TOKEN") or os.environ.get("GITHUB_TOKEN")
REPO = os.environ.get("GITHUB_REPOSITORY")


def call(path, method="GET"):
    req = urllib.request.Request(
        API + path,
        method=method,
        headers={
            "Authorization": "Bearer " + (TOKEN or ""),
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
        },
    )
    with urllib.request.urlopen(req, timeout=60) as r:
        body = r.read()
    return json.loads(body) if body else {}


def list_caches():
    out, page = [], 1
    while True:
        d = call(f"/repos/{REPO}/actions/caches?per_page=100&page={page}")
        items = d.get("actions_caches", [])
        out += items
        if len(items) < 100:
            return out
        page += 1


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("prefix")
    ap.add_argument("--keep", type=int, default=2)
    ap.add_argument("--budget-mb", type=int, default=9000)
    a = ap.parse_args()

    caches = [c for c in list_caches() if c["key"].startswith(a.prefix)]
    caches.sort(key=lambda c: c["created_at"], reverse=True)
    print(f"[trim] {len(caches)} 份 {a.prefix}* 缓存")

    kept_mb, keep_n, drop = 0.0, 0, []
    for c in caches:
        mb = c["size_in_bytes"] / 1048576.0
        if keep_n == 0 or (keep_n < a.keep and kept_mb + mb <= a.budget_mb):
            kept_mb += mb
            keep_n += 1
            print(f"[trim] keep   {c['key']} {mb:.0f} MB")
        else:
            drop.append(c)

    for c in drop:
        try:
            call(f"/repos/{REPO}/actions/caches/{c['id']}", method="DELETE")
            print(f"[trim] delete {c['key']}")
        except Exception as e:  # noqa: BLE001
            print(f"[trim] delete {c['key']} failed: {e}", file=sys.stderr)

    print(f"[trim] 保留 {keep_n} 份，共 {kept_mb:.0f} MB（预算 {a.budget_mb} MB）")


if __name__ == "__main__":
    main()
