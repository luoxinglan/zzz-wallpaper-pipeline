# -*- coding: utf-8 -*-
"""米哈游启动器版本首图 + Deck 版本竖图管线 (2026-11-29 建; 2026-11-30 扩展).

HoYoPlay CN API (launcher_id=jGHBHlcOq1 是 CN, jGHBHme3tW 是旧版会 launcher not found;
路径必须含 /api/ 段且带 launcher_mark=1_1, 否则 -1001 invalid params):
  GET https://hyp-api.mihoyo.com/hyp/hyp-connect/api/getAllGameBasicInfo
      ?launcher_id=jGHBHlcOq1&language=zh-cn&launcher_mark=1_1
各游戏 backgrounds[0]:
  background.url = 每版本无文字静态底图 (webp, 2560x1440)
  video.url      = 动态视频背景 webm (本管线只收静态底图)
落点1 首图: {游戏根}\启动器首图\启动器首图-{YYYYMMDD}.png
落点2 竖图: 壁纸/Deck游戏素材/{游戏}/版本竖图/版本竖图-{YYYYMMDD}.jpg
  2560x1440 -> 960x1440 (2:3, Deck 600x900 同比例). 裁切口径沿用 sess_955a8cfa
  人工确认的做法(取人物窗口, 右侧 ZZZ 0.74 / 居中 HSR 0.55; 逐图 override 见 OVERRIDES)
历史: hoyoarchive 归档站已回填 ZZZ 22张(2025-08起) / HSR 16张(2025-08起)
Usage: python launcher_bg_fetch.py dry|download
"""
import hashlib
import io
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from hoyo_common import ROOT_ZZZ, direct_session, load_state, save_state
from library_index import md5f
from PIL import Image

API = "https://hyp-api.mihoyo.com/hyp/hyp-connect/api/getAllGameBasicInfo"
PARAMS = {"launcher_id": "jGHBHlcOq1", "language": "zh-cn", "launcher_mark": "1_1"}
STATE = "launcher_bg_state.json"
DAY_RE = re.compile(r"/launcher-public/(\d{4})/(\d{2})/(\d{2})/")
DECK_ROOT = r"E:\Pictures\壁纸\Deck游戏素材"

GAMES = [
    {"biz": "nap_cn", "name": "绝区零", "root": ROOT_ZZZ, "offset": 0.74},
    {"biz": "hkrpg_cn", "name": "崩坏星穹铁道",
     "root": r"E:\Pictures\壁纸\崩坏星穹铁道", "offset": 0.55},
]

# 逐图人工确认过的裁切偏移 (biz, day) -> fraction
OVERRIDES = {
    ("nap_cn", "20251226"): 0.53, ("nap_cn", "20260119"): 0.53,
    ("nap_cn", "20260128"): 0.63, ("nap_cn", "20260210"): 0.80,
    ("nap_cn", "20260723"): 0.53, ("nap_cn", "20260826"): 0.53,
}
CW = 960  # 1440h -> 2:3 竖版宽


def fetch_bgs(S):
    j = S.get(API, params=PARAMS, timeout=60).json()
    assert j.get("retcode") == 0, (j.get("retcode"), j.get("message"))
    out = {}
    for gi in (j.get("data") or {}).get("game_info_list") or []:
        biz = (gi.get("game") or {}).get("biz")
        bgs = gi.get("backgrounds") or []
        if biz and bgs:
            out[biz] = bgs[0]
    return out


def derive_vertical(src, name, day, biz, offset):
    dst_dir = os.path.join(DECK_ROOT, name, "版本竖图")
    os.makedirs(dst_dir, exist_ok=True)
    dst = os.path.join(dst_dir, f"版本竖图-{day}.jpg")
    if os.path.exists(dst):
        return None
    im = Image.open(src).convert("RGB")
    W, H = im.size
    frac = OVERRIDES.get((biz, day), offset)
    x0 = int((W - CW) * frac)
    im.crop((x0, 0, x0 + CW, H)).save(dst, quality=95)
    return dst


def main():
    mode = sys.argv[1] if len(sys.argv) > 1 else "dry"
    S = direct_session()
    state = load_state(STATE, {})
    # 旧平铺结构 -> {"games": {...}}
    if "bg_id" in state and "games" not in state:
        state = {"games": {"nap_cn": {"bg_id": state.get("bg_id"),
                                      "url": state.get("url", ""),
                                      "history": state.get("history", [])}}}
    gs = state.setdefault("games", {})
    try:
        bgs = fetch_bgs(S)
    except Exception as e:
        print(f"API 失败: {e}")
        print("新增 0")
        return
    n_new = 0
    for g in GAMES:
        biz, name, root, off = g["biz"], g["name"], g["root"], g["offset"]
        b = bgs.get(biz)
        if not b:
            print(f"[{name}] 无背景数据")
            continue
        bid = b.get("id", "")
        url = (b.get("background") or {}).get("url", "")
        m = DAY_RE.search(url)
        day = f"{m.group(1)}{m.group(2)}{m.group(3)}" if m else ""
        st = gs.setdefault(biz, {"bg_id": "", "url": "", "history": []})
        reuse = ""  # 官方复用旧图时记录复用对象文件名
        print(f"[{name}] bg={bid} day={day} {'未变化' if bid == st.get('bg_id') else '变化'}")
        dest = os.path.join(root, "启动器首图", f"启动器首图-{day}.png") if day else ""
        if bid == st.get("bg_id"):
            if dest and os.path.exists(dest):
                v = derive_vertical(dest, name, day, biz, off)
                if v:
                    print(f"  补派生竖图: {os.path.basename(v)}")
                    n_new += 1
            continue
        if dest and os.path.exists(dest):
            print(f"  首图已存在: {os.path.basename(dest)}")
        elif mode != "download":
            print(f"  [dry] 将下载 -> {dest}")
            n_new += 1
            continue
        else:
            os.makedirs(os.path.dirname(dest), exist_ok=True)
            r = S.get(url, timeout=(20, 300))
            r.raise_for_status()
            data = r.content
            hb = hashlib.md5(data).hexdigest()
            reuse = ""
            bg_dir = os.path.dirname(dest)
            for fn in os.listdir(bg_dir):
                if fn.lower().endswith(".png"):
                    p = os.path.join(bg_dir, fn)
                    try:
                        if md5f(p) == hb:
                            reuse = fn
                            break
                    except OSError:
                        pass
            if reuse:
                # 官方换 bg_id 但复用旧图（20251226≡20260119 先例）：不落盘不派生，
                # 只记录状态，避免日期系列里出现字节级重复
                print(f"  官方复用首图: 与 {reuse} 字节相同，不落盘（bg_id 仍记录）")
            else:
                im = Image.open(io.BytesIO(data))
                im.save(dest)
                print(f"  下载: {os.path.basename(dest)} {im.size}")
                n_new += 1
        if mode == "download" and dest and os.path.exists(dest):
            v = derive_vertical(dest, name, day, biz, off)
            if v:
                print(f"  竖图: {os.path.basename(v)}")
        st["bg_id"] = bid
        st["url"] = url
        hist = st.setdefault("history", [])
        if not any(h.get("id") == bid for h in hist):
            ent = {"id": bid, "url": url, "day": day,
                   "file": os.path.basename(dest) if (day and os.path.exists(dest)) else ""}
            if reuse:
                ent["reused"] = reuse
            hist.append(ent)
    if mode == "download":
        save_state(STATE, state)
    print(f"新增 {n_new}")


if __name__ == "__main__":
    main()
