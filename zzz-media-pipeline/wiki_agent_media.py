# -*- coding: utf-8 -*-
"""更新代理人媒体: wiki channel 43 -> map_desc tab classification.

Usage: python wiki_agent_media.py dry|download  (default dry — review first!)
Collected (2026-12-09 用户分类定案):
  时装展示N + 「时装」类词条(时装[...]上线公告/法厄同时装等, 标题含「时装」)
                       -> 绝区零壁纸收录\\时装展示壁纸合集\\{prefix}-{tab}.ext
  具名皮肤 tab (角色展示组具名标签, 有皮肤非原皮的立绘, 如 暖霞拾光)
                       -> 绝区零壁纸收录\\角色立绘合集\\{角色}-{标签}.ext
  未归档影像N          -> 绝区零\\未归档影像\\{角色}-未归档影像N.ext
  采访手记N            -> 绝区零\\采访手记\\{角色}-采访手记N.ext
Skipped: 技能/强化/动画/卡片/机制/影画展示(mindscapes_fill 管线)/默认标题/攻略…
  以及「媒体物料」组全部(PV/活动/公告 art 永不收) + is_promo_art 交叉防线
  (手办/新品情报/潜能激发/动画短片类新闻或视频同名 → 宣传 art)。
系列边界(2026-10 确认): 采访手记官方到雨果篇为止、未归档影像 20 角色已全覆盖,
勿再主动排查缺口。
"""
import os
import re
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from hoyo_common import (ROOT_ZZZ, direct_session, dl, ext_of, fetch_page,
                         fetch_tree, mapdesc_items, sanitize)

FASHION_DIR = os.path.join(ROOT_ZZZ, "绝区零壁纸收录", "时装展示壁纸合集")  # 2026-11-29 拆分: 词条1990镜像留 New Eridan 时尚, 时装系列移此
PORTRAIT_DIR = os.path.join(ROOT_ZZZ, "绝区零壁纸收录", "角色立绘合集")  # 2026-12-09 用户分类: 具名皮肤立绘 ≠ 时装展示, 单独归档
UNARC_DIR = os.path.join(ROOT_ZZZ, "未归档影像")
NOTES_DIR = os.path.join(ROOT_ZZZ, "采访手记")

# generic action/UI labels never collected as 时装名
GENERIC_RE = re.compile(
    r"(待机|入场|退场|登场|特写|战败|动画|强化|档案|卡片|默认|攻略|头像|图标|待机动作|展示\d*$)")
EXACT_SKIP = {"普攻", "闪避", "支援技", "特殊技", "终结技", "核心技", "连携技", "总计",
              "普通攻击强化", "闪避强化", "核心技强化"}

# 2026-12-09 用户质询后收紧: 具名 tab 规则只认「角色展示」组（wiki 现行组名;
# 旧代码写的是「媒介物料」早已失配，PV/活动/公告 art 全挂在「媒体物料」组，天然不收）。
# 另加交叉防线: 具名 tab 若命中 手办/新品情报/潜能激发/动画短片 类新闻，或与视频
# 库文件同名 → 是宣传 art 非时装，跳过（2026-12-09 误收事故: 简杜-惊魂午夜/
# 安比-银锋解放/雨果-今夜·银月狩约/凯撒-油塘月色，已清）。
PROMO_RE = re.compile(r"(手办|新品情报|潜能激发|动画短片)")
_FASHION_DIRS_HINT = os.path.join(ROOT_ZZZ, "新闻海报")
_VIDEO_DIR_HINT = os.path.join(ROOT_ZZZ, "视频")
_news_stems_cache = None
_video_names_cache = None


def _load_crossref():
    global _news_stems_cache, _video_names_cache
    if _news_stems_cache is None:
        _news_stems_cache = set()
        for sub in ("新闻", "公告", "活动"):
            d = os.path.join(_FASHION_DIRS_HINT, sub)
            if os.path.isdir(d):
                _news_stems_cache.update(os.listdir(d))
        _video_names_cache = set()
        for sub in ("角色视频", "游戏视频"):
            d = os.path.join(_VIDEO_DIR_HINT, sub)
            if os.path.isdir(d):
                _video_names_cache.update(os.listdir(d))
    return _news_stems_cache, _video_names_cache


def is_promo_art(tab):
    """具名 tab 命中宣传类新闻或视频同名 → 判为 promo art 非时装."""
    news, vids = _load_crossref()
    for n in news:
        if PROMO_RE.search(n) and tab in n:
            return True
    return any(tab in v for v in vids)


def name_prefix(title):
    """Wiki title -> filename prefix. 日式名不加空格 (星见 雅 -> 星见雅)."""
    p = sanitize(title)
    if re.fullmatch(r"[\u4e00-\u9fff]{2,4} [\u4e00-\u9fff]{1,3}", p):
        p = p.replace(" ", "")
    return p


def classify(grp, tab, entry_is_fashion=False):
    """tab -> (kind, filename_stem_without_ext) or None to skip.

    2026-12-09 用户分类定案:
      fashion  时装 = 时装展示N 系列 + 词条标题含「时装」的上线公告词条图
               -> 绝区零壁纸收录\\时装展示壁纸合集\\
      portrait 角色立绘 = 代理人词条「角色展示」组的具名皮肤 tab（有皮肤非原皮、
               但不是时装展示） -> 绝区零壁纸收录\\角色立绘合集\\
    其余: 未归档影像N / 采访手记N 照旧; PV/活动/公告 art 挂「媒体物料」组永不收。
    """
    tab = (tab or "").strip()
    if not tab:
        return None
    m = re.fullmatch(r"未归档影像(\d+)", tab)
    if m:
        return "unarc", f"未归档影像{m.group(1)}"
    m = re.fullmatch(r"采访手记(\d+)", tab)
    if m:
        return "notes", f"采访手记{m.group(1)}"
    m = re.fullmatch(r"时装展示(\d+)", tab)
    if m:
        return "fashion", tab
    named_ok = (tab not in EXACT_SKIP and not GENERIC_RE.search(tab)
                and not re.fullmatch(r"影画展示\d+", tab))
    if not named_ok:
        return None
    if entry_is_fashion:
        # 「时装」类词条（时装[...]即将上线/现已上线、铃哲夏日时装、法厄同时装等）:
        # 词条内全部具名图都算时装公告
        return "fashion", tab
    if grp == "角色展示" and not is_promo_art(tab):
        return "portrait", tab  # 具名皮肤立绘
    return None


def main():
    mode = sys.argv[1] if len(sys.argv) > 1 else "dry"
    S = direct_session()
    dirs = {"fashion": FASHION_DIR, "portrait": PORTRAIT_DIR,
            "unarc": UNARC_DIR, "notes": NOTES_DIR}
    counts = {"fashion": 0, "portrait": 0, "unarc": 0, "notes": 0}
    n_new = 0
    for pid, title in fetch_tree(S, 43):
        page = fetch_page(S, pid)
        prefix = name_prefix(title)
        entry_is_fashion = "时装" in (title or "")
        for grp, tab, url in mapdesc_items(page):
            c = classify(grp, tab, entry_is_fashion)
            if not c:
                continue
            kind, stem = c
            fn = f"{prefix}-{sanitize(stem)}.{ext_of(url)}"
            dest = os.path.join(dirs[kind], fn)
            if os.path.exists(dest):
                continue
            counts[kind] += 1
            print(f"[{kind}] {prefix} :: {tab} -> {fn}")
            if mode == "download":
                dl(S, url, dest)
                time.sleep(0.15)
            n_new += 1
    print(f"汇总 fashion={counts['fashion']} portrait={counts['portrait']} "
          f"unarc={counts['unarc']} notes={counts['notes']}，"
          f"新增 {n_new if mode == 'download' else 0}（dry 未下载）")


if __name__ == "__main__":
    main()
