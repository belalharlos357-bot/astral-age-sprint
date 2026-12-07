#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""把 keyframes.jpg 复制到输出目录的 entry.png 并打印路径（仅标准库）。"""
import os
import shutil


def main():
    here = os.path.dirname(os.path.abspath(__file__))
    # keyframes.jpg 与本文件同目录（仓库根目录形态）；沙盒只读运行亦可定位
    src = os.path.join(here, "keyframes.jpg")
    out_dir = os.environ.get("MAKEFUN_OUTPUT_DIR", "/output")
    os.makedirs(out_dir, exist_ok=True)
    dst = os.path.join(out_dir, "entry.png")
    shutil.copyfile(src, dst)
    print(dst)


if __name__ == "__main__":
    main()
