# -*- coding: utf-8 -*-
"""List live files that still carry a template vendor signature.

Skips the agent/ process-artifact tree and third-party reference trees. Run from the
repository root: python scripts/check_author_signature.py
"""
import os

# agent/ 下是历史快照（含带卖家水印的旧源码），不算"活文件"，整棵跳过
SKIP_DIRS = {'.git', '__pycache__', 'agent'}
SKIP_DIR_PREFIX = ('.codex_', '.removed_', 'seekfree_tc264')
CHECKS = {
    'vendor_name': '\u9e7f\u5c0f\u73ed',
    'vendor_wechat': '19949278543',
    'vendor_board': 'LXB407',
    'user_author': '\u6ca7\u6d77\u4e00\u7c9f',
    'user_school': '\u4e2d\u56fd\u6d77\u6d0b\u5927\u5b66',
}

rows = []
for root, dirs, files in os.walk('.'):
    dirs[:] = [d for d in dirs
               if d not in SKIP_DIRS and not d.startswith(SKIP_DIR_PREFIX)]
    for name in sorted(files):
        if name.endswith(('.exe', '.hex', '.o', '.axf', '.png', '.pyc')):
            continue
        path = os.path.join(root, name)
        try:
            data = open(path, 'rb').read()
        except OSError:
            continue
        text = None
        for enc in ('gbk', 'utf-8'):
            try:
                text = data.decode(enc)
                break
            except UnicodeDecodeError:
                continue
        if text is None:
            continue
        found = {key: text.count(token) for key, token in CHECKS.items() if text.count(token)}
        if found:
            rows.append((path, found))

for path, found in sorted(rows):
    flags = ' '.join('%s=%d' % (k, v) for k, v in sorted(found.items()))
    print('%-44s %s' % (path, flags))
print('---- files with signature markers: %d' % len(rows))
