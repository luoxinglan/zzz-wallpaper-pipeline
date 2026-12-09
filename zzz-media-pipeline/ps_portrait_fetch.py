# -*- coding: utf-8 -*-
"""Steam Deck 竖版封面跟踪管线 (built 2026-11-29).

官方来源: PlayStation Store concept 页的 PORTRAIT_BANNER 图 (1440x2160, 2:3 竖版 boxart,
即 PS/Xbox 风格竖图; 崩铁无 Xbox 版, PS 是两游戏唯一共同官方竖图渠道)。
games.list 上架状态: ZZZ=concept/10009763 (PS5 2024-07-04), 崩铁=concept/10005275 (PS5 2023-10-11)。

跟踪: 每轮拉 concept 页解析 PORTRAIT_BANNER url, 与 state 对比; 变更则下载新图并存档旧版。
落点: E:\\Pictures\\壁纸\\Deck游戏素材\\{游戏名}\\竖版封面-{下载日YYYYMMDD}.jpg (PS 图保持 jpg)
网络: store.playstation.com 境外站, 必须走 Clash 127.0.0.1:7897 (代理挂了会 fail, run_all 有失败隔离)。
Usage: python ps_portrait_fetch.py dry|download
"""
import json
import os
import re
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import requests

ROOT_WP = r"E:\Pictures\壁纸"
STATE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "state", "ps_portrait_state.json")
PX = {"http": "http://127.0.0.1:7897", "https": "http://127.0.0.1:7897"}
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36")

GAMES = {  # 游戏名 -> PS Store concept id (新增游戏在此追加)
    "绝区零": "10009763",
    "崩坏星穹铁道": "10005275",
}
PORTRAIT_RE = re.compile(
    r'"role":"PORTRAIT_BANNER","type":"IMAGE","url":"(https://image\.api\.playstation\.com[^"]+)"')


def fetch_portrait(pid):
    url = f"https://store.playstation.com/en-us/concept/{pid}"
    r = requests.get(url, proxies=PX, headers={"User-Agent": UA}, timeout=(20, 90))
    r.raise_for_status()
    m = PORTRAIT_RE.search(r.text)
    return (m.group(1).replace("\\u0026", "&") if m else None)


def main():
    mode = sys.argv[1] if len(sys.argv) > 1 else "dry"
    state = {}
    if os.path.exists(STATE):
        state = json.load(open(STATE, encoding="utf-8"))
    day = time.strftime("%Y%m%d")
    n_new = 0
    for name, pid in GAMES.items():
        try:
            url = fetch_portrait(pid)
        except Exception as e:
            print(f"[{name}] 拉取失败: {e}")
            continue
        if not url:
            print(f"[{name}] 页面无 PORTRAIT_BANNER")
            continue
        cur = state.get(name, {})
        if cur.get("url") == url:
            print(f"[{name}] 未变化 {url[:90]}")
            continue
        print(f"[{name}] {'新增' if not cur else '变更'}: {url[:90]}")
        dest_dir = os.path.join(ROOT_WP, "Deck游戏素材", name)
        dest = os.path.join(dest_dir, f"竖版封面-{day}.jpg")
        if os.path.exists(dest):
            print(f"  exists: {dest}")
        elif mode != "download":
            print(f"  [dry] 将下载 -> {dest}")
        else:
            os.makedirs(dest_dir, exist_ok=True)
            r = requests.get(url, proxies=PX, headers={"User-Agent": UA}, timeout=(20, 180))
            r.raise_for_status()
            with open(dest, "wb") as f:
                f.write(r.content)
            print(f"  下载: {dest} {len(r.content)//1024}KB")
        state[name] = {"url": url, "last_day": day}
        n_new += 1
        time.sleep(0.5)
    if mode == "download":
        os.makedirs(os.path.dirname(STATE), exist_ok=True)
        json.dump(state, open(STATE, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print(f"新增 {n_new}")


if __name__ == "__main__":
    main()
