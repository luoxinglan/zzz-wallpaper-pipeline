# -*- coding: utf-8 -*-
"""主题壁纸 intl 双分辨率包处置 (2026-12-09 用户裁定: 留分辨率高的).

规则: 文件名形如 主题壁纸-{系列}-{WxH}-{NN}.{ext} 的, 按 (系列, NN) 配对;
同 art (aHash hamming<=6) 且有多个分辨率 -> 只留像素面积最大的, 其余进回收站。
只有单一分辨率的 / 不匹配命名模式的 / 感知比对不过的 -> 一律不动。
用法: python dedup_dualres.py plan|execute
"""
import json
import os
import re
import sys
import time

PIPE = os.path.dirname(os.path.abspath(__file__))
DIR = r"E:\Pictures\壁纸\绝区零\主题壁纸"
LIST_OUT = os.path.join(PIPE, "state", "dedup_dualres_list.json")
MD_OUT = os.path.join(PIPE, "state", "dedup_dualres_list.md")

sys.path.insert(0, r"E:\Pictures\壁纸\壁纸更新工具")
from recycle_delete import recycle  # noqa: E402

from PIL import Image  # noqa: E402

NAME_RE = re.compile(r"^(主题壁纸-.+?)-(\d{3,5})x(\d{3,5})-(\d{1,4})\.(png|jpg|jpeg|webp)$", re.I)
EXT_RANK = {".png": 0, ".jpg": 1, ".jpeg": 1, ".webp": 2}


def ahash(path, size=8):
    try:
        im = Image.open(path).convert("L").resize((size, size), Image.LANCZOS)
    except Exception:
        return None
    px = list(im.getdata())
    avg = sum(px) / len(px)
    return [1 if p > avg else 0 for p in px]


def hamming(a, b):
    return sum(x != y for x, y in zip(a, b))


def main():
    mode = sys.argv[1] if len(sys.argv) > 1 else "plan"
    groups = {}
    singles = 0
    for fn in os.listdir(DIR):
        m = NAME_RE.match(fn)
        if not m:
            continue
        series, w, h, nn, ext = m.group(1), int(m.group(2)), int(m.group(3)), int(m.group(4)), m.group(5)
        groups.setdefault((series, nn), []).append(
            {"fn": fn, "path": os.path.join(DIR, fn), "w": w, "h": h, "ext": ext})
    plan = []
    for (series, nn), items in sorted(groups.items()):
        if len(items) < 2:
            singles += 1
            continue
        items.sort(key=lambda x: (-(x["w"] * x["h"]), EXT_RANK.get("." + x["ext"].lower(), 9), x["fn"]))
        keep = items[0]
        ha = ahash(keep["path"])
        drops = []
        if ha:
            for it in items[1:]:
                hb = ahash(it["path"])
                if hb and hamming(ha, hb) <= 6:
                    drops.append(it)
        plan.append({"series": series, "nn": nn, "keep": keep["fn"], "drops": [d["fn"] for d in drops]})
    queue = [os.path.join(DIR, d) for p in plan for d in p["drops"]]
    pairs = sum(1 for p in plan if p["drops"])
    lines = [f"# 主题壁纸双分辨率处置 {time.strftime('%Y-%m-%d %H:%M')}",
             f"配对组 {len(plan)} (单分辨率 {singles} 组不动)，其中同 art 多分辨率 {pairs} 组，待删 {len(queue)}", ""]
    for p in plan:
        if p["drops"]:
            lines.append(f"## {p['series']} #{p['nn']:02d}")
            lines.append(f"- 留: {p['keep']}")
            for d in p["drops"]:
                lines.append(f"- 删: {d}")
    open(MD_OUT, "w", encoding="utf-8").write("\n".join(lines))
    json.dump(plan, open(LIST_OUT, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print(f"配对组 {len(plan)} | 单分辨率不动 {singles} | 同art多分辨率 {pairs} | 待删 {len(queue)}")
    if mode != "execute":
        print("plan 完成，未删除。清单: " + MD_OUT)
        return
    ok = fail = 0
    for i in range(0, len(queue), 40):
        try:
            recycle(*queue[i:i + 40])
            ok += len(queue[i:i + 40])
        except Exception as e:
            fail += len(queue[i:i + 40])
            print(f"  回收失败({len(queue[i:i+40])}个): {e}")
    print(f"execute 完成: 回收站 {ok} 个, 失败 {fail} 个")


if __name__ == "__main__":
    main()
