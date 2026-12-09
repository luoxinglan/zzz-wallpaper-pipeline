# -*- coding: utf-8 -*-
"""ZZZ game version tracker + library coverage check (built 2026-12-05).

Every update run first asks: what is the CURRENT game version, and has the
library kept up with it?

  1. current version <- HoYoPlay getGameBranches (nap_cn main.tag, e.g.
     "3.4.0" -> "3.4").  launcher_id=jGHBHlcOq1 + game_id=x6znKlJ0xK are the
     working CN ids (from launcher_bg_fetch.py); the jGHBHme*/jGHBHm* variants
     all return "launcher not found" (2026-11-08 dead end).
  2. compare with state\\game_version.json (last_version) -> changed notice.
  3. coverage markers for the current version (INFORMATIONAL - missing is NOT
     a failure: version content arrives in batches over the version's life;
     only worth investigating when a marker stays missing for 2+ runs):
       avatars : 官方头像\\《绝区零》{v}版本角色头像-包-*
       story_wp: 绝区零壁纸收录\\影像档案壁纸合集\\{v}剧情壁纸-*

Prints a JSON line as the LAST stdout line (for run_all.py step parsing).
miHoYo domain -> direct connection (no proxy).

Usage: python version_check.py
"""
import json
import os
import re
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from hoyo_common import ROOT_ZZZ, direct_session, load_state, save_state

API = "https://hyp-api.mihoyo.com/hyp/hyp-connect/api/getGameBranches"
PARAMS = {"launcher_id": "jGHBHlcOq1", "game_id": "x6znKlJ0xK",
          "language": "zh-cn", "launcher_mark": "1_1"}


def fetch_version(S):
    """(major.minor, full tag) for nap_cn, e.g. ("3.4", "3.4.0")."""
    j = S.get(API, params=PARAMS, timeout=30).json()
    assert j.get("retcode") == 0, (j.get("retcode"), j.get("message"))
    for b in (j.get("data") or {}).get("game_branches") or []:
        if (b.get("game") or {}).get("biz") == "nap_cn":
            tag = (b.get("main") or {}).get("tag") or ""
            m = re.match(r"(\d+\.\d+)", tag)
            return (m.group(1) if m else tag), tag
    raise RuntimeError("game_branches 无 nap_cn 条目")


def count_prefix(dirpath, prefix):
    try:
        return sum(1 for fn in os.listdir(dirpath) if fn.startswith(prefix))
    except OSError:
        return 0


def count_sub(dirpath, sub):
    try:
        return sum(1 for fn in os.listdir(dirpath) if sub in fn)
    except OSError:
        return 0


def main():
    S = direct_session()
    st = load_state("game_version.json", {})
    last = st.get("last_version") or ""
    try:
        ver, tag = fetch_version(S)
    except Exception as e:
        print(f"版本获取失败: {e}")
        print(json.dumps({"current": None, "error": str(e)}, ensure_ascii=False))
        sys.exit(2)

    changed = bool(last and ver != last)
    print(f"当前版本: {ver} (tag {tag}) | 上次记录: {last or '首次运行'}"
          + (" | ★版本已切换" if changed else (" | 未变更" if last else "")))

    avatars = count_prefix(os.path.join(ROOT_ZZZ, "官方头像"),
                           f"《绝区零》{ver}版本角色头像-包-")
    story = count_sub(os.path.join(ROOT_ZZZ, "绝区零壁纸收录", "影像档案壁纸合集"),
                      f"{ver}剧情壁纸")
    marks = {"avatars": avatars, "story_wp": story}
    # 连续缺标记轮次（每周检查一次时用于判断"连续两轮缺再排查"）
    streaks = st.setdefault("marker_miss_streak", {"avatars": 0, "story_wp": 0})
    for k, v in marks.items():
        streaks[k] = 0 if v else streaks.get(k, 0) + 1
    print("版本内容标记（缺≠失败，版本内容分批上线；连续两轮以上缺再排查漏抓）:")
    print(f"  头像包 {ver}版本角色头像-包-: {'✓' if avatars else '✗ 缺'} {avatars} 文件"
          + (f"（连续缺 {streaks['avatars']} 轮）" if streaks["avatars"] else ""))
    print(f"  剧情壁纸 {ver}剧情壁纸-: {'✓' if story else '✗ 缺'} {story} 文件"
          + (f"（连续缺 {streaks['story_wp']} 轮）" if streaks["story_wp"] else ""))
    if changed:
        print(f"★ 版本切换 {last} -> {ver}：新版本内容预计分批上线，"
              f"未来几轮留意上面标记逐步补齐。")
    for k, n in streaks.items():
        if n >= 2:
            print(f"⚠ 标记 {k} 已连续 {n} 轮缺失，建议排查是否漏抓（手动「全部更新」或翻管线日志）。")

    hist = st.setdefault("history", [])
    if not hist or hist[-1].get("version") != ver:
        hist.append({"version": ver, "tag": tag,
                     "first_seen": time.strftime("%Y-%m-%d")})
    st["last_version"] = ver
    st["last_tag"] = tag
    save_state("game_version.json", st)
    print(json.dumps({"current": ver, "tag": tag, "last": last,
                      "changed": changed, "markers": marks,
                      "marker_miss_streak": streaks}, ensure_ascii=False))


if __name__ == "__main__":
    main()
