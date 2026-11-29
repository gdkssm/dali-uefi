#!/usr/bin/env python3
"""通过 GitHub Git Data API 创建私有仓库并上传文件（绕过 github.com 被墙的问题）。

用法:
  python push_to_github.py --repo dali-k80-uefi --message "update" [--dry]

token 从环境变量 GH_TOKEN 读取，避免写进命令行。
"""
import base64
import json
import os
import sys
import urllib.request
import urllib.error

API = 'https://api.github.com'
OWNER = 'yo-www'
TOKEN = os.environ.get('GH_TOKEN', '')
WORK = r'C:\Users\Administrator\Documents\ls'

# 允许上传的文件（相对 WORK 的路径），按需增删
INCLUDE_DIRS = [
    '_bundle/probe',
    '_bundle/logs',
    '_bundle/linux',
]
INCLUDE_EXT = {'.py', '.sh', '.md', '.txt', '.json', '.gz', '.cfg', '.conf', '.c', '.h'}
EXCLUDE_NAMES = {
    'cert.pem', 'key.pem',
}
# 单文件上限 8MB（GitHub blobs 上限 100MB，但太大没意义）
MAX_SIZE = 8 * 1024 * 1024


def api(method, path, payload=None):
    url = API + path
    data = json.dumps(payload).encode() if payload is not None else None
    req = urllib.request.Request(url, data=data, method=method)
    req.add_header('Authorization', 'token ' + TOKEN)
    req.add_header('Accept', 'application/vnd.github+json')
    req.add_header('User-Agent', 'dsh-agent')
    if data:
        req.add_header('Content-Type', 'application/json')
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            body = r.read().decode()
            return r.status, (json.loads(body) if body.strip() else None)
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode()[:500]


def ensure_repo(repo):
    st, body = api('GET', f'/repos/{OWNER}/{repo}')
    if st == 200:
        print(f'repo exists: {OWNER}/{repo} (private={body.get("private")})')
        return True
    print(f'repo not found ({st}), creating private repo...')
    st, body = api('POST', '/user/repos', {
        'name': repo,
        'private': True,
        'auto_init': False,
        'description': 'Redmi K80 Ultra (dali/MT6991) UEFI/Linux dual-boot research notes',
    })
    if st not in (200, 201):
        print('create failed:', st, body)
        return False
    print('created:', body.get('html_url'))
    # GitHub 不允许在完全空的仓库里建 blob（409），先提交一个文件初始化
    st, body = api('PUT', f'/repos/{OWNER}/{repo}/contents/README.md', {
        'message': 'init',
        'content': base64.b64encode(b'# dali-k80-uefi\n\ninit\n').decode(),
    })
    print('init commit:', st)
    return True


ROOT_FILES = ['README.md']


def collect():
    out = []
    for f in ROOT_FILES:
        full = os.path.join(WORK, f)
        if os.path.isfile(full) and os.path.getsize(full) <= MAX_SIZE:
            out.append((f, full))
    for d in INCLUDE_DIRS:
        root = os.path.join(WORK, d.replace('/', os.sep))
        if not os.path.isdir(root):
            continue
        for dirpath, _, files in os.walk(root):
            for f in files:
                full = os.path.join(dirpath, f)
                rel = os.path.relpath(full, WORK).replace(os.sep, '/')
                ext = os.path.splitext(f)[1].lower()
                if ext not in INCLUDE_EXT:
                    continue
                if f in EXCLUDE_NAMES:
                    continue
                sz = os.path.getsize(full)
                if sz > MAX_SIZE:
                    print(f'  skip (too big {sz//1024}KB): {rel}')
                    continue
                out.append((rel, full))
    return sorted(out)


def main():
    args = sys.argv[1:]
    repo = 'dali-k80-uefi'
    msg = 'update from DSH session'
    dry = '--dry' in args
    if '--repo' in args:
        repo = args[args.index('--repo') + 1]
    if '--message' in args:
        msg = args[args.index('--message') + 1]
    if not TOKEN:
        print('GH_TOKEN not set')
        return 1

    files = collect()
    print(f'{len(files)} files selected')
    if dry:
        for rel, full in files:
            print(f'  {os.path.getsize(full):>9}  {rel}')
        return 0

    if not ensure_repo(repo):
        return 1

    # 上传 blob
    tree = []
    for rel, full in files:
        with open(full, 'rb') as f:
            content = base64.b64encode(f.read()).decode()
        st, body = api('POST', f'/repos/{OWNER}/{repo}/git/blobs',
                       {'content': content, 'encoding': 'base64'})
        if st not in (200, 201):
            print(f'  blob FAILED {rel}: {st} {body}')
            continue
        tree.append({'path': rel, 'mode': '100644', 'type': 'blob', 'sha': body['sha']})
        print(f'  ok {rel}')

    if not tree:
        print('no blobs uploaded')
        return 1

    st, body = api('POST', f'/repos/{OWNER}/{repo}/git/trees', {'tree': tree})
    if st not in (200, 201):
        print('tree failed:', st, body)
        return 1
    tree_sha = body['sha']

    # 找已有分支作为父提交
    parents = []
    st, body = api('GET', f'/repos/{OWNER}/{repo}/git/ref/heads/main')
    if st == 200:
        parents = [body['object']['sha']]
        print('parent commit:', parents[0][:12])

    st, body = api('POST', f'/repos/{OWNER}/{repo}/git/commits',
                   {'message': msg, 'tree': tree_sha, 'parents': parents})
    if st not in (200, 201):
        print('commit failed:', st, body)
        return 1
    commit_sha = body['sha']
    print('commit:', commit_sha)

    if parents:
        st, body = api('PATCH', f'/repos/{OWNER}/{repo}/git/refs/heads/main',
                       {'sha': commit_sha, 'force': True})
    else:
        st, body = api('POST', f'/repos/{OWNER}/{repo}/git/refs',
                       {'ref': 'refs/heads/main', 'sha': commit_sha})
    print('ref update:', st)
    print(f'done -> https://github.com/{OWNER}/{repo}')
    return 0


if __name__ == '__main__':
    sys.exit(main())
