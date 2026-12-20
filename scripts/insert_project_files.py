# -*- coding: utf-8 -*-
"""
[已失效 2026-09-18] 本脚本里的 ..\Drive\Source\... 路径已不存在（Drive/ 已改名为按外设分层的 Lib/）。重建 Keil 工程分组与头文件路径请统一用 scripts/sync_lib_groups.py，直接跑本脚本会把工程指回旧路径。
把缺失的源文件按 Keil 原生格式插进 uvprojx 的指定分组（纯文本插入）。

为什么不直接用 scripts/add_project_files.py：
    那个脚本用 ElementTree 序列化整个工程，会把 <Tag></Tag> 全部改写成 <Tag />、
    并丢掉新增 <File> 的缩进，diff 里出现上百行纯格式噪声。
    本脚本只做文本插入，工程其余部分逐字节不动，diff 只包含真正新增的文件。

用法：python scripts/insert_project_files.py --group Drive <相对路径> [<相对路径> ...]
      python scripts/insert_project_files.py --group Drive --check
"""
import io
import os
import re
import sys
import xml.etree.ElementTree as ET

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PROJ = os.path.join(ROOT, "Project", "STM32F407.uvprojx")

I_FILE = " " * 10
I_PROP = " " * 12


def file_type(name):
    if name.endswith((".s", ".S")):
        return 2
    if name.endswith((".h", ".conf")):
        return 5
    return 1


def block(path):
    name = path.replace("/", "\\").split("\\")[-1]
    return (
        "%s<File>\n" % I_FILE
        + "%s<FileName>%s</FileName>\n" % (I_PROP, name)
        + "%s<FileType>%d</FileType>\n" % (I_PROP, file_type(name))
        + "%s<FilePath>%s</FilePath>\n" % (I_PROP, path)
        + "%s</File>\n" % I_FILE
    )


def main(argv):
    if "--group" not in argv:
        print(__doc__)
        return 1
    group = argv[argv.index("--group") + 1]
    paths = [a for a in argv[1:] if a not in ("--group", group, "--check")]
    check_only = "--check" in argv

    text = io.open(PROJ, encoding="utf-8", newline="").read()
    nl = "\r\n" if "\r\n" in text else "\n"
    text = text.replace("\r\n", "\n")

    root = ET.fromstring(text)
    groups = root.find("Targets/Target/Groups")
    existing = set()
    for g in groups:
        for f in g.find("Files").findall("File"):
            existing.add(f.findtext("FilePath"))

    missing = []
    for p in paths:
        rel = p.replace("/", "\\")
        if not rel.startswith("..\\"):
            rel = "..\\" + rel
        missing.append(rel)

    todo = [p for p in missing if p not in existing]
    print("分组 %s：待插入 %d 个，已在工程中 %d 个" % (group, len(todo), len(missing) - len(todo)))
    for p in todo:
        print("  [ADD ] %s" % p)
    if check_only or not todo:
        print("(--check 或无变化，未写入)")
        return 0

    anchor_name = "<GroupName>%s</GroupName>" % group
    idx = text.find(anchor_name)
    if idx < 0:
        print("!! 工程中没有分组 %s" % group)
        return 1
    if text.find(anchor_name, idx + 1) >= 0:
        print("!! 分组名 %s 出现多次，拒绝猜测位置" % group)
        return 1
    close = text.find("</Files>", idx)
    if close < 0:
        print("!! 分组 %s 里找不到 </Files>" % group)
        return 1
    line_start = text.rfind("\n", 0, close) + 1
    close_indent = text[line_start:close]

    for p in todo:
        os.path.isfile(os.path.join(ROOT, p.replace("\\", os.sep)[3:])) or \
            print("  [WARN] 磁盘上不存在：%s" % p)

    text = text[:line_start] + "".join(block(p) for p in todo) + close_indent + text[close:]

    # 写回前复验：XML 合法，且 <File> 都在 <Files> 里
    chk = ET.fromstring(text.replace("\n", nl))
    cg = chk.find("Targets/Target/Groups")
    total = 0
    for g in cg:
        if g.findall("File") or g.find("Files") is None:
            print("!! 结构异常，未写入")
            return 1
        total += len(g.find("Files").findall("File"))
    print("结构校验通过：%d 个组、%d 个文件" % (len(list(cg)), total))

    if nl != "\n":
        text = text.replace("\n", nl)
    io.open(PROJ, "w", encoding="utf-8", newline="").write(text)
    print("已写入 %s" % PROJ)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
