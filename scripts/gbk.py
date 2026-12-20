# -*- coding: utf-8 -*-
"""
GBK 源文件读写工具。

本工程 Lib/、Code/、MY/ 下的源码是 GBK(936) + CRLF（Keil MDK 中文环境默认），
普通编辑器/工具按 UTF-8 打开会乱码，直接改也容易把编码写坏。
本工具用来在 UTF-8 与 GBK 之间安全搬运。

用法：
    # 取出为 UTF-8（便于编辑/查看）
    python scripts/gbk.py read  Lib/cam/Include/ov7670.h            # 打印到 stdout
    python scripts/gbk.py read  Lib/cam/Include/ov7670.h -o out.txt # 写到文件

    # 写回为 GBK + CRLF
    python scripts/gbk.py write out.txt Lib/cam/Include/ov7670.h

    # 原地精确替换（不用中转文件）
    python scripts/gbk.py sub Lib/cam/Include/ov7670.h "旧文本" "新文本"
    python scripts/gbk.py sub Lib/cam/Include/ov7670.h --file old.txt --with new.txt
"""
import io
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def to_abs(path):
    return path if os.path.isabs(path) else os.path.join(ROOT, path)


def read_gbk(path):
    with open(to_abs(path), "rb") as f:
        return f.read().decode("gbk")


def write_gbk(path, text):
    text = text.replace("\r\n", "\n").replace("\r", "\n").replace("\n", "\r\n")
    data = text.encode("gbk")
    full = to_abs(path)
    os.makedirs(os.path.dirname(full), exist_ok=True)
    with open(full, "wb") as f:
        f.write(data)
    return len(data)


def cmd_read(argv):
    src = argv[0]
    if "-o" in argv:
        dst = argv[argv.index("-o") + 1]
        text = read_gbk(src)
        io.open(to_abs(dst), "w", encoding="utf-8", newline="").write(text)
        print("已取出 %s -> %s（%d 字符）" % (src, dst, len(text)))
    else:
        sys.stdout.write(read_gbk(src))
    return 0


def cmd_write(argv):
    src, dst = argv[0], argv[1]
    text = io.open(to_abs(src), encoding="utf-8").read()
    n = write_gbk(dst, text)
    print("已写回 %s -> %s（GBK+CRLF，%d 字节）" % (src, dst, n))
    return 0


def cmd_sub(argv):
    path = argv[0]
    if "--file" in argv:
        old = io.open(to_abs(argv[argv.index("--file") + 1]), encoding="utf-8").read()
        new = io.open(to_abs(argv[argv.index("--with") + 1]), encoding="utf-8").read()
    else:
        old, new = argv[1], argv[2]

    text = read_gbk(path)
    count = text.count(old)
    if count == 0:
        print("未找到待替换文本，文件未改动")
        return 1
    text = text.replace(old, new)
    n = write_gbk(path, text)
    print("替换 %d 处，%s 已更新（GBK+CRLF，%d 字节）" % (count, path, n))
    return 0


def main(argv):
    if len(argv) < 3:
        print(__doc__)
        return 1
    cmd, args = argv[1], argv[2:]
    table = {"read": cmd_read, "write": cmd_write, "sub": cmd_sub}
    if cmd not in table:
        print(__doc__)
        return 1
    return table[cmd](args)


if __name__ == "__main__":
    sys.exit(main(sys.argv))
