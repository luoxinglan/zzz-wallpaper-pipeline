# -*- coding: utf-8 -*-
"""更新海报: 官网 ch278新闻/279公告/280活动 -> per-post sContent big images
(width>=1200px, ratio 1/3.2~3.2) -> 新闻海报\\{新闻|公告|活动}\\.

Usage: python news_posters_hires.py dry|download  (default dry)
- 3 download threads, direct connection (bypass Clash), resumable state
  state/news_hires_state.json {"<iInfoId>": {"stem","n","ch"}}.
- stem = YYYYMMDD-{sTitle}; first image plain stem.ext, later stem(k).ext.
- on success any old 940x529 banner sharing the stem is sent to the recycle bin.
- full backfill is ~1600 posts / several hours; incremental runs are minutes.
"""
import io
import os
import re
import sys
import threading
import time
import concurrent.futures as cf

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from hoyo_common import (ROOT_ZZZ, ZZZ_CN_APP, direct_session, get_recycle,
                         load_state, save_state, sanitize)
from library_index import LibraryIndex, md5b

from PIL import Image

# 2026-12-09 用户裁定: 新闻海报是败方——与 收录/主线剧情/联动 重复的图不收,
# 与新闻海报内已有图重复(官方复用 banner)的也不收(留最早)。md5 库级索引判重。

CHANNELS = {278: "新闻", 279: "公告", 280: "活动"}
STATE = "news_hires_state.json"
MIN_W = 1200
RATIO_LO, RATIO_HI = 1 / 3.2, 3.2
OLD_BANNER = (940, 529)

_state_lock = threading.Lock()


def list_items(S, chan):
    out, page = [], 1
    while True:
        j = S.get(f"{ZZZ_CN_APP}/getContentList",
                  params={"iChanId": chan, "iPageSize": 50, "iPage": page,
                          "sLangKey": "zh-cn"}, timeout=60).json()
        d = j.get("data") or {}
        lst = d.get("list") or []
        if not lst:
            break
        out += lst
        if page * 50 >= (d.get("iTotal") or 0):
            break
        page += 1
        time.sleep(0.1)
    return out


def process(S, recycle, item, chan_id, chan_name, state, mode, idx=None):
    iid = str(item["iInfoId"])
    if iid in state:
        return (0, 0)
    title = item.get("sTitle") or ""
    date = (item.get("dtCreateTime") or "")[:10].replace("-", "")
    stem = f"{date}-{sanitize(title)}" if date else sanitize(title)
    content = item.get("sContent") or ""
    srcs = re.findall(r'<img[^>]+src="([^"]+)"', content)
    dest_dir = os.path.join(ROOT_ZZZ, "新闻海报", chan_name)
    saved = dup_skipped = 0
    for u in srcs:
        try:
            r = S.get(u, timeout=(20, 120))
            r.raise_for_status()
            im = Image.open(io.BytesIO(r.content))
            w, h = im.size
        except Exception:
            continue
        if w < MIN_W or not (RATIO_LO <= w / h <= RATIO_HI):
            continue
        # 库级判重（download 才建索引；dry 不构建，只看状态）
        if idx is not None and idx.find_md5(md5b(r.content)):
            dup_skipped += 1
            continue
        ext = "png" if im.format == "PNG" else "jpg"
        saved += 1
        name = f"{stem}.{ext}" if saved == 1 else f"{stem}({saved}).{ext}"
        if mode == "download":
            dest = os.path.join(dest_dir, name)
            with open(dest, "wb") as f:
                f.write(r.content)
            idx.add_file(dest)
            # replace legacy 940x529 banner for the same stem
            for fn in os.listdir(dest_dir):
                if fn.startswith(stem) and fn != name:
                    p = os.path.join(dest_dir, fn)
                    try:
                        if Image.open(p).size == OLD_BANNER:
                            recycle(p)
                            print("  回收旧banner:", fn)
                    except Exception:
                        pass
    if mode == "download":
        with _state_lock:
            state[iid] = {"stem": stem, "n": saved, "ch": str(chan_id)}
            save_state(STATE, state)
    return (saved, dup_skipped)


def main():
    mode = sys.argv[1] if len(sys.argv) > 1 else "dry"
    S = direct_session()
    recycle = get_recycle()
    state = load_state(STATE, {})
    idx = None
    if mode == "download":
        # 判重范围: 败方政策的四大类目 (收录/主线剧情/联动/新闻海报自身)
        idx = LibraryIndex([os.path.join(ROOT_ZZZ, "绝区零壁纸收录"),
                            os.path.join(ROOT_ZZZ, "主线剧情"),
                            os.path.join(ROOT_ZZZ, "联动"),
                            os.path.join(ROOT_ZZZ, "新闻海报")],
                           cache_name="library_index_posters.json")
        n_hash, n_gone, dt = idx.refresh()
        if n_hash or n_gone:
            print(f"库级索引刷新: 新哈希 {n_hash} 失效 {n_gone} ({dt:.0f}s)")
    todo_all = saved_all = dup_all = 0
    for chan_id, chan_name in CHANNELS.items():
        items = list_items(S, chan_id)
        pending = [it for it in items if str(it["iInfoId"]) not in state]
        todo_all += len(pending)
        print(f"ch{chan_id} {chan_name}: {len(items)} 帖, 待处理 {len(pending)}")
        if mode == "dry":
            for it in pending[:5]:
                date = (it.get("dtCreateTime") or "")[:10].replace("-", "")
                print("  dry:", f"{date}-{sanitize(it.get('sTitle') or '')}")
            continue
        with cf.ThreadPoolExecutor(max_workers=3) as ex:
            futs = [ex.submit(process, S, recycle, it, chan_id, chan_name, state, mode, idx)
                    for it in pending]
            for i, f in enumerate(cf.as_completed(futs), 1):
                sv, dp = f.result()
                saved_all += sv
                dup_all += dp
                if i % 25 == 0:
                    print(f"  进度 {i}/{len(pending)}", flush=True)
    if idx is not None:
        idx.save()
    print(f"待处理总计 {todo_all}，{'已全部处理' if mode == 'download' else 'dry 未处理'}"
          + (f"（存 {saved_all}，判重弃收 {dup_all}）" if mode == "download" else ""))


if __name__ == "__main__":
    main()
