# -*- coding: utf-8 -*-
"""
[已失效 2026-09-18] 本脚本里的 ..\Drive\Source\... 路径已不存在（Drive/ 已改名为按外设分层的 Lib/）。重建 Keil 工程分组与头文件路径请统一用 scripts/sync_lib_groups.py，直接跑本脚本会把工程指回旧路径。
把编码器驱动文件加入 Keil 工程的 Drive 分组（一次性脚本）。

工程结构要求 <Group><Files><File>，本脚本用 XML DOM 操作保证结构正确。
"""
import io
import os
import xml.etree.ElementTree as ET

ROOT = r"E:\22th\考核\code\培训"
PROJ = os.path.join(ROOT, "Project", "STM32F407.uvprojx")

ADD = [
    r"..\Drive\Source\encoder.c",
    r"..\Drive\Include\encoder.h",
]


def file_type(name):
    if name.endswith(".s") or name.endswith(".S"):
        return 2
    if name.endswith(".h") or name.endswith(".conf"):
        return 5
    return 1


text = io.open(PROJ, encoding="utf-8", newline="").read()
root = ET.fromstring(text)
groups = root.find("Targets/Target/Groups")

gmap = {g.findtext("GroupName"): g for g in groups}

# 结构自检：<File> 必须在 <Files> 内，否则 Keil 会静默忽略
for name, g in gmap.items():
    if g.findall("File") or g.find("Files") is None:
        raise SystemExit("!! 组 %s 结构已损坏，先跑 rebuild_project_groups.py" % name)

existing = set()
for g in groups:
    for f in g.find("Files").findall("File"):
        existing.add(f.findtext("FilePath"))

drive = gmap["Drive"]
files_node = drive.find("Files")

for p in ADD:
    nm = p.split("\\")[-1]
    if p in existing:
        print("  [SKIP] %-16s 已在工程中" % nm)
        continue
    f = ET.SubElement(files_node, "File")
    ET.SubElement(f, "FileName").text = nm
    ET.SubElement(f, "FileType").text = str(file_type(nm))
    ET.SubElement(f, "FilePath").text = p
    existing.add(p)
    print("  [ADD ] %-16s -> Drive" % nm)

out = ET.tostring(root, encoding="unicode")
out = ('<?xml version="1.0" encoding="UTF-8" standalone="no" ?>\n'
       + out.split("?>", 1)[-1].lstrip("\n"))
if not out.endswith("\n"):
    out += "\n"

# 写回前复验结构
chk = ET.fromstring(out)
for g in chk.find("Targets/Target/Groups"):
    if g.findall("File") or g.find("Files") is None:
        raise SystemExit("!! 生成结果结构异常，未写入")

shutil_bak = PROJ + ".bak_encoder"
import shutil
if not os.path.exists(shutil_bak):
    shutil.copy2(PROJ, shutil_bak)

io.open(PROJ, "w", encoding="utf-8", newline="").write(out)
print("已写入", PROJ)
