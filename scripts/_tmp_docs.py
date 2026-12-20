# -*- coding: utf-8 -*-
"""一次性：把文档里指向源码目录的 Drive/ 改成 Lib/。

带文件名的旧扁平路径（Drive/Source/ov7670.c）按文件名索引映射到 Lib/<层次>/...，
不带文件名的目录提及（Drive/、Drive/Include）整体改成 Lib/。
PROJECT.md 里新写的「历史沿革」段保留 Drive/ 原名。
"""
import io
import os
import re

ROOT = "."


def lib_index():
    idx = {}
    for base, dirs, files in os.walk(os.path.join(ROOT, "Lib")):
        for fn in files:
            if fn.endswith((".c", ".h")):
                idx.setdefault(fn, os.path.relpath(os.path.join(base, fn), ROOT).replace("\\", "/"))
    return idx


IDX = lib_index()


def remap(text):
    stats = {"file": 0, "dir": 0, "miss": 0}

    def by_name(m):
        fn = m.group(2)
        new = IDX.get(fn)
        if not new:
            stats["miss"] += 1
            return m.group(0)
        stats["file"] += 1
        return new

    text = re.sub(r"Drive/(?:Include|Source)/([\w.\-]+\.(?:c|h))", by_name, text)
    n = text.count("Drive/")
    text = text.replace("Drive/", "Lib/")
    stats["dir"] = n
    return text, stats


# PROJECT.md：保护区 = 新的「Lib/ 与 Code/ 目录结构」一节
p = "PROJECT.md"
t = io.open(p, encoding="utf-8", newline="").read()
mark = "## Lib/ 与 Code/ 目录结构"
end = "## 验证入口"
head, rest = t.split(mark, 1)
section, tail = rest.split(end, 1)
tail, s = remap(tail)
print("PROJECT.md 保护区外：文件名映射 %(file)d，目录提及 %(dir)d，未命中 %(miss)d" % s)
assert s["miss"] == 0, "有映射不到的文件名，检查 Lib/ 目录"
io.open(p, "w", encoding="utf-8", newline="").write(head + mark + section + end + tail)

for path in ["README.md", "tasks/AT8236电机驱动.md", "tasks/enable-v3-workflow.md",
             "tasks/OV7670-50FPS实验.md", "tasks/驱动分层与新增外设.md"]:
    t = io.open(path, encoding="utf-8", newline="").read()
    t, s = remap(t)
    print("%-32s 文件名映射 %(file)d，目录提及 %(dir)d，未命中 %(miss)d" % (path, s))
    io.open(path, "w", encoding="utf-8", newline="").write(t)
