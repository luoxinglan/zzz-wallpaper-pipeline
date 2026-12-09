# -*- coding: utf-8 -*-
"""库级判重索引预热/重建工具 (2026-12-09).

跑一遍把所有分区索引建好/刷新到最新（首次较慢，之后增量秒级）：
  - posters md5 索引 (收录+主线剧情+联动+新闻海报)
  - merge md5 索引 (收录+表情包)
  - intl md5 索引 (国际服壁纸+主题壁纸)
  - shoulu / intl aHash 分区缓存
用法: python index_warmup.py
"""
import os
import sys
import time

PIPE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, PIPE)
from library_index import LibraryIndex, AHashScope  # noqa: E402

WP = r"E:\Pictures\壁纸\绝区零"


def job(name, fn):
    t0 = time.time()
    r = fn()
    print(f"{name}: {r} ({time.time() - t0:.0f}s)", flush=True)


job("posters md5", lambda: LibraryIndex(
    [os.path.join(WP, "绝区零壁纸收录"), os.path.join(WP, "主线剧情"),
     os.path.join(WP, "联动"), os.path.join(WP, "新闻海报")],
    "library_index_posters.json").refresh()[0:2])

job("merge md5", lambda: LibraryIndex(
    [os.path.join(WP, "绝区零壁纸收录"), os.path.join(WP, "表情包")],
    "library_index.json").refresh()[0:2])

job("intl md5", lambda: LibraryIndex(
    [os.path.join(WP, "国际服壁纸"), os.path.join(WP, "主题壁纸")],
    "library_index_intl.json").refresh()[0:2])

_i = LibraryIndex([os.path.join(WP, "绝区零壁纸收录"), os.path.join(WP, "表情包")], "library_index.json")
asc1 = AHashScope("shoulu", [os.path.join(WP, "绝区零壁纸收录"), os.path.join(WP, "表情包")])
job("shoulu ahash", lambda: (asc1.ensure(), asc1.save())[0])
asc2 = AHashScope("intl", [os.path.join(WP, "国际服壁纸"), os.path.join(WP, "主题壁纸")])
job("intl ahash", lambda: (asc2.ensure(), asc2.save())[0])
print("ALL DONE", flush=True)
