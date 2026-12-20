# -*- coding: utf-8 -*-
"""
摄像头驱动交付自检：
  1. Keil 工程 XML 合法，且引用的文件在磁盘上真实存在
  2. 所有新增/修改源文件能通过 armcc 编译
  3. 源文件编码为 GBK+CRLF，且中文可正常解码（无乱码）
  4. 内存预算：单块 DMA 缓冲区 + 既有占用 < IRAM 容量

用法：python scripts/verify_camera.py
"""
import io
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PROJ = os.path.join(ROOT, "Project", "STM32F407.uvprojx")
IRAM_SIZE = 0x20000          # 工程当前启用的 IRAM 长度（普通 SRAM 128KB）
CCM_SIZE = 0x10000           # CCM 64KB，不能给 DMA 用
# 2026-10-20 蒸馏后 Keil 全量构建：ZI=168296、RW=1480，其中 CCM 绝对定位
# 57600（camera_undistort.c 的校正帧 19200 + 手动映射表 38400）。
# 普通 SRAM = 168296 + 1480 - 57600 = 112176；
# 减掉 main.c 的 camera_frame_buffer 19200 后作为"既有占用"基线。
CCM_ABS_USED = 57600
BASELINE_RW_ZI = 92976       # 112176 - 19200，见上
BASELINE_STACK = 1024        # Keil 默认栈，留作安全余量

NEW_SOURCES = [
    r"Lib\system\Include\common_typedef.h",
    r"Lib\system\Include\clock.h", r"Lib\system\Source\clock.c",
    r"Lib\system\Include\delay.h", r"Lib\system\Source\delay.c",
    r"Lib\cam\Include\sccb.h", r"Lib\cam\Source\sccb.c",
    r"Lib\cam\Include\dcmi.h", r"Lib\cam\Source\dcmi.c",
    r"Lib\cam\Include\ov7670.h", r"Lib\cam\Source\ov7670.c",
    r"Lib\lcd\Include\lcd_spi_154.h", r"Lib\lcd\Source\lcd_spi_154.c",
    r"Lib\imu\Include\bmi160.h", r"Lib\imu\Source\bmi160.c",
    r"Lib\radio\Include\hc15.h", r"Lib\radio\Source\hc15.c",
    r"MY\main.c",
    r"Code\image.h", r"Code\image.c",
    r"Code\motor_ctrl.h", r"Code\motor_ctrl.c",
    r"Code\camera_app.h", r"Code\camera_app.c",
    r"Code\button.h", r"Code\button.c",
    r"Lib\cam\Include\ov5640.h", r"Lib\cam\Source\ov5640.c",
    r"Lib\cam\Include\camera_undistort.h",
    r"Lib\cam\Include\camera_undistort_params.h",
    r"Lib\cam\Include\camera_calibration_map.h",
    r"Lib\cam\Source\camera_undistort.c",
    r"Lib\cam\Source\camera_calibration_map.c",
]

results = []


def check_proj_xml():
    """工程 XML 合法性 + 引用文件存在性"""
    try:
        import xml.etree.ElementTree as ET
        ET.parse(PROJ)
    except Exception as exc:
        return False, "XML 解析失败: %s" % exc

    text = io.open(PROJ, encoding="utf-8", newline="").read()
    paths = re.findall(r"<FilePath>(.*?)</FilePath>", text)
    missing = []
    for p in paths:
        rel = p.replace("\\", os.sep)
        if rel.startswith(".." + os.sep):
            rel = rel[3:]
        full = os.path.join(ROOT, rel)
        if not os.path.isfile(full):
            missing.append(p)
    if missing:
        return False, "工程引用了 %d 个不存在的文件: %s" % (len(missing), missing[:4])

    # ★ 关键结构校验：Keil 要求 <File> 必须是 <Group>/<Files>/<File>，
    #   漏掉 <Files> 包裹层时 XML 依然合法、文本也看着正常，但 Keil 会忽略这些文件，
    #   表现为"新加的文件不参与编译"→ 链接报 L6218E 未定义符号。
    import xml.etree.ElementTree as ET
    root = ET.fromstring(text)
    groups = root.find("Targets/Target/Groups")
    if groups is None:
        return False, "找不到 Targets/Target/Groups 节点"
    bad_struct = []
    total_files = 0
    for g in groups:
        gname = g.findtext("GroupName")
        if g.findall("File"):
            bad_struct.append("%s(File 直接挂在 Group 下)" % gname)
        files_node = g.find("Files")
        if files_node is None:
            bad_struct.append("%s(缺 <Files> 节点)" % gname)
        else:
            total_files += len(files_node.findall("File"))
    if bad_struct:
        return False, ("工程结构错误：%s；Keil 会忽略这些文件！"
                       "请运行 python scripts\\rebuild_project_groups.py 修复"
                       % ", ".join(bad_struct))

    cam = [p for p in paths if any(k in p for k in
           ("stm32f4xx_dcmi.c", "stm32f4xx_dma.c", "clock.c", "sccb.c",
            "dcmi.c", "ov7670.c"))]
    return True, ("XML 合法、<Group>/<Files>/<File> 层次正确；"
                  "共 %d 个文件条目，其中摄像头相关 %d 个" % (total_files, len(cam)))


def check_encoding():
    """GBK 解码无乱码，且行尾为 CRLF"""
    bad = []
    for rel in NEW_SOURCES:
        full = os.path.join(ROOT, rel.replace("\\", os.sep))
        if not os.path.isfile(full):
            bad.append("%s 不存在" % rel)
            continue
        raw = open(full, "rb").read()
        try:
            text = raw.decode("gbk")
        except UnicodeDecodeError as exc:
            bad.append("%s GBK 解码失败 %s" % (rel, exc))
            continue
        if "\ufffd" in text:
            bad.append("%s 含替换符（乱码）" % rel)
        # 全文件应为 CRLF：\n 的数量应等于 \r\n 的数量
        if raw.count(b"\r\n") != raw.count(b"\n"):
            bad.append("%s 存在裸 LF 行尾" % rel)
    if bad:
        return False, "; ".join(bad[:4])
    return True, "%d 个文件均为 GBK + CRLF，中文可解码" % len(NEW_SOURCES)


def check_memory():
    """从 ov7670.h 解析缓冲区大小并核对 IRAM"""
    h = os.path.join(ROOT, r"Lib\cam\Include\ov7670.h")
    text = open(h, "rb").read().decode("gbk")

    def raw(macro):
        m = re.search(r"#define\s+%s\s+\(([^)]*)\)" % macro, text)
        return m.group(1).strip() if m else None

    def resolve(name, depth=0):
        """解析宏，支持 CAM_WIDTH 引用 CAM_SENSOR_WIDTH 这种间接定义"""
        if depth > 8:
            return None
        if name.isdigit():
            return int(name)
        body = raw(name)
        if body is None:
            return None
        body = body.strip()
        if body.isdigit():
            return int(body)
        return resolve(body, depth + 1)

    w = resolve("CAM_WIDTH")
    hh = resolve("CAM_HEIGHT")
    bpp = resolve("CAM_BPP")
    if None in (w, hh, bpp):
        return False, "无法从 ov7670.h 解析 CAM_WIDTH/CAM_HEIGHT/CAM_BPP"
    buf = w * hh * bpp
    used = buf + BASELINE_RW_ZI + BASELINE_STACK
    if used > IRAM_SIZE:
        return False, ("缓冲区 %d + 既有 %d + 栈 %d = %d 超过 IRAM %d"
                       % (buf, BASELINE_RW_ZI, BASELINE_STACK, used, IRAM_SIZE))
    return True, ("窗口 %dx%d -> 缓冲区 %d 字节；加既有占用与栈共 %d，"
                  "IRAM %d，余量 %d 字节"
                  % (w, hh, buf, used, IRAM_SIZE, IRAM_SIZE - used))


def check_full_build():
    """
    按 Keil 工程的文件清单，把全部 .c + 启动汇编编译后真实链接一遍。
    这一步能发现单文件语法检查查不出的问题：
      - 工程里漏加/多加文件（符号未定义）
      - 符号冲突、重复定义
      - RAM/ROM 超限
    对应 Keil 里那次 Rebuild。
    """
    import subprocess
    import tempfile

    armcc = r"D:\ARM\ARMCC\bin\armcc.exe"
    armasm = r"D:\ARM\ARMCC\bin\armasm.exe"
    armlink = r"D:\ARM\ARMCC\bin\armlink.exe"
    for exe in (armcc, armasm, armlink):
        if not os.path.isfile(exe):
            return None, "找不到 %s，跳过全量构建" % exe

    with io.open(PROJ, encoding="utf-8", newline="") as f:
        text = f.read()

    entries = re.findall(
        r"<File>\s*<FileName>([^<]+)</FileName>\s*<FileType>\d+</FileType>\s*"
        r"<FilePath>([^<]+)</FilePath>\s*</File>", text)

    csrc, asm = [], []
    for name, path in entries:
        rel = path.replace("\\", os.sep)
        if rel.startswith(".." + os.sep):
            rel = rel[3:]
        full = os.path.join(ROOT, rel)
        if name.endswith(".c"):
            csrc.append((name, full))
        elif name.endswith(".s") or name.endswith(".S"):
            asm.append((name, full))

    # 头文件搜索路径跟着 Lib/ 的分层目录走，避免和 Keil 工程两边各写一份、迟早对不上
    inc = [r"STM32\CMSIS\Device\ST\STM32F4xx\Include", r"STM32\CMSIS\Include",
           r"STM32\STM32F4xx_StdPeriph_Driver\inc", "MY", "Code"]
    inc += [os.path.join("Lib", d, "Include")
            for d in sorted(os.listdir(os.path.join(ROOT, "Lib")))
            if os.path.isdir(os.path.join(ROOT, "Lib", d, "Include"))]
    inc_args = []
    for i in inc:
        inc_args += ["-I", os.path.join(ROOT, i)]

    outdir = tempfile.mkdtemp(prefix="cam_build_")
    objs, errors, warns = [], 0, 0

    for name, src in csrc:
        obj = os.path.join(outdir, name + ".o")
        proc = subprocess.run(
            [armcc, "--cpu", "Cortex-M4.fp", "-c", "--gnu", "--c99",
             "-D", "USE_STDPERIPH_DRIVER", "-D", "STM32F40_41xxx"]
            + inc_args + [src, "-o", obj],
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        out = (proc.stdout or b"").decode("gbk", errors="replace")
        m = re.search(r"(\d+)\s+warnings?,\s*(\d+)\s+errors?", out)
        w = int(m.group(1)) if m else 0
        e = int(m.group(2)) if m else (1 if "Error:" in out else 0)
        warns += w
        errors += e
        if e:
            print("      [FAIL] %s: %s" % (name, out.strip().splitlines()[-1:]))
        else:
            objs.append(obj)

    if errors:
        return False, "%d 个源文件编译失败" % errors

    for name, src in asm:
        obj = os.path.join(outdir, name + ".o")
        subprocess.run([armasm, "--cpu", "Cortex-M4.fp", src, "-o", obj],
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        if os.path.isfile(obj):
            objs.append(obj)

    proc = subprocess.run(
        [armlink, "--cpu", "Cortex-M4.fp", "--ro-base", "0x08000000",
         "--entry", "Reset_Handler", "--rw-base", "0x20000000",
         "--info", "totals"] + objs + ["-o", os.path.join(outdir, "verify.axf")],
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    out = (proc.stdout or b"").decode("gbk", errors="replace")

    undef = re.findall(r"L6218E: Undefined symbol (\S+)", out)
    if undef:
        return False, "链接失败，未定义符号: %s" % ", ".join(sorted(set(undef))[:6])
    if proc.returncode != 0:
        return False, "链接失败: %s" % out.strip().splitlines()[-1:]

    m = re.search(r"Total RW\s+Size \(RW Data \+ ZI Data\)\s+(\d+)", out)
    rw = int(m.group(1)) if m else None
    m2 = re.search(r"Total RO\s+Size \(Code \+ RO Data\)\s+(\d+)", out)
    ro = int(m2.group(1)) if m2 else None

    if CCM_ABS_USED > CCM_SIZE:
        return False, "CCM 绝对段超限：%d > %d" % (CCM_ABS_USED, CCM_SIZE)
    if rw is not None:
        normal_sram = rw - CCM_ABS_USED
        if normal_sram > IRAM_SIZE:
            return False, ("链接成功但普通 SRAM 超限：RW+ZI %d - CCM %d = %d > IRAM %d"
                           % (rw, CCM_ABS_USED, normal_sram, IRAM_SIZE))

    # 顺手清理临时目录
    try:
        import shutil
        shutil.rmtree(outdir, ignore_errors=True)
    except Exception:
        pass

    normal_text = "?" if rw is None else str(rw - CCM_ABS_USED)
    return True, ("%d 个 .c + %d 个 .s 编译通过，链接成功；"
                  "普通 SRAM %s / %d 字节（总 RW+ZI %s，扣 CCM %d；ROM %s）；warnings=%d"
                  % (len(csrc), len(asm), normal_text, IRAM_SIZE, rw,
                     CCM_ABS_USED, ro, warns))


def main():
    checks = [
        ("Keil 工程与文件引用", check_proj_xml),
        ("源码编码 GBK+CRLF", check_encoding),
        ("内存预算", check_memory),
        ("全量编译 + 链接", check_full_build),
    ]
    print("=" * 74)
    print("OV7670 摄像头驱动交付自检")
    print("=" * 74)
    failed = 0
    for name, fn in checks:
        try:
            ok, msg = fn()
        except Exception as exc:
            ok, msg = False, "检查异常: %s" % exc
        print("[%s] %-22s %s" % ("PASS" if ok else "FAIL", name, msg))
        if not ok:
            failed += 1

    # armcc 单文件快检（覆盖范围比全量构建小，作为快速回归）
    print("-" * 74)
    import subprocess
    proc = subprocess.run([sys.executable,
                           os.path.join(ROOT, "scripts", "armcc_check.py")],
                          cwd=ROOT)
    print("-" * 74)
    if proc.returncode != 0:
        failed += 1

    print("=" * 74)
    print("结论：%s" % ("全部通过" if failed == 0 else "%d 项未通过" % failed))
    print("注意：全量编译+链接已覆盖链接期符号与内存问题；"
          "但未上实板，功能需实机验证。")
    print("=" * 74)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
