# -*- coding: utf-8 -*-
"""库内字节级重复处置工具 (2026-12-09, 用户逐条裁定政策).

输入: 上一轮全库扫描报告 (state\\dup_scan_report.md, 同名格式)。
政策 (2026-12-09 用户裁定):
  - 收录合集为主 > 主线剧情为主 > 联动为主 > 新闻海报 (败方, 一律删)
  - 新闻海报内部同图多期复用: 留最早一期 (同日 jpg/png 留 png, 同日变体名留规范名)
  - 收录内部复用: New Eridan 留「New Eridan」前缀官方全名 / Vol 高版本让位低版本 / EP合集留小序号
  - 意向影画: AI增强副本 ≡ 原图时删增强副本
  - 启动器首图官方复用 (日期系列语义): 保留两份, 不处置 (待单独裁定)
  - 内容不同的 -N 后缀变体: 不动
用法:
  python dedup_dispose.py plan      # 解析报告 -> state\\dedup_dispose_list.json + .md, 只列不删
  python dedup_dispose.py execute   # 按 list 全部进回收站
"""
import json
import os
import re
import sys
import time

PIPE = os.path.dirname(os.path.abspath(__file__))
ROOT = r"E:\Pictures\壁纸\绝区零"
REPORT = os.path.join(PIPE, "state", "dup_scan_report.md")
LIST_OUT = os.path.join(PIPE, "state", "dedup_dispose_list.json")
MD_OUT = os.path.join(PIPE, "state", "dedup_dispose_list.md")

sys.path.insert(0, r"E:\Pictures\壁纸\壁纸更新工具")
from recycle_delete import recycle  # noqa: E402

EXT_RANK = {".png": 0, ".jpg": 1, ".jpeg": 1, ".webp": 2, ".gif": 3}


def parse_groups(md_path):
    groups, cur = [], None
    for line in open(md_path, encoding="utf-8"):
        line = line.rstrip("\n")
        m = re.match(r"^### 组（(\d+) 份.*md5=([0-9a-f]+)", line)
        if m:
            cur = {"md5": m.group(2), "paths": []}
            groups.append(cur)
            continue
        if cur is not None:
            if line.startswith("- ") and line[2:].strip().startswith("E:"):
                cur["paths"].append(line[2:].strip())
            else:
                cur = None  # 非"- E:\..."行即结束当前组（防统计行混入）
    return [g for g in groups if len(g["paths"]) > 1]


def top(p):
    return os.path.relpath(p, ROOT).split(os.sep)[0]


def date_of(p):
    m = re.match(r"(\d{8})-", os.path.basename(p))
    return m.group(1) if m else "99999999"


def keep_key(p):
    b = os.path.basename(p)
    return (date_of(p), EXT_RANK.get(os.path.splitext(b)[1].lower(), 9),
            len(re.findall(r"\s", b)), b)


def pick(paths):
    """(keep, drops, tag) per 2026-12-09 policy; None keep = 不处置."""
    tops = {top(p) for p in paths}
    sl = [p for p in paths if top(p) == "绝区零壁纸收录"]
    zx = [p for p in paths if top(p) == "主线剧情"]
    ld = [p for p in paths if top(p) == "联动"]
    ns = [p for p in paths if top(p) == "新闻海报"]
    qd = [p for p in paths if top(p) == "启动器首图"]

    if qd and len(tops) == 1:
        return None, [], "首图官方复用：保留两份（日期系列语义），不处置"
    ai = [p for p in paths if "AI增强" in p.split(os.sep)]
    if ai and len(ai) < len(paths):
        keep = sorted([p for p in paths if p not in ai], key=keep_key)[0]
        return keep, [p for p in paths if p != keep], "AI增强≡原图：留原图删增强副本"
    if sl:
        base = os.path.join(ROOT, "绝区零壁纸收录")
        subs = {os.path.relpath(os.path.dirname(p), base) for p in sl}
        non_sl = [p for p in paths if p not in sl]
        if len(subs) > 1:
            # 收录内跨合集官方复用（如 时装≡节日）：两合集各自词条内容，收录侧全留
            if not non_sl:
                return None, [], "收录跨合集复用：两合集各自词条内容，全留待裁定"
            keep = sorted(sl, key=keep_key)[0]
            return keep, non_sl, "收录跨合集复用：收录侧全留，删非收录败方"
        pref = [p for p in sl if os.path.basename(p).startswith("New Eridan")]
        keep = sorted(pref or sl, key=keep_key)[0]
        return keep, [p for p in paths if p != keep], "收录合集为主"
    if zx:
        keep = sorted(zx, key=keep_key)[0]
        return keep, [p for p in paths if p != keep], "主线剧情为主"
    if ld:
        keep = sorted(ld, key=keep_key)[0]
        return keep, [p for p in paths if p != keep], "联动为主"
    if ns:
        keep = sorted(ns, key=keep_key)[0]
        return keep, [p for p in paths if p != keep], "新闻海报内部复用：留最早"
    # 未覆盖的组合（如 收录内跨合集 官方复用）默认不处置，交用户裁定
    return None, [], "未覆盖组合：保留全部，待裁定"


def main():
    mode = sys.argv[1] if len(sys.argv) > 1 else "plan"
    groups = parse_groups(REPORT)
    plan = []
    for g in groups:
        keep, drops, tag = pick(g["paths"])
        plan.append({"md5": g["md5"], "keep": keep, "drops": drops, "tag": tag})
    n_drop = sum(len(x["drops"]) for x in plan)
    untouched = [x for x in plan if not x["drops"]]

    by_tag = {}
    for x in plan:
        by_tag.setdefault(x["tag"], 0)
        by_tag[x["tag"]] += len(x["drops"])

    lines = [f"# 字节级重复处置清单 {time.strftime('%Y-%m-%d %H:%M')}",
             f"重复组 {len(plan)}，待删除 {n_drop}，不处置组 {len(untouched)}", ""]
    for tag, n in sorted(by_tag.items(), key=lambda kv: -kv[1]):
        lines.append(f"- {tag}: {n}")
    lines.append("")
    for x in plan:
        lines.append(f"## [{x['tag']}] md5={x['md5']}")
        lines.append(f"- 保留: {x['keep'] or '（全部保留）'}")
        for d in x["drops"]:
            lines.append(f"- 删: {d}")
        lines.append("")
    open(MD_OUT, "w", encoding="utf-8").write("\n".join(lines))
    json.dump(plan, open(LIST_OUT, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print(f"组 {len(plan)} | 待删 {n_drop} | 不处置 {len(untouched)}")
    for tag, n in sorted(by_tag.items(), key=lambda kv: -kv[1]):
        print(f"  {tag}: {n}")
    if mode != "execute":
        print("plan 完成，未删除。清单: " + MD_OUT)
        return
    ok = fail = 0
    queue = [d for x in plan for d in x["drops"]]
    for i in range(0, len(queue), 40):
        try:
            recycle(*queue[i:i + 40])
            ok += len(queue[i:i + 40])
        except Exception as e:
            fail += len(queue[i:i + 40])
            print(f"  回收失败({len(queue[i:i+40])}个): {e}")
    print(f"execute 完成: 回收站 {ok} 个, 失败 {fail} 个")
    # 清单归档为已执行
    os.replace(LIST_OUT, LIST_OUT.replace(".json", f"_{time.strftime('%Y%m%d')}.json"))


if __name__ == "__main__":
    main()
