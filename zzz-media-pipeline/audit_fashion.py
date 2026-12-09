# -*- coding: utf-8 -*-
"""时装展示壁纸合集审计 (2026-12-09 用户质询: 简杜/安比/雨果/凯撒为何在时装合集).

1) 对指定代理人的 wiki 词条, 打印全部 (组, tab) 分类结果——看误收文件来自哪组哪tab;
2) 全量列出 时装展示壁纸合集\\, 用文件名的 tab 段反查 新闻海报/视频 同名物 → 嫌疑清单。
"""
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from hoyo_common import direct_session, fetch_tree, fetch_page, mapdesc_items
from wiki_agent_media import classify, name_prefix

ROOT = r"E:\Pictures\壁纸\绝区零"
FASHION = os.path.join(ROOT, "绝区零壁纸收录", "时装展示壁纸合集")

TARGETS = ("简·杜", "零号·安比", "雨果·维拉德", "凯撒·金")

S = direct_session()
agents = fetch_tree(S, 43)
print(f"channel43: {len(agents)} agents")

for pid, title in agents:
    if not any(t in title for t in TARGETS):
        continue
    page = fetch_page(S, pid)
    print(f"\n=== {title} (id={pid}) ===")
    for grp, tab, url in mapdesc_items(page):
        c = classify(grp, tab)
        tag = c[0] if c else "-"
        mark = " <<会收" if c else ""
        print(f"  [{tag}] 组={grp!r} tab={tab!r}{mark}")

# ---- 全量嫌疑审计: 时装合集文件名 tab 段 在 新闻海报/视频 中找同名 ----
print("\n\n======== 时装合集嫌疑审计 ========")
news_names = []
for sub in ("新闻", "公告", "活动"):
    d = os.path.join(ROOT, "新闻海报", sub)
    if os.path.isdir(d):
        news_names += os.listdir(d)
video_names = []
for sub in ("角色视频", "游戏视频"):
    d = os.path.join(ROOT, "视频", sub)
    if os.path.isdir(d):
        video_names += os.listdir(d)

suspects = []
for fn in sorted(os.listdir(FASHION)):
    stem = os.path.splitext(fn)[0]
    m = re.match(r"^(.+)-(.+)$", stem)  # {角色}-{tab}; 角色内含·, 用最后一个-切
    tab = m.group(2) if m else stem
    hits = [n for n in news_names if tab and tab in n]
    hits_v = [n for n in video_names if tab and tab in n]
    if hits or hits_v:
        suspects.append((fn, hits, hits_v))
        print(f"嫌疑: {fn}")
        for h in hits[:3]:
            print(f"    新闻: {h}")
        for h in hits_v[:3]:
            print(f"    视频: {h}")
print(f"\n共 {len(suspects)} 个嫌疑 / {len(os.listdir(FASHION))} 文件")
