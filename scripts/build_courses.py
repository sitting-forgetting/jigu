#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""汇总生成多课程数据：data/course_*.json 与 data/courses.json。

用法：python3 scripts/build_courses.py
"""
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
DATA = os.path.join(ROOT, "data")
sys.path.insert(0, HERE)

import course_lilun
import course_gudai
import course_xiandangdai
import course_gudaihanyu
import course_yuyan
import course_piping


def save(name, obj):
    path = os.path.join(DATA, name)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=1)
    os.replace(tmp, path)


def gudwen_meta():
    with open(os.path.join(DATA, "textbook.json"), encoding="utf-8") as f:
        tb = json.load(f)
    return {
        "id": "gudwen", "name": "古典文献学", "short": "古典文献学", "file": "textbook.json",
        "desc": "以张三夕《中国古典文献学》（第二版）为主线，同时对照周少川、孙钦善、杜泽逊、郭英德、项楚五种教材的目录与主题骨架",
        "stats": tb["stats"],
        "ui": {
            "lede": "以张三夕《中国古典文献学》（第二版）的 11 个知识单元为经，把周少川、孙钦善、杜泽逊、郭英德、项楚五家教材的目录与章节位置横向对齐：谁设了专章、谁并入别章、谁换了讲法，一眼可见。",
            "skel_note": "各列独立滚动，逐章对照章节安排与起讫页码",
        },
        "order": 1,
    }


def main():
    courses = []
    g = gudwen_meta()
    courses.append(g)
    for order, mod in enumerate([course_lilun, course_gudai, course_xiandangdai, course_gudaihanyu, course_yuyan, course_piping], start=2):
        data, meta = mod.build()
        meta["order"] = order
        save(meta["file"], data)
        courses.append(meta)
        print(f"✓ {meta['id']:12s} {meta['name']:10s} 书 {meta['stats']['full_toc_books']} · 单元 {meta['stats']['units']} · 文件 {meta['file']}")
    save("courses.json", {"default": "gudwen", "courses": courses})
    print("已写入 data/courses.json，共", len(courses), "门课程")


if __name__ == "__main__":
    main()
