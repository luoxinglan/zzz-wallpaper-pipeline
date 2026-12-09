# -*- coding: utf-8 -*-
"""审计II: 全部67词条的分类面 + 疑似误收 tab 的现行组别归属（决定删除后会不会被重新下载）."""
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from hoyo_common import direct_session, fetch_tree, fetch_page, mapdesc_items
from wiki_agent_media import classify

SUSPECT_TABS = ("惊魂午夜", "银锋解放", "油塘月色", "今夜·银月狩约", "墨形影踪",
                "从周一到周五", "暖霞拾光", "影池独舞", "月夜密语", "银心锡兵")

S = direct_session()
agents = fetch_tree(S, 43)
print(f"channel43: {len(agents)} agents")

will_collect = []   # 现行分类器会收的 (角色, 组, tab)
suspect_where = []  # 疑似 tab 的 (角色, 组, tab)
for pid, title in agents:
    page = None
    for _ in range(3):  # 已知 wiki quirk: retcode=0 无 data.page, 重试
        page = fetch_page(S, pid)
        if page:
            break
        time.sleep(1)
    if not page:
        print(f"[!!] {title} 词条页取不到")
        continue
    for grp, tab, url in mapdesc_items(page):
        c = classify(grp, tab)
        if c:
            will_collect.append((title, grp, tab))
        if any(s in (tab or "") for s in SUSPECT_TABS):
            suspect_where.append((title, grp, tab))
    time.sleep(0.1)

print("\n== 疑似 tab 现行组别 ==")
for t, g, b in suspect_where:
    print(f"  {t} :: 组={g!r} tab={b!r}")

print("\n== 现行分类器会收的具名 tab（按时装组归并展示）==")
from collections import Counter
grp_count = Counter(g for _, g, _ in will_collect)
for g, n in grp_count.items():
    print(f"  组 {g!r}: {n} 个")
named = [(t, g, b) for t, g, b in will_collect
         if g != "角色展示" or not b.startswith("时装展示")]
print("\n== 角色展示组以外的会收项（全是老规则收的具名标签）==")
for t, g, b in named:
    print(f"  {t} :: {g!r} :: {b!r}")
