# -*- coding: utf-8 -*-
"""
[已失效 2026-09-18] 本脚本里的 ..\Drive\Source\... 路径已不存在（Drive/ 已改名为按外设分层的 Lib/）。重建 Keil 工程分组与头文件路径请统一用 scripts/sync_lib_groups.py，直接跑本脚本会把工程指回旧路径。

从 Keil 工程（Project/STM32F407.uvprojx）中移除指定的文件条目。

背景：本机 UV4 命令行批处理不可用（见 PROJECT.md），无法用命令行管理工程文件，
因此用本脚本按文件名删除对应的 <File> 节点。

用法：
    python scripts/remove_project_files.py Camera_Test.c Camera_Test.h
    python scripts/remove_project_files.py --check Camera_Test.c
"""
import io
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PROJ = os.path.join(ROOT, "Project", "STM32F407.uvprojx")

FILE_BLOCK = re.compile(
    r"[ \t]*<File>\s*<FileName>([^<]+)</FileName>.*?</File>\r?\n",
    re.S,
)


def main(argv):
    args = [a for a in argv[1:] if not a.startswith("--")]
    check_only = "--check" in argv

    if not args:
        print(__doc__)
        return 1

    with io.open(PROJ, encoding="utf-8", newline="") as f:
        text = f.read()

    try:
        import xml.etree.ElementTree as ET
        ET.fromstring(text)
    except Exception as exc:
        print("XML 非法，已中止: %s" % exc)
        return 1

    removed = []
    for name in args:
        def drop(m):
            if m.group(1) == name:
                removed.append(name)
                return ""
            return m.group(0)
        text = FILE_BLOCK.sub(drop, text)

    if not removed:
        print("工程中未找到指定文件，未修改")
        return 0

    for n in removed:
        print("  [DEL] %s" % n)

    if check_only:
        print("(--check 模式，未写入)")
        return 0

    try:
        ET.fromstring(text)
    except Exception as exc:
        print("删除后 XML 非法，未写入: %s" % exc)
        return 1

    with io.open(PROJ, "w", encoding="utf-8", newline="") as f:
        f.write(text)
    print("已写入 %s" % PROJ)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
