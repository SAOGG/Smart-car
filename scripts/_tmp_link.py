# -*- coding: utf-8 -*-
"""修 Lib/cam 那份说明里的相对链接：文件从 Drive/ 挪到 Lib/cam/ 后深了一层。"""
import io
import os

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
p = os.path.join(ROOT, "Lib", "cam", "OV7670参数与接口说明.md")
text = io.open(p, "rb").read().decode("gbk")
old = "../摄像头50FPS实验说明_20260915.md"
new = "../../docs/records/摄像头50FPS实验说明_20260915.md"
n = text.count(old)
assert n, "没找到待修链接"
text = text.replace(old, new)
io.open(p, "wb").write(text.replace("\r\n", "\n").replace("\n", "\r\n").encode("gbk"))
print("修 %d 处，链接目标存在：%s" % (n, os.path.isfile(os.path.join(ROOT, "docs", "records", "摄像头50FPS实验说明_20260915.md"))))
