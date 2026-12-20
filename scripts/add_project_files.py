# -*- coding: utf-8 -*-
"""
[已失效 2026-09-18] 本脚本里的 ..\Drive\Source\... 路径已不存在（Drive/ 已改名为按外设分层的 Lib/）。重建 Keil 工程分组与头文件路径请统一用 scripts/sync_lib_groups.py，直接跑本脚本会把工程指回旧路径。

把文件加入 Keil 工程（Project/STM32F407.uvprojx）的指定分组。

⚠️ 重要历史教训（2026-09-14）
Keil 工程的结构是三层：
    <Group>
      <GroupName>Drive</GroupName>
      <Files>                     <-- 必须有这一层
        <File>
          <FileName>xxx.c</FileName>
          <FileType>1</FileType>
          <FilePath>..\\Drive\\Source\\xxx.c</FilePath>
        </File>
      </Files>
    </Group>

早先的实现用正则把 <File> 直接插到 <Group> 下面，漏了 <Files> 包裹层。
结果：XML 依然合法（ElementTree 能解析），文本看起来完全正常，
但 Keil 严格按树结构读，会**静默忽略**这些文件 ——
表现为"新加的文件不参与编译"，最终链接报
    Error: L6218E: Undefined symbol CAM_Init (referred from main.o)

因此本脚本改为用 XML DOM 操作，直接往 <Files> 节点里 append，结构天然正确。
（若工程已被写坏，用 scripts/rebuild_project_groups.py 修复）

用法：
    python scripts/add_project_files.py                       # 加入默认清单
    python scripts/add_project_files.py --check               # 只检查现状
"""
import io
import os
import sys
import xml.etree.ElementTree as ET

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PROJ = os.path.join(ROOT, "Project", "STM32F407.uvprojx")

# 组名 -> 该组的文件（Keil 风格反斜杠相对路径）
ADD = {
    "STM32": [
        r"..\STM32\STM32F4xx_StdPeriph_Driver\src\stm32f4xx_dcmi.c",
        r"..\STM32\STM32F4xx_StdPeriph_Driver\src\stm32f4xx_dma.c",
        r"..\STM32\STM32F4xx_StdPeriph_Driver\src\stm32f4xx_exti.c",
        r"..\STM32\STM32F4xx_StdPeriph_Driver\src\stm32f4xx_syscfg.c",
    ],
    "Drive": [
        r"..\Drive\Source\clock.c",
        r"..\Drive\Source\sccb.c",
        r"..\Drive\Source\dcmi.c",
        r"..\Drive\Source\ov7670.c",
        r"..\Drive\Include\clock.h",
        r"..\Drive\Include\common_typedef.h",
        r"..\Drive\Include\sccb.h",
        r"..\Drive\Include\dcmi.h",
        r"..\Drive\Include\ov7670.h",
    ],
    "MY": [
        r"..\MY\main.c",
    ],
}

I_GROUP = " " * 6
I_ITEM = " " * 8
I_FILE = " " * 10
I_PROP = " " * 12


def file_type(name):
    if name.endswith(".s") or name.endswith(".S"):
        return 2
    if name.endswith(".h") or name.endswith(".conf"):
        return 5
    return 1


def indent(elem, level):
    """给新建的元素补上与 Keil 风格一致的缩进（纯美观）"""
    pad = {0: I_GROUP, 1: I_ITEM, 2: I_FILE, 3: I_PROP}.get(level, "")
    if level > 0:
        elem.tail = "\n" + pad.rsplit("  ", 1)[0] if False else elem.tail
    for i, child in enumerate(elem):
        indent(child, level + 1)


def main(argv):
    check_only = "--check" in argv

    text = io.open(PROJ, encoding="utf-8", newline="").read()
    try:
        root = ET.fromstring(text)
    except Exception as exc:
        print("工程 XML 非法: %s" % exc)
        return 1

    groups = root.find("Targets/Target/Groups")
    if groups is None:
        print("找不到 Targets/Target/Groups")
        return 1

    gmap = {}
    for g in groups:
        gmap[g.findtext("GroupName")] = g

    # 先做结构自检，避免在已经写坏的工程上继续叠加
    for name, g in gmap.items():
        if g.findall("File") or g.find("Files") is None:
            print("!! 组 %s 结构已损坏（<File> 未包在 <Files> 内）。" % name)
            print("   请先运行: python scripts\\rebuild_project_groups.py")
            return 1

    existing = set()
    for g in groups:
        for f in g.find("Files").findall("File"):
            existing.add(f.findtext("FilePath"))

    added, skipped = 0, 0
    for gname, paths in ADD.items():
        g = gmap.get(gname)
        if g is None:
            print("  [WARN] 工程中没有分组 %s，跳过" % gname)
            continue
        files_node = g.find("Files")
        for p in paths:
            nm = p.split("\\")[-1]
            if p in existing:
                print("  [SKIP] %-22s 已在工程中" % nm)
                skipped += 1
                continue
            f = ET.SubElement(files_node, "File")
            ET.SubElement(f, "FileName").text = nm
            ET.SubElement(f, "FileType").text = str(file_type(nm))
            ET.SubElement(f, "FilePath").text = p
            existing.add(p)
            print("  [ADD ] %-22s -> 分组 %s" % (nm, gname))
            added += 1

    print("-" * 60)
    print("新增 %d，跳过 %d" % (added, skipped))

    if check_only or added == 0:
        if check_only:
            print("(--check 模式，未写入)")
        else:
            print("无需修改")
        return 0

    # 写回：ET 的缩进不完美，但 Keil 不在意空白；结构才是关键
    out = ET.tostring(root, encoding="unicode")
    # 补 XML 声明与结尾换行，保持与 Keil 一致
    out = '<?xml version="1.0" encoding="UTF-8" standalone="no" ?>\n' + out.split("?>", 1)[-1].lstrip("\n")
    if not out.endswith("\n"):
        out += "\n"

    # 写回前再验一次结构
    chk = ET.fromstring(out)
    for g in chk.find("Targets/Target/Groups"):
        if g.findall("File") or g.find("Files") is None:
            print("!! 生成结果结构异常，未写入")
            return 1

    io.open(PROJ, "w", encoding="utf-8", newline="").write(out)
    print("已写入 %s" % PROJ)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
