# -*- coding: utf-8 -*-
"""ZZZ media library full-update driver (built 2026-11-24).

Runs all seven pipelines in order with dry->download gating, per-step failure
isolation, ledger auto-append and a compact JSON report as the LAST stdout
line (full per-step logs go to state\\logs\\). The Thursday 02:20 cron agent
only needs to: run this script -> read the report -> reply (and on failure,
inspect the matching step log).

Usage: python run_all.py dry|run    (dry = all pipelines dry-only, no writes
to the library; default dry)

Step order & gates (objective, exit-code / parsed-count based):
  1 wallpaper : dry -> download -> merge_staging (merge only if download exit 0)
  2 intl      : intl_check (Clash; graceful skip if proxy down)
                -> M>0 -> intl_fetch download; on failure park fresh->pending
                so nothing unfetched ever gets marked as processed
  3 mindscapes: dry -> download -> upscale (upscale env) only if new>0
  4 videos    : dry -> download if new>0
  5 posters   : dry -> download if pending>0 (3-thread resumable, may be long)
  6 emotes    : dry -> download if new posts>0
  7 agentmedia: wiki_agent_media dry -> download if new>0
                -> mys_unarc_fill dry -> download if fallback new>0

Safety: this script NEVER deletes or overwrites library files; all deletions
happen inside merge_staging.py (recycle bin). Park-at-start guard: any
intl_ch288_fresh.json existing before the run is by definition unfetched, so
it is renamed to .pending.json BEFORE wallpaper merge can see it.

Ledger: appends one summary line to state\\auto_runs.log in both modes.
"""
import json
import os
import re
import subprocess
import sys
import time

PIPE = os.path.dirname(os.path.abspath(__file__))
STATE = os.path.join(PIPE, "state")
LOGS = os.path.join(STATE, "logs")
LEDGER = os.path.join(STATE, "auto_runs.log")
REPORT = os.path.join(STATE, "last_run_report.json")
PY = r"C:\Users\25485\Anaconda3\python.exe"
PY_UPSCALE = r"C:\Users\25485\Anaconda3\envs\upscale\python.exe"
UPSCALE = os.path.join(PIPE, "upscale_mindscapes.py")  # 2026-12-09 从 壁纸更新工具 归位管线目录（模型仍留 E:）
FRESH = os.path.join(STATE, "intl_ch288_fresh.json")
PENDING = os.path.join(STATE, "intl_ch288_fresh.pending.json")

TS = time.strftime("%Y-%m-%d %H:%M")
STAMP = time.strftime("%Y%m%d_%H%M")


def sh(script, *args):
    """Run one pipeline script with base python, capture combined output."""
    cmd = [PY, os.path.join(PIPE, script)] + list(args)
    p = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8",
                       errors="replace", cwd=PIPE)
    out = p.stdout or ""
    if p.stderr and p.stderr.strip():
        out += "\n[stderr]\n" + p.stderr
    return p.returncode, out


def pcount(text, pattern):
    m = re.search(pattern, text)
    return int(m.group(1)) if m else None


def last_json(text):
    for line in reversed(text.splitlines()):
        line = line.strip()
        if line.startswith("{") and line.endswith("}"):
            try:
                return json.loads(line)
            except Exception:
                pass
    return {}


class Step:
    def __init__(self, name):
        self.name = name
        self.status = "ok"     # ok | empty | fail | skipped
        self.new = 0
        self.detail = ""
        self.log = ""

    def save(self, out):
        os.makedirs(LOGS, exist_ok=True)
        path = os.path.join(LOGS, f"{STAMP}_{self.name}.log")
        with open(path, "w", encoding="utf-8") as f:
            f.write(out)
        self.log = os.path.relpath(path, PIPE)

    def done(self, out, status=None, new=None, detail=""):
        self.save(out)
        if status:
            self.status = status
        if new is not None:
            self.new = new
        if detail:
            self.detail = detail
        print(f"[{self.name}] {self.status} new={self.new} {self.detail}", flush=True)


def step_wallpaper(run_mode):
    s = Step("wallpaper")
    rc, out = sh("wiki_wallpaper_fetch.py", "dry")
    if rc != 0:
        s.done(out, "fail", detail=f"dry exit {rc}")
        return s
    dry_new = pcount(out, r"新增待下载\s*(\d+)") or 0
    if dry_new == 0:
        s.done(out, "empty", 0, detail="wiki 无新增，跳过 download/merge")
        return s
    if not run_mode:
        s.done(out, "ok", dry_new, detail="（dry，未下载未并库）")
        return s
    rc, out = sh("wiki_wallpaper_fetch.py", "download")
    ok_dl = rc == 0
    m = re.search(r"完成: 成功(\d+) 跳过(\d+) 失败(\d+)", out)
    dstat = dict(zip(("ok", "skip", "fail"), (int(m.group(i)) for i in (1, 2, 3)))) if m else {}
    if not ok_dl:
        s.done(out, "fail", detail=f"download exit {rc} {dstat}；未跑 merge")
        return s
    rc, mout = sh("merge_staging.py")
    merge = last_json(mout)
    out += "\n[merge]\n" + mout
    if rc != 0:
        s.done(out, "fail", detail=f"merge exit {rc}")
        return s
    new = dstat.get("ok", 0)
    s.done(out, "empty" if new == 0 and not merge.get("moved") else "ok", new,
           detail=f"moved={merge.get('moved')} replaced={merge.get('replaced_old')} "
                  f"dup_recycled={merge.get('md5_dup_recycled')}")
    return s


def step_intl(run_mode):
    s = Step("intl")
    rc, out = sh("intl_check.py")
    if rc != 0:
        s.done(out, "skipped", detail=f"intl_check exit {rc}（Clash 未开或网络失败）")
        return s
    m_hits = pcount(out, r"new since state:\s*(\d+)")
    if m_hits is None:
        s.done(out, "skipped", detail="未解析到 new since state（接口输出异常）")
        return s
    if m_hits == 0:
        s.done(out, "empty", 0)
        return s
    if not run_mode:
        s.done(out, "ok", m_hits, detail=f"（dry，{m_hits} 帖待抓取，未抓取未升级状态）")
        return s
    rc, out2 = sh("intl_fetch.py", "download")
    out += "\n[fetch]\n" + out2
    j = last_json(out2)
    if rc != 0:
        # fetch failed: park fresh so wallpaper merge / next week never
        # marks these posts processed
        if os.path.exists(FRESH):
            os.replace(FRESH, PENDING)
        s.done(out, "fail", detail=f"fetch exit {rc}（状态已挂起 pending，下轮自动补）")
        return s
    s.done(out, "ok" if j.get("new") else "empty", j.get("new", 0),
           detail=f"dup={j.get('dup')} fail={j.get('fail')} 状态已升级(.done)")
    return s


def step_mindscapes(run_mode):
    s = Step("mindscapes")
    rc, out = sh("mindscapes_fill.py", "dry")
    if rc != 0:
        s.done(out, "fail", detail=f"dry exit {rc}")
        return s
    new = pcount(out, r"，新增\s*(\d+)") or 0
    if new == 0:
        s.done(out, "empty", 0)
        return s
    if not run_mode:
        s.done(out, "ok", new, detail="（dry，未下载）")
        return s
    rc, out2 = sh("mindscapes_fill.py", "download")
    out += "\n[download]\n" + out2
    if rc != 0:
        s.done(out, "fail", detail=f"download exit {rc}（未跑 upscale）")
        return s
    new = pcount(out2, r"，新增\s*(\d+)") or new
    rc, out3 = subprocess.run([PY_UPSCALE, UPSCALE], capture_output=True, text=True,
                              encoding="utf-8", errors="replace", cwd=PIPE).returncode, ""
    if rc != 0:
        s.done(out, "fail", detail=f"upscale exit {rc}（AI增强未完成，可手动重跑）")
        return s
    s.done(out, "ok", new, detail="原图入库+AI增强完成")
    return s


def step_simple(name, script, dry_pattern, download=True, run_mode=True):
    """Generic dry -> (download if new>0) pipeline."""
    s = Step(name)
    rc, out = sh(script, "dry")
    if rc != 0:
        s.done(out, "fail", detail=f"dry exit {rc}")
        return s
    new = pcount(out, dry_pattern) or 0
    if new == 0:
        s.done(out, "empty", 0)
        return s
    if not (run_mode and download):
        s.done(out, "ok", new, detail="（dry，未下载）")
        return s
    rc, out2 = sh(script, "download")
    out += "\n[download]\n" + out2
    if rc != 0:
        s.done(out, "fail", detail=f"download exit {rc}")
        return s
    new2 = pcount(out2, dry_pattern)
    s.done(out, "ok", new2 if new2 is not None else new)
    return s


def step_agentmedia(run_mode):
    s = Step("agentmedia")
    rc, out = sh("wiki_agent_media.py", "dry")
    if rc != 0:
        s.done(out, "fail", detail=f"dry exit {rc}")
        return s
    new = pcount(out, r"汇总[^\n]*?新增\s*(\d+)") or 0
    if new > 0 and run_mode:
        rc, out2 = sh("wiki_agent_media.py", "download")
        out += "\n[download]\n" + out2
        if rc != 0:
            s.done(out, "fail", detail=f"download exit {rc}（未跑米游社兜底）")
            return s
        new = pcount(out2, r"汇总[^\n]*?新增\s*(\d+)") or new
    elif new > 0:
        s.done(out, "ok", new, detail="（dry，未下载）")
        return s
    # miyoushe fallback for unarchived imagery
    rc, out3 = sh("mys_unarc_fill.py", "dry")
    out += "\n[unarc_dry]\n" + out3
    if rc != 0:
        s.done(out, "fail" if new else "ok", new, detail=f"兜底 dry exit {rc}")
        return s
    fb = pcount(out3, r"兜底新增\s*(\d+)") or 0
    if fb > 0 and run_mode:
        rc, out4 = sh("mys_unarc_fill.py", "download")
        out += "\n[unarc_dl]\n" + out4
        if rc != 0:
            s.done(out, "fail", detail=f"兜底 download exit {rc}")
            return s
        fb = pcount(out4, r"兜底新增\s*(\d+)") or fb
    elif fb > 0:
        s.done(out, "ok", new + fb, detail=f"主{new}+兜底{fb}（dry，未下载）")
        return s
    total = new + fb
    s.done(out, "empty" if total == 0 else "ok", total, detail=f"主{new}+兜底{fb}" if total else "")
    return s


def main():
    mode = sys.argv[1] if len(sys.argv) > 1 else "dry"
    run_mode = mode == "run"
    print(f"== run_all {TS} mode={mode}", flush=True)

    # park-at-start: stale intl fresh (last week's failed fetch) must never be
    # promoted by wallpaper merge below
    parked = False
    if os.path.exists(FRESH):
        os.replace(FRESH, PENDING)
        parked = True
        print("intl 状态保护：fresh -> pending（有未抓取完的帖子）", flush=True)

    steps = [
        step_wallpaper(run_mode),
        step_intl(run_mode),
        step_mindscapes(run_mode),
        step_simple("videos", "wiki_videos.py", r"完成[：:]\s*新增\s*(\d+)", run_mode=run_mode),
        step_simple("posters", "news_posters_hires.py", r"待处理总计\s*(\d+)", run_mode=run_mode),
        step_simple("emotes", "account_emotes.py", r"新帖\s*(\d+)", run_mode=run_mode),
        step_agentmedia(run_mode),
        step_simple("launcherbg", "launcher_bg_fetch.py", r"新增\s*(\d+)", run_mode=run_mode),
        step_simple("psportrait", "ps_portrait_fetch.py", r"新增\s*(\d+)", run_mode=run_mode),
    ]

    fails = [s for s in steps if s.status == "fail"]
    report = {
        "mode": mode, "ts": TS, "parked_stale_fresh": parked,
        "steps": {s.name: {"status": s.status, "new": s.new, "detail": s.detail,
                           "log": s.log} for s in steps},
        "total_new": sum(s.new for s in steps),
        "failures": [s.name for s in fails],
    }
    with open(REPORT, "w", encoding="utf-8") as f:
        json.dump(report, f, ensure_ascii=False, indent=1)

    counts = {s.name: s.new for s in steps}
    ledger = (f"{TS} | run_all驱动({mode}) | "
              f"壁纸{counts['wallpaper']} intl{counts['intl']} 首图{counts['launcherbg']} 竖图{counts['psportrait']} 影画{counts['mindscapes']} "
              f"视频{counts['videos']} 海报{counts['posters']} 表情头像{counts['emotes']} "
              f"代理人媒体{counts['agentmedia']} | 失败{len(fails)}"
              + (f" {','.join(report['failures'])}" if fails else ""))
    with open(LEDGER, "a", encoding="utf-8") as f:
        f.write(ledger + "\n")

    print(json.dumps(report, ensure_ascii=False), flush=True)
    sys.exit(1 if fails else 0)


if __name__ == "__main__":
    main()
