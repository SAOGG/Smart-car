# -*- coding: utf-8 -*-
"""
用 armcc 对本工程的新增源码做语法/类型级校验。

背景：PROJECT.md 记录 UV4 命令行批处理在本机失败（退出码 15，不产日志），
唯一验证方式是 Keil GUI 编译；但 armcc 本身可用（MDK Plus 5.24 / Armcc V5.06u5），
因此用 armcc -c 单独编译每个源文件，可覆盖语法与类型错误（不含链接期问题）。

用法：
    python scripts/armcc_check.py                      # 校验默认文件清单
    python scripts/armcc_check.py <file.c> [<file.c> ...]
"""
import os
import re
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ARMCC = r"D:\ARM\ARMCC\bin\armcc.exe"

INCLUDES = [
    os.path.join(ROOT, r"STM32\CMSIS\Device\ST\STM32F4xx\Include"),
    os.path.join(ROOT, r"STM32\CMSIS\Include"),
    os.path.join(ROOT, r"STM32\STM32F4xx_StdPeriph_Driver\inc"),
    os.path.join(ROOT, "MY"),
    os.path.join(ROOT, "Code"),
    # Lib/ 按层次分目录后，头文件路径跟着层目录走，新增一层不用改这里
] + [os.path.join(ROOT, "Lib", d, "Include")
     for d in sorted(os.listdir(os.path.join(ROOT, "Lib")))
     if os.path.isdir(os.path.join(ROOT, "Lib", d, "Include"))]

DEFINES = ["USE_STDPERIPH_DRIVER", "STM32F40_41xxx"]

DEFAULT_SOURCES = [
    r"STM32\STM32F4xx_StdPeriph_Driver\src\stm32f4xx_dcmi.c",
    r"STM32\STM32F4xx_StdPeriph_Driver\src\stm32f4xx_dma.c",
    r"Lib\system\Source\clock.c",
    r"Lib\system\Source\delay.c",
    r"Lib\cam\Source\sccb.c",
    r"Lib\cam\Source\dcmi.c",
    r"Lib\cam\Source\ov7670.c",
    r"Lib\imu\Source\bmi160.c",
    r"Lib\radio\Source\hc15.c",
    r"Code\button.c",
    r"MY\main.c",
]

SUMMARY_RE = re.compile(r"(\d+)\s+warnings?,\s*(\d+)\s+errors?")
ERROR_RE = re.compile(r"Error:\s*#\d+")


def check(rel_path, outdir):
    src = os.path.join(ROOT, rel_path)
    if not os.path.isfile(src):
        return rel_path, None, "文件不存在"

    obj = os.path.join(outdir, os.path.basename(rel_path) + ".o")
    cmd = [ARMCC, "--cpu", "Cortex-M4.fp", "-c", "--gnu", "--c99"]
    for d in DEFINES:
        cmd += ["-D", d]
    for i in INCLUDES:
        cmd += ["-I", i]
    cmd += [src, "-o", obj]

    # armcc 在中文 Windows 下按 GBK 输出诊断信息（含源码行回显），
    # 这里收原始字节后自行按 GBK 解码，避免 UnicodeDecodeError
    proc = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    out = (proc.stdout or b"").decode("gbk", errors="replace")

    m = SUMMARY_RE.search(out)
    if m:
        warn, err = int(m.group(1)), int(m.group(2))
    else:
        warn, err = 0, (1 if ERROR_RE.search(out) else 0)

    detail = ""
    bad = ERROR_RE.findall(out)
    if bad or warn:
        lines = [ln.strip() for ln in out.splitlines()
                 if "Error:" in ln or "Warning:" in ln]
        detail = "\n      ".join(lines[:12])
    return rel_path, (warn, err), detail


def main(argv):
    sources = argv[1:] if len(argv) > 1 else DEFAULT_SOURCES
    outdir = os.path.join(ROOT, "Project", "Objects", "_armcc_check")
    os.makedirs(outdir, exist_ok=True)

    print("armcc 语法校验（%s）" % ARMCC)
    print("-" * 72)
    failed = 0
    total_err = 0
    total_warn = 0
    for rel in sources:
        rel_norm = rel.replace("/", os.sep)
        name, stat, detail = check(rel_norm, outdir)
        if stat is None:
            print("[SKIP] %-46s %s" % (os.path.basename(name), detail))
            continue
        warn, err = stat
        total_err += err
        total_warn += warn
        flag = "OK  " if err == 0 else "FAIL"
        if err:
            failed += 1
        print("[%s] %-46s warnings=%d errors=%d" %
              (flag, os.path.basename(name), warn, err))
        if detail:
            print("      " + detail)
    print("-" * 72)
    print("合计：%d 个文件，%d 个失败，warnings=%d errors=%d"
          % (len(sources), failed, total_warn, total_err))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
