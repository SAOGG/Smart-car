# -*- coding: utf-8 -*-
"""
驱动链接自检：确认 Lib/ 下每个驱动的所有公开接口都能被真正调用并链接通过。

为什么需要它：
    Keil 命令行 0 Error 0 Warning 并不代表新驱动接好了。
    只要 MY/main.c 没调用 HC15_* / BMI160_*，armlink 的未用段回收就会把整个
    驱动从镜像里删掉，构建照样"成功"，
    而漏加进工程的 .c 要等到有人真去调用时才炸出
    L6218E: Undefined symbol。
    本脚本生成一个把每个接口都点一遍的探针 main，替掉 MY/main.c 去链接，
    把这类问题在接硬件之前就暴露出来。

用法：
    python scripts/link_probe_drivers.py
"""
import io
import os
import re
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PROJ = os.path.join(ROOT, "Project", "STM32F407.uvprojx")
ARMCC = r"D:\ARM\ARMCC\bin\armcc.exe"
ARMASM = r"D:\ARM\ARMCC\bin\armasm.exe"
ARMLINK = r"D:\ARM\ARMCC\bin\armlink.exe"

# 探针要覆盖的接口：新增驱动时往这里加一行，漏加进工程就会在这里报未定义符号
PROBE_C = r"""
#include "stm32f4xx.h"
#include "delay.h"
#include "clock.h"
#include "sccb.h"
#include "dcmi.h"
#include "ov7670.h"
#include "lcd_spi_154.h"
#include "lcd_fonts.h"
#include "lcd_image.h"
#include "motor.h"
#include "encoder.h"
#include "hc15.h"
#include "bmi160.h"

static volatile int32 g_sink;

int main(void)
{
    uint8  b[8];
    char   resp[32];
    int16  raw[3];
    int16  temp;
    int32  acc[3];
    int32  gyr[3];
    uint8  id = 0;

    Delay_Init();
    Delay_us_Init();

    /* ---- HC-15 ---- */
    HC15_Init();
    HC15_SendBytes(b, 4);
    HC15_SendString("ping");
    HC15_FlushRx();
    g_sink = HC15_GetRxCount();
    if (STATUS_OK == HC15_ReadByte(&b[0])) { g_sink += b[0]; }
    g_sink += HC15_ReadBytes(b, 4);
    if (STATUS_OK == HC15_AtCommand("AT+RX", resp, sizeof(resp), 1000)) { g_sink += resp[0]; }

    /* ---- BMI160 ---- */
    if (STATUS_OK == BMI160_Init())
    {
        BMI160_SetAccRange(BMI160_ACC_8G);
        BMI160_SetGyrRange(BMI160_GYR_250DPS);
        if (BMI160_IsDataReady())
        {
            BMI160_ReadRaw(raw, raw);
            BMI160_ReadAccMg(acc);
            BMI160_ReadGyroMdps(gyr);
            BMI160_ReadAll(acc, gyr);
            BMI160_ReadTempX10(&temp);
            g_sink += acc[0] + gyr[1] + raw[2] + temp;
        }
        g_sink += BMI160_GetErrorReg();
    }
    BMI160_ReadChipId(&id);
    g_sink += id;

    /* ---- 既有驱动也点一遍，确认目录搬完没有谁掉出工程 ---- */
    Motor_Init();
    Motor_SetDuty(MOTOR_1, 200);
    Motor_SetDuty(MOTOR_2, -200);
    Motor_Brake(MOTOR_1);
    Motor_Coast(MOTOR_2);
    g_sink += Motor_GetDuty(MOTOR_1);

    Encoder_Init();
    Encoder_UpdateSpeed();
    Encoder_Reset(ENC_LEFT);
    g_sink += Encoder_GetCount(ENC_LEFT) + Encoder_GetDelta(ENC_RIGHT)
            + Encoder_GetPeriod(ENC_LEFT) + Encoder_GetSpeed(ENC_RIGHT);

    SPI_LCD_Init();
    LCD_Clear();
    LCD_SetColor(LCD_WHITE);
    LCD_SetBackColor(LCD_BLACK);
    LCD_SetAsciiFont(&ASCII_Font16);
    LCD_DisplayString(8, 8, "probe");

    g_sink += (int32)(uint32)(void *)Camera_DcmiStreamGetStats;
    g_sink += (int32)(uint32)(void *)CAM_SetImageParameter;
    g_sink += (int32)(uint32)(void *)LCD_DisplayGray8;
    return (int)(g_sink & 1);
}
"""


def project_entries():
    """从 uvprojx 读出 (FileName, FilePath)，去掉 MY/main.c（由探针顶替）"""
    text = io.open(PROJ, encoding="utf-8", newline="").read()
    entries = re.findall(
        r"<File>\s*<FileName>([^<]+)</FileName>\s*<FileType>\d+</FileType>\s*"
        r"<FilePath>([^<]+)</FilePath>\s*</File>", text)
    out = []
    for name, path in entries:
        rel = path.replace("\\", os.sep)
        if rel.startswith(".." + os.sep):
            rel = rel[3:]
        full = os.path.normpath(os.path.join(ROOT, rel))
        if os.path.basename(full) == "main.c":
            continue
        out.append((name, full))
    return out


def include_dirs():
    text = io.open(PROJ, encoding="utf-8", newline="").read()
    ip = [m for m in re.findall(r"<IncludePath>([^<]+)</IncludePath>", text) if m][0]
    dirs = []
    for d in ip.split(";"):
        full = os.path.normpath(os.path.join(ROOT, "Project", d.replace("\\", os.sep)))
        if not os.path.isdir(full):
            raise SystemExit("[FAIL] IncludePath 指向不存在的目录：%s" % full)
        dirs.append(full)
    return dirs


def run(cmd):
    proc = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    out = (proc.stdout or b"").decode("gbk", errors="replace")
    return proc.returncode, out


def main():
    for exe in (ARMCC, ARMASM, ARMLINK):
        if not os.path.isfile(exe):
            print("[SKIP] 找不到 %s" % exe)
            return 0

    entries = project_entries()
    inc = []
    for d in include_dirs():
        inc += ["-I", d]

    outdir = tempfile.mkdtemp(prefix="probe_")
    probe_src = os.path.join(outdir, "probe.c")
    io.open(probe_src, "w", encoding="gbk", newline="").write(PROBE_C.replace("\n", "\r\n"))

    objs, errors, warns = [], 0, 0
    for name, src in entries + [("probe.c", probe_src)]:
        if name.endswith(".h") or name.endswith(".conf"):
            continue                      # 工程里的 .h 只是给编辑器看的，不参与编译
        if not os.path.isfile(src):
            print("      [FAIL] 文件不存在：%s" % src)
            errors += 1
            continue
        obj = os.path.join(outdir, name + ".o")
        if name.endswith(".c"):
            code, out = run([ARMCC, "--cpu", "Cortex-M4.fp", "-c", "--gnu", "--c99",
                             "-D", "USE_STDPERIPH_DRIVER", "-D", "STM32F40_41xxx"]
                            + inc + [src, "-o", obj])
            m = re.search(r"(\d+)\s+warnings?,\s*(\d+)\s+errors?", out)
            w = int(m.group(1)) if m else 0
            e = int(m.group(2)) if m else (1 if code else 0)
            warns += w
            errors += e
            if e or w:
                print("      [%s] %s\n%s" % ("FAIL" if e else "WARN", name, out.strip()))
            else:
                objs.append(obj)
        else:
            code, _ = run([ARMASM, "--cpu", "Cortex-M4.fp", src, "-o", obj])
            if code:
                errors += 1
                print("      [FAIL] 汇编 %s" % name)
            else:
                objs.append(obj)

    if errors:
        print("\n编译失败：%d 个错误，%d 个警告" % (errors, warns))
        return 1

    code, out = run([ARMLINK, "--cpu", "Cortex-M4.fp", "--ro-base", "0x08000000",
                     "--entry", "Reset_Handler", "--rw-base", "0x20000000",
                     "--info", "totals"] + objs + ["-o", os.path.join(outdir, "probe.axf")])

    undef = re.findall(r"L6218E: Undefined symbol (\S+)", out)
    if undef:
        print("\n链接失败，未定义符号（多半是有 .c 没进 Keil 工程分组）：")
        for s in sorted(set(undef)):
            print("   %s" % s)
        return 1
    if code:
        print("\n链接失败：\n%s" % out.strip())
        return 1

    ro = re.search(r"Total RO\s+Size \(Code \+ RO Data\)\s+(\d+)", out)
    rw = re.search(r"Total RW\s+Size \(RW Data \+ ZI Data\)\s+(\d+)", out)
    print("探针链接通过：%d 个目标文件（工程 .c/.s + 探针），0 错误 0 警告" % len(objs))
    if ro:
        print("   ROM(Code+RO) = %s 字节" % ro.group(1))
    if rw:
        print("   RAM(RW+ZI)   = %s 字节 / IRAM 131072" % rw.group(1))
    print("\n提示：这只是链接自检。实板行为要等 MY/main.c 里真正调用这两个驱动后烧录验证。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
