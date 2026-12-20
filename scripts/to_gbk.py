# -*- coding: utf-8 -*-
"""
把 UTF-8 源文件写成 Keil 工程要求的 GBK(936) + CRLF 格式。

用法：
    python scripts/to_gbk.py <src_utf8> <dst> [<src_utf8> <dst> ...]

工程既有源码（Lib/、Code/、MY/）全部是 GBK + CRLF，新增源码必须保持一致，
否则 Keil 里中文注释会乱码。
"""
import os
import sys


def convert(src, dst):
    with open(src, "rb") as f:
        text = f.read().decode("utf-8")
    # 统一成 LF 后转 CRLF，避免出现 CRCRLF
    text = text.replace("\r\n", "\n").replace("\r", "\n").replace("\n", "\r\n")
    data = text.encode("gbk", errors="strict")
    os.makedirs(os.path.dirname(os.path.abspath(dst)), exist_ok=True)
    with open(dst, "wb") as f:
        f.write(data)
    print("wrote %s (%d bytes, GBK+CRLF)" % (dst, len(data)))


def main(argv):
    if len(argv) < 3 or len(argv) % 2 == 0:
        print(__doc__)
        return 1
    pairs = list(zip(argv[1::2], argv[2::2]))
    for src, dst in pairs:
        convert(src, dst)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
