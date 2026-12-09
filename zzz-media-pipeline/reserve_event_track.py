# -*- coding: utf-8 -*-
"""3.4 预约活动「决战于黎明之前」映像(壁纸)新增追踪 (established 2026-11-20).

背景：act.mihoyo.com/zzz/event/e20261120reserve-auy9i1 的映像集(壁纸)分三组
(柔光之影/长明之影/薪火之影)×各5张，共15张，需通关猜谜关卡逐张解锁，但全部
原图在上线当天就作为静态资源打包进了 commons js(images/bg-{组}-{序}.{hash}..jpg)，
无需登录即可直接抓取。本脚本不依赖解锁状态：

  1. 拉 index.html -> 解析 index_*.js 与 commons_*.js 地址(哈希随重新部署变化)
  2. 从 commons js 提取全部 images/bg-* 资产与 mi18n 项目号
  3. 拉 mi18n zh-cn.json，用 challenge-{组}-{序}-name 得到每张映像的角色名
  4. 对照 state\\reserve_event_state.json，新增的下载入库
  5. 落点：官方壁纸\\活动壁纸-决战于黎明之前-{NN}-{角色}.jpg (NN 全局序号)

用法：python reserve_event_track.py [--download]   # 缺省 dry 只报告
周常自动执行已挂 automation（周四 02:00，至 2027-01-14 共 8 次）。
"""
import argparse
import os
import re
import sys

import requests

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from hoyo_common import ROOT_ZZZ, UA, dl, load_state, save_state  # noqa: E402

EVENT = "https://act.mihoyo.com/zzz/event/e20261120reserve-auy9i1/"
PREFIX = "活动壁纸-决战于黎明之前"
DEST_DIR = os.path.join(ROOT_ZZZ, "官方壁纸")
STATE = "reserve_event_state.json"
SHARES_EXPECT = 15  # 猜谜格子的 share-* 图，只记录不下载


def new_session():
    s = requests.Session()
    s.trust_env = False  # miHoYo 国内域名直连，绕过 Clash
    s.headers.update({"User-Agent": UA, "Referer": EVENT + "index.html"})
    return s


def fetch_page(s, url):
    r = s.get(url, timeout=(20, 120))
    r.raise_for_status()
    return r.text


def parse_assets(s):
    """(bg_assets, mi18n_url) — bg_assets: {'1-1': full_url, ...} 按组序排序。"""
    html = fetch_page(s, EVENT + "index.html")
    js_urls = re.findall(r'(?:index|commons)_[0-9a-f]+\.js', html)
    assert js_urls, "index.html 中未找到活动 js"
    commons = None
    for name in js_urls:
        text = fetch_page(s, EVENT + name)
        if len(text) > 1_000_000:  # commons 是 6MB+ 大包
            commons = text
    assert commons, "未抓到 commons 主包"

    bg = {}
    for m in re.finditer(r'"images/(bg-\d+-\d+\.[0-9a-f]+\.\.jpg)"', commons):
        key = "-".join(m.group(1).split(".")[0].split("-")[1:])  # '1-1'
        bg[key] = EVENT + "images/" + m.group(1)
    mi18n_id_m = re.search(r"(m\d{8}[a-z0-9]+)", commons)
    assert bg, "commons 中未解析到 bg-* 资产"
    mi18n_url = (f"https://fastcdn.mihoyo.com/mi18n/nap_cn/{mi18n_id_m.group(1)}/"
                 f"{mi18n_id_m.group(1)}-zh-cn.json") if mi18n_id_m else None
    return bg, mi18n_url, commons


def name_map(mi18n):
    """'1-1' -> 角色名；取挑战关卡谜底名(challenge-{组}-{序}-name)。"""
    out = {}
    for k in list(mi18n):
        m = re.match(r"challenge-(\d+)-(\d+)-name$", k)
        if m and isinstance(mi18n[k], str):
            out[f"{m.group(1)}-{m.group(2)}"] = mi18n[k].strip()
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--download", action="store_true", help="实际下载入库")
    args = ap.parse_args()

    s = new_session()
    bg, mi18n_url, commons = parse_assets(s)
    share_n = len(set(re.findall(r'"images/share-\d+-\d+\.[0-9a-f]+\.\.jpg"', commons)))
    names = {}
    if mi18n_url:
        mi18n = s.get(mi18n_url, timeout=(20, 120)).json()
        names = name_map(mi18n)

    st = load_state(STATE, {"archived": {}})
    archived = st["archived"]  # '1-1' -> 落盘文件名

    # 全局序号 = 已归档的最大序号续排（先按组、序稳定排序）
    known = sorted(set(archived) | set(bg), key=lambda k: tuple(map(int, k.split("-"))))
    seq = {k: i + 1 for i, k in enumerate(known)}

    new_keys = [k for k in bg if k not in archived]
    report = [f"映像资产共 {len(bg)} 张（share 谜面图 {share_n} 张，不入库）",
              f"已归档 {len(archived)} 张，本次新增 {len(new_keys)} 张"]
    if not new_keys:
        print("\n".join(report))
        return

    os.makedirs(DEST_DIR, exist_ok=True)
    ok, fail = [], []
    for k in new_keys:
        role = names.get(k, "")
        fn = f"{PREFIX}-{seq[k]:02d}-{role}.jpg" if role else f"{PREFIX}-{seq[k]:02d}.jpg"
        dest = os.path.join(DEST_DIR, fn)
        if not args.download:
            report.append(f"[dry] 待下载 {k} {role} -> {fn}")
            continue
        try:
            dl(s, bg[k], dest)
            archived[k] = fn
            ok.append(f"{k} {role} -> {fn}")
        except Exception as e:  # noqa: BLE001
            fail.append(f"{k} {role}: {e}")
    if args.download:
        save_state(STATE, st)
        report += [f"下载成功 {len(ok)} 张"] + [f"  + {x}" for x in ok]
        if fail:
            report += [f"失败 {len(fail)} 张"] + [f"  - {x}" for x in fail]
    print("\n".join(report))


if __name__ == "__main__":
    main()
