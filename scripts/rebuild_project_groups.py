# -*- coding: utf-8 -*-
"""
[已失效 2026-09-18] 本脚本里的 ..\Drive\Source\... 路径已不存在（Drive/ 已改名为按外设分层的 Lib/）。重建 Keil 工程分组与头文件路径请统一用 scripts/sync_lib_groups.py，直接跑本脚本会把工程指回旧路径。

修复 / 重建 Keil 工程的 <Groups> 段。

背景（2026-09-14 踩的坑）：
Keil 的工程文件结构是
    <Group>
      <GroupName>xxx</GroupName>
      <Files>            <-- 每层都有这个包裹节点！
        <File>
          <FileName>...</FileName>
          <FileType>1</FileType>
          <FilePath>..\\xxx</FilePath>
        </File>
      </Files>
    </Group>

早先的脚本用正则把 <File> 直接插到 <Group> 下面，漏了 <Files> 包裹层。
XML 依然合法（ElementTree 能解析），文本看着也正常，
但 Keil 严格按树结构读 —— 这些 <File> 成了 Group 的"孙子"，
Keil 直接忽略，表现为"新加的文件不参与编译"，最终链接报
Error: L6218E: Undefined symbol xxx。

本脚本以「备份」为基准重建 Groups 段，保证层次与缩进都正确。

用法：
    python scripts/rebuild_project_groups.py            # 执行修复
    python scripts/rebuild_project_groups.py --check    # 只检查当前结构
"""
import io
import os
import sys
import xml.etree.ElementTree as ET

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PROJ = os.path.join(ROOT, "Project", "STM32F407.uvprojx")
BAK = os.path.join(ROOT, "Project", "STM32F407.uvprojx.bak_20260914")

# 需要确保存在于工程中的文件：组名 -> 路径列表（Keil 风格的反斜杠相对路径）
ADD = {
    "STM32": [
        r"..\STM32\STM32F4xx_StdPeriph_Driver\src\stm32f4xx_dcmi.c",
        r"..\STM32\STM32F4xx_StdPeriph_Driver\src\stm32f4xx_dma.c",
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

# 需要从工程中移除的文件（已被替代）
REMOVE = {"Camera_Test.c", "Camera_Test.h"}

# 缩进（与 Keil 原文件一致）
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


def read_groups(path):
    """从工程读出 组名 -> [FilePath...]（保持顺序、去重）"""
    root = ET.parse(path).getroot()
    groups = root.find("Targets/Target/Groups")
    result = []
    for g in groups:
        name = g.findtext("GroupName")
        paths = []
        for f in g.findall(".//File"):
            fp = f.findtext("FilePath")
            if fp and fp not in paths:
                paths.append(fp)
        result.append((name, paths))
    return result


def check():
    root = ET.parse(PROJ).getroot()
    groups = root.find("Targets/Target/Groups")
    print("当前工程 <Groups> 结构：")
    bad = 0
    total = 0
    for g in groups:
        name = g.findtext("GroupName")
        direct = len(g.findall("File"))          # 错误：File 直接挂在 Group 下
        files_node = g.find("Files")
        inside = len(files_node.findall("File")) if files_node is not None else 0
        total += inside + direct
        flag = "" if direct == 0 and files_node is not None else "   <-- 结构错误"
        if flag:
            bad += 1
        print("  组 %-8s <Files>内=%d  直接挂Group=%d%s"
              % (name, inside, direct, flag))
    print("  合计 %d 个文件条目" % total)
    return bad == 0


def rebuild():
    if not os.path.isfile(BAK):
        print("缺少基准备份 %s，无法重建" % BAK)
        return 1

    groups = read_groups(BAK)
    names = [n for n, _ in groups]
    print("以备份为基准，原有：%s" % ", ".join("%s(%d)" % (n, len(p)) for n, p in groups))

    data = dict(groups)
    for gname, paths in ADD.items():
        if gname not in data:
            print("  [WARN] 备份中没有分组 %s，跳过" % gname)
            continue
        for p in paths:
            if p not in data[gname]:
                data[gname].append(p)

    # 移除废弃文件
    for gname in list(data):
        data[gname] = [p for p in data[gname] if os.path.basename(p) not in REMOVE]

    # 生成 Groups 段
    out = ["<Groups>"]
    for gname in names:                      # 保持原分组顺序
        out.append(I_GROUP + "<Group>")
        out.append(I_ITEM + "<GroupName>%s</GroupName>" % gname)
        out.append(I_ITEM + "<Files>")
        for p in data[gname]:
            nm = p.replace("/", "\\").split("\\")[-1]
            out.append(I_FILE + "<File>")
            out.append(I_PROP + "<FileName>%s</FileName>" % nm)
            out.append(I_PROP + "<FileType>%d</FileType>" % file_type(nm))
            out.append(I_PROP + "<FilePath>%s</FilePath>" % p)
            out.append(I_FILE + "</File>")
        out.append(I_ITEM + "</Files>")
        out.append(I_GROUP + "</Group>")
    out.append("    </Groups>")
    new_block = "\n".join(out)

    text = io.open(BAK, encoding="utf-8", newline="").read()
    start = text.index("<Groups>")
    end = text.index("</Groups>") + len("</Groups>")
    text = text[:start] + new_block + text[end:]

    # 写回前自检结构
    try:
        root = ET.fromstring(text)
    except Exception as exc:
        print("生成结果 XML 非法：%s" % exc)
        return 1
    gs = root.find("Targets/Target/Groups")
    total = 0
    for g in gs:
        if g.findall("File"):
            print("  [FAIL] 组 %s 仍有 File 直接挂在 Group 下" % g.findtext("GroupName"))
            return 1
        fn = g.find("Files")
        if fn is None:
            print("  [FAIL] 组 %s 缺少 <Files> 节点" % g.findtext("GroupName"))
            return 1
        total += len(fn.findall("File"))

    io.open(PROJ, "w", encoding="utf-8", newline="").write(text)
    print("\n已重写 %s" % PROJ)
    for g in gs:
        print("  组 %-8s %d 个文件" % (g.findtext("GroupName"), len(g.find("Files").findall("File"))))
    print("  合计 %d 个文件条目" % total)
    return 0


def main(argv):
    if "--check" in argv:
        ok = check()
        print("\n结构%s" % ("正确" if ok else "错误（需运行本脚本修复）"))
        return 0 if ok else 1
    return rebuild()


if __name__ == "__main__":
    sys.exit(main(sys.argv))
