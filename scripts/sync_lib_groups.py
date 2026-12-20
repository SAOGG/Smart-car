# -*- coding: utf-8 -*-
"""
按 Lib/ 的分层目录和 Code/ 的实际内容，重建 Keil 工程的分组与头文件搜索路径。

背景：
    驱动层按外设分层，应用层（巡线/控制）放 Code/：
        Lib/<层次>/Include/*.h     Lib/<层次>/Source/*.c     —— 外设驱动
        Code/*.c  Code/*.h                                  —— 巡线与控制
        MY/                                                 —— main.c 与中断向量（手工维护）
    目录名即 Keil 分组名。工程文件和目录结构由此脚本单向同步，改完目录跑一次即可，不用手改 XML。

为什么不让手改 XML：
    2026-09-14 踩过坑 —— <File> 必须包在 <Group>/<Files>/ 下面。漏了 <Files> 包裹层时
    XML 依然合法、文本看着也正常，但 Keil 严格按树结构读，这些 <File> 会被静默忽略，
    表现为"新加的文件不参与编译"，链接报 Error: L6218E: Undefined symbol。
    本脚本生成的结构带完整包裹层，并在写回前自检。

用法：
    python scripts/sync_lib_groups.py            # 同步（写回 uvprojx）
    python scripts/sync_lib_groups.py --check    # 只报差异，不写文件

保留不动的分组：MY、STM32（工程里原有内容原样搬回来）。
"""
import io
import os
import re
import sys
import xml.etree.ElementTree as ET

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PROJ = os.path.join(ROOT, "Project", "STM32F407.uvprojx")
LIB = os.path.join(ROOT, "Lib")
CODE = os.path.join(ROOT, "Code")

# 这两个分组的内容以工程里现有的为准，脚本只原样搬回，不按磁盘重建
KEEP_GROUPS = ("MY", "STM32")

# 分组的显示顺序；Lib 下出现但不在表里的层次，按字母序追加在后面
LAYER_ORDER = ["system", "cam", "lcd", "motor", "imu", "radio"]

# 非 Lib 的固定头文件搜索路径（Code 单独按目录是否存在决定）
BASE_INCLUDES = [
    r"..\STM32\CMSIS\Device\ST\STM32F4xx\Include",
    r"..\STM32\CMSIS\Include",
    r"..\STM32\STM32F4xx_StdPeriph_Driver\inc",
    r"..\MY",
]

I_GROUP = " " * 6
I_ITEM = " " * 8
I_FILE = " " * 10
I_PROP = " " * 12

SRC_EXT = (".c", ".s", ".S")
HDR_EXT = (".h", ".conf")


def file_type(name):
    if name.endswith(".s") or name.endswith(".S"):
        return 2
    if name.endswith(".h") or name.endswith(".conf"):
        return 5
    return 1


def keil_path(abs_path):
    """工程文件里的相对路径写法：..\\Lib\\cam\\Source\\ov7670.c"""
    return os.path.relpath(abs_path, os.path.join(ROOT, "Project")).replace("/", "\\")


def scan_layers():
    """Lib/<层次> -> [(文件名, 绝对路径), ...]，Source 在前、Include 在后，各自按名字排"""
    layers = []
    for d in sorted(os.listdir(LIB)):
        layer_dir = os.path.join(LIB, d)
        if not os.path.isdir(layer_dir):
            continue
        files = []
        for sub in ("Source", "Include"):
            sub_dir = os.path.join(layer_dir, sub)
            if not os.path.isdir(sub_dir):
                continue
            files += [(fn, os.path.join(sub_dir, fn))
                      for fn in sorted(os.listdir(sub_dir))
                      if fn.endswith(SRC_EXT + HDR_EXT)]
        if files:
            layers.append((d, files))
    layers.sort(key=lambda kv: (LAYER_ORDER.index(kv[0])
                                if kv[0] in LAYER_ORDER else len(LAYER_ORDER), kv[0]))
    return layers


def scan_code():
    """Code/ 是平铺的（和 MY 一样），没有 .c/.h 时返回空列表，分组照样建出来"""
    if not os.path.isdir(CODE):
        return []
    return [(fn, os.path.join(CODE, fn))
            for fn in sorted(os.listdir(CODE))
            if fn.endswith(SRC_EXT + HDR_EXT)]


def read_kept_groups():
    """读出需要原样保留的分组：[(组名, [FilePath...]), ...]"""
    root = ET.parse(PROJ).getroot()
    kept = []
    for g in root.find("Targets/Target/Groups"):
        name = g.findtext("GroupName")
        if name in KEEP_GROUPS:
            kept.append((name, [f.findtext("FilePath") for f in g.findall(".//File")]))
    missing = [n for n in KEEP_GROUPS if n not in [k[0] for k in kept]]
    if missing:
        raise SystemExit("工程里缺少分组 %s，中止（避免把工程改坏）" % ", ".join(missing))
    return kept


def build_groups(kept, layers, code_files):
    out = ["<Groups>"]

    def emit(name, files):
        out.append(I_GROUP + "<Group>")
        out.append(I_ITEM + "<GroupName>%s</GroupName>" % name)
        out.append(I_ITEM + "<Files>")
        for fn, path in files:
            out.append(I_FILE + "<File>")
            out.append(I_PROP + "<FileName>%s</FileName>" % fn)
            out.append(I_PROP + "<FileType>%d</FileType>" % file_type(fn))
            out.append(I_PROP + "<FilePath>%s</FilePath>" % path)
            out.append(I_FILE + "</File>")
        out.append(I_ITEM + "</Files>")
        out.append(I_GROUP + "</Group>")

    data = dict(kept)
    emit("MY", [(p.replace("/", "\\").split("\\")[-1], p) for p in data["MY"]])
    emit("Code", [(fn, keil_path(p)) for fn, p in code_files])
    for layer, files in layers:
        emit(layer, [(fn, keil_path(p)) for fn, p in files])
    emit("STM32", [(p.replace("/", "\\").split("\\")[-1], p) for p in data["STM32"]])
    out.append("      </Groups>")
    return "\n".join(out)


def build_include_path(layers):
    dirs = list(BASE_INCLUDES)
    if os.path.isdir(CODE):
        dirs.append(r"..\Code")
    dirs += [r"..\Lib\%s\Include" % layer for layer, _ in layers]
    return ";".join(dirs)


def replace_include_path(text, want_ip):
    """只替换 C/C++ 那一项（当前非空的 IncludePath）。
    工程里另有两处空 <IncludePath></IncludePath>（调试/汇编段），不能动。"""
    hits = [m for m in re.finditer(r"<IncludePath>([^<]*)</IncludePath>", text) if m.group(1)]
    if len(hits) != 1:
        raise SystemExit("[FAIL] 期望恰好 1 个非空 IncludePath，实际 %d 个，不敢自动改" % len(hits))
    m = hits[0]
    return text[:m.start()] + "<IncludePath>%s</IncludePath>" % want_ip + text[m.end():]


def self_check(text):
    """写回前自检：XML 合法 + 每个 Group 都有 <Files> 包裹层 + 文件与目录真实存在"""
    root = ET.fromstring(text)
    gs = root.find("Targets/Target/Groups")
    total = 0
    for g in gs:
        name = g.findtext("GroupName")
        if g.findall("File"):
            raise SystemExit("[FAIL] 组 %s 的 File 直接挂在 Group 下（缺 <Files> 层）" % name)
        fn = g.find("Files")
        if fn is None:
            raise SystemExit("[FAIL] 组 %s 缺少 <Files> 节点" % name)
        for f in fn.findall("File"):
            p = f.findtext("FilePath").replace("/", os.sep)
            abs_p = os.path.normpath(os.path.join(ROOT, "Project", p))
            if not os.path.isfile(abs_p):
                raise SystemExit("[FAIL] 组 %s 引用的文件不存在：%s" % (name, abs_p))
            total += 1
    ip = re.findall(r"<IncludePath>([^<]+)</IncludePath>", text)
    if len(ip) != 1:
        raise SystemExit("[FAIL] 期望只有 1 个非空 IncludePath，实际 %d 个" % len(ip))
    for d in ip[0].split(";"):
        abs_d = os.path.normpath(os.path.join(ROOT, "Project", d.replace("/", os.sep)))
        if not os.path.isdir(abs_d):
            raise SystemExit("[FAIL] IncludePath 指向不存在的目录：%s" % abs_d)
    return total, ip[0]


def main(argv):
    check_only = "--check" in argv

    kept = read_kept_groups()
    layers = scan_layers()
    code_files = scan_code()

    text = io.open(PROJ, encoding="utf-8", newline="").read()
    start = text.index("<Groups>")
    end = text.index("</Groups>") + len("</Groups>")
    new_text = text[:start] + build_groups(kept, layers, code_files) + text[end:]
    new_text = replace_include_path(new_text, build_include_path(layers))

    total, ip = self_check(new_text)
    print("Lib 分层：%s" % ", ".join("%s(%d)" % (n, len(f)) for n, f in layers))
    print("Code：%d 个源文件；保留分组：%s"
          % (len(code_files), ", ".join("%s(%d)" % (n, len(p)) for n, p in kept)))
    print("文件条目合计 %d，IncludePath %d 项" % (total, len(ip.split(";"))))

    if check_only:
        same = (new_text == text)
        print("\n[--check] 工程与目录%s" % ("已一致" if same else "不一致，需要运行本脚本同步"))
        if not same:
            cur_ip = [m for m in re.findall(r"<IncludePath>([^<]+)</IncludePath>", text)]
            if cur_ip and cur_ip[0] != ip:
                print("  IncludePath 当前：%s" % cur_ip[0])
                print("  IncludePath 应为：%s" % ip)
        return 0 if same else 1

    io.open(PROJ, "w", encoding="utf-8", newline="").write(new_text)
    print("\n已同步 %s" % PROJ)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
