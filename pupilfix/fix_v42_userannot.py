# -*- coding: utf-8 -*-
"""v42 存量库修复：45 照 / 30 月城柳 / 37 比利·奇德 —— 按用户 X-AnyLabeling 标注烘焙。

背景（2026-11-12 三方对照定案）：45 的 results 坐标错在头发(44.3,26.5)，真眼 (57.05,71.89)；
30/37 只注册单眼，用户标注均为双眼。用户拍板：按手动标注重烘焙。

用法（分两段，烘焙先行目检）：
  python fix_v42_userannot.py bake   # 蒙版+results+烘焙+回收tex+POT/frag/材质（不动 config，不杀 WE）
  python fix_v42_userannot.py sync   # 杀WE → config/defaults 三处同步 → 单曲启动45 → 校验
路径注意：apply_v41b/bake_trace 的 RESULTS 还是迁移前 temp 旧路径，这里 monkeypatch 后复用其函数；
回收走 VisualBasic SendToRecycleBin（老 recycle.ps1 已不存在）。
"""
import json, os, sys, time, shutil, subprocess
import numpy as np
from PIL import Image, ImageDraw
from scipy import ndimage

HERE = os.path.dirname(os.path.abspath(__file__))
BASE = r"E:\Program Files (x86)\Steam\steamapps\common\wallpaper_engine\projects\myprojects"
WEROOT = r"E:\Program Files (x86)\Steam\steamapps\common\wallpaper_engine"
CFGP = WEROOT + "/config.json"
RESULTS = os.path.join(HERE, "results")
TM = os.path.join(HERE, "trace_masks")
QC = os.path.join(HERE, "qc_v42")
BACKUP = r"C:\Users\25485\.zcode\workspace\default\temp\we_v42_backup\453037"
ANN = r"C:\Users\25485\.zcode\workspace\default\zzz-iris-annot\images"
PAIRS = [("37", "比利·奇德 (1)"), ("30", "月城柳 (1)"), ("45", "照 (2)")]

sys.path.insert(0, HERE)
import apply_v41b
apply_v41b.RESULTS = RESULTS  # monkeypatch 迁移前旧路径


def dirs_of(nn):
    for d in os.listdir(BASE):
        if d.startswith("zzz_mindscape_%s_" % nn):
            return d
    raise FileNotFoundError(nn)


def recycle_ps(path):
    ps = ("Add-Type -AssemblyName Microsoft.VisualBasic; "
          "[Microsoft.VisualBasic.FileIO.FileSystem]::DeleteFile('%s', 'OnlyErrorDialogs', 'SendToRecycleBin')" % path)
    r = subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", ps],
                       capture_output=True, text=True)
    if r.returncode != 0:
        raise RuntimeError("recycle failed: %s %s" % (r.stdout, r.stderr))


def atomic_json(path, obj):
    tmp = path + ".tmp"
    json.dump(obj, open(tmp, "w", encoding="utf-8"), ensure_ascii=False, indent="\t")
    os.replace(tmp, path)


def bake(nn, wiki):
    d = dirs_of(nn)
    P = os.path.join(BASE, d)
    # —— 备份
    bdir = os.path.join(BACKUP, nn)
    os.makedirs(bdir, exist_ok=True)
    for rel in ("materials/eyeglow.png", "materials/effects/eyeflash.json",
                "shaders/effects/eyeflash.frag", "project.json", "scene.json"):
        src = os.path.join(P, rel.replace("/", os.sep))
        if os.path.exists(src):
            dst = os.path.join(bdir, rel.replace("/", "_"))
            if not os.path.exists(dst):
                shutil.copy2(src, dst)
    for src, tag in ((os.path.join(RESULTS, "%s.json" % nn), "results.json"),
                     (os.path.join(HERE, "circle_overrides.json"), "circle_overrides.json")):
        if os.path.exists(src) and not os.path.exists(os.path.join(bdir, tag)):
            shutil.copy2(src, os.path.join(bdir, tag))

    # —— 用户标注 → 原生画布蒙版（描线原样约定：closing+fill+σ5/0.5 平滑，不外扩）
    jd = json.load(open(os.path.join(ANN, wiki + ".json"), encoding="utf-8"))
    JW, JH = jd["imageWidth"], jd["imageHeight"]
    bg2 = Image.open(os.path.join(P, "materials", "bg2.png")).convert("RGB")
    W2, H2 = bg2.size
    raw = np.zeros((H2, W2), bool)
    yy, xx = np.mgrid[0:H2, 0:W2]
    for s in jd["shapes"]:
        pts = np.array(s["points"], float)
        px = (pts[:, 0] / JW * W2).astype(int)
        py = (pts[:, 1] / JH * H2).astype(int)
        poly = np.zeros((H2, W2), np.uint8)
        im = Image.fromarray(poly)
        ImageDraw.Draw(im).polygon(list(zip(px.tolist(), py.tolist())), fill=255)
        raw |= np.asarray(im) > 0
    mask = ndimage.binary_closing(raw, structure=np.ones((9, 9)))
    mask = ndimage.binary_fill_holes(mask)
    # v42b 圆化棱角：σ9 大平滑再阈值（用户 11-12 要求边缘圆润不棱角）
    g = ndimage.gaussian_filter(mask.astype(float), 9.0)
    mask = g > 0.5
    mask = ndimage.binary_fill_holes(mask)
    os.makedirs(TM, exist_ok=True)
    Image.fromarray((mask * 255).astype(np.uint8)).save(os.path.join(TM, "%s_mask.png" % nn))

    # —— 质心/r_pct → results（组件≥300px，按 cx 排序）
    lab, n = ndimage.label(mask)
    comps = []
    for k in range(1, n + 1):
        sel = lab == k
        sz = int(sel.sum())
        if sz >= 300:
            cy, cx = ndimage.center_of_mass(sel)
            ys, xs = np.where(sel)
            r_pct = max(xs.max() - xs.min(), (ys.max() - ys.min()) * W2 / H2) / 2 / W2 * 100
            comps.append((cx / W2 * 100, cy / H2 * 100, r_pct))
    comps.sort()
    assert comps, nn + " 蒙版无有效组件"
    res_path = os.path.join(RESULTS, "%s.json" % nn)
    res = json.load(open(res_path, encoding="utf-8"))
    res["ax"], res["ay"], r_a = (round(comps[0][0], 2), round(comps[0][1], 2), comps[0][2])
    if len(comps) >= 2:
        res["bx"], res["by"] = round(comps[1][0], 2), round(comps[1][1], 2)
    else:
        res["bx"], res["by"] = res["ax"], res["ay"]
    res["r_pct"] = round(max([r_a] + [c[2] for c in comps[1:]]), 2)
    res["eyes_visible"] = "true"
    res["notes"] = str(res.get("notes", ""))[:120] + (
        "; v42(11-12) 用户标注投影修复: src=%s 单眼B=A 双眼A=左" % wiki if len(comps) < 2
        else "; v42(11-12) 用户标注投影修复: src=%s 双眼" % wiki)
    atomic_json(res_path, res)
    assert json.load(open(res_path, encoding="utf-8"))["ax"] == res["ax"], nn + " results 回读失败"

    # —— 烘焙（暗像素保底；v42b 向内羽化：alpha 边界归零向内渐亮，不外溢）
    bg2f = np.asarray(bg2).astype(float) / 255
    alpha = ndimage.gaussian_filter(mask.astype(float), 3.2) * mask
    peak = float(alpha[mask].max())
    alpha = np.clip(alpha / max(peak, 1e-6), 0, 1)
    rgb = np.clip(bg2f * 1.35, 0, 1)
    colnorm = bg2f / np.maximum(bg2f.max(axis=2, keepdims=True), 1e-6)
    rgb = np.maximum(rgb, colnorm * 0.45)
    Image.fromarray((np.dstack([rgb * alpha[..., None], alpha[..., None]]) * 255).astype(np.uint8)
                    ).save(os.path.join(P, "materials", "eyeglow.png"))

    # —— 回收 .tex（编辑器/渲染器自动编译会遮蔽新 png）
    tex = os.path.join(P, "materials", "eyeglow.tex")
    if os.path.exists(tex):
        recycle_ps(tex)

    # —— POT 垫底 + frag 常量(g_A0/g_B0) + 材质绑定 + pupils 前置
    msg = apply_v41b.apply_project(d)

    # —— QC：bg2叠加 | 烤片
    os.makedirs(QC, exist_ok=True)
    ov = np.asarray(bg2).copy()
    ov[mask] = (ov[mask] * 0.35 + np.array([0, 255, 0]) * 0.65).astype(np.uint8)
    glow = Image.open(os.path.join(P, "materials", "eyeglow.png")).convert("RGBA")
    W0, H0 = bg2.size
    gnat = Image.new("RGBA", (W0, H0), (0, 0, 0, 255))
    gnat.paste(glow, (0, 0))
    strip = Image.new("RGB", (W0 * 2 + 6, H0), (20, 20, 20))
    strip.paste(Image.fromarray(ov), (0, 0))
    strip.paste(gnat.convert("RGB"), (W0 + 6, 0))
    strip.thumbnail((1500, 1500), Image.LANCZOS)
    strip.save(os.path.join(QC, "%s.png" % nn))
    # 眼部特写（放大看边缘圆度/羽化）
    ys, xs = np.where(mask)
    mx0, mx1 = xs.min(), xs.max()
    my0, my1 = ys.min(), ys.max()
    pw = int((mx1 - mx0) * 0.35)
    ph = int((my1 - my0) * 0.35)
    box = (max(0, mx0 - pw), max(0, my0 - ph), min(W0, mx1 + pw), min(H0, my1 + ph))
    zov = Image.fromarray(ov[box[1]:box[3], box[0]:box[2]])
    zgl = gnat.crop(box).convert("RGB")
    zw = max(400, box[2] - box[0])
    zh = int((box[3] - box[1]) * zw / (box[2] - box[0]))
    zov = zov.resize((zw, zh), Image.LANCZOS)
    zgl = zgl.resize((zw, zh), Image.LANCZOS)
    zst = Image.new("RGB", (zw * 2 + 4, zh), (20, 20, 20))
    zst.paste(zov, (0, 0))
    zst.paste(zgl, (zw + 4, 0))
    zst.save(os.path.join(QC, "%s_zoom.png" % nn))
    return "A(%.2f,%.2f) B(%.2f,%.2f) r%.2f 组件%d | %s" % (
        res["ax"], res["ay"], res["bx"], res["by"], res["r_pct"], len(comps), str(msg)[:52])


def main():
    mode = sys.argv[1] if len(sys.argv) > 1 else "bake"
    if mode == "bake":
        for nn, wiki in PAIRS:
            print(nn, "->", bake(nn, wiki))
        # circle_overrides：45 的旧覆盖钉着错误坐标，移除（重读-改-原子写）
        ov_path = os.path.join(HERE, "circle_overrides.json")
        ov = json.load(open(ov_path, encoding="utf-8"))
        if "45" in ov:
            ov.pop("45")
            atomic_json(ov_path, ov)
            print("circle_overrides: 移除 45 旧覆盖(44.3,26.5)")
        print("bake 阶段完成 —— 请目检 qc_v42/*.png 后再跑 sync")
    elif mode == "sync":
        sync()
    else:
        print("用法: fix_v42_userannot.py bake|sync")


def sync():
    NNS = ["37", "30", "45"]
    scene45 = os.path.join(BASE, dirs_of("45"), "scene.json").replace(os.sep, "/")
    # 杀 WE
    for exe in ("wallpaper64.exe", "wallpaper32.exe", "wallpaperui.exe"):
        subprocess.run(["taskkill", "/F", "/IM", exe], capture_output=True)
    time.sleep(6.5)
    # 备份 config（写前快照）
    os.makedirs(BACKUP, exist_ok=True)
    cfg_bak = os.path.join(BACKUP, "config_pre_sync.json")
    shutil.copy2(CFGP, cfg_bak)
    cfg = json.load(open(CFGP, encoding="utf-8"))
    gen = cfg["25485"]["general"]
    # 播放列表应对：备份完整 Monitor0 选中项，写单曲(45)
    sel = gen["wallpaperconfig"]["selectedwallpapers"]["Monitor0"]
    json.dump(sel, open(os.path.join(BACKUP, "monitor0_selection.json"), "w", encoding="utf-8"),
              ensure_ascii=False, indent=1)
    gen["wallpaperconfig"]["selectedwallpapers"]["Monitor0"] = {"file": scene45, "local": True}
    for nn in NNS:
        r = json.load(open(os.path.join(RESULTS, "%s.json" % nn), encoding="utf-8"))
        P = os.path.join(BASE, dirs_of(nn))
        key = P.replace(os.sep, "/") + "/scene.json"
        vals = {"pupulseax": r["ax"], "pupulseay": r["ay"], "pupulsebx": r["bx"], "pupulseby": r["by"], "pupulse": "true"}
        cfg["25485"].setdefault("wproperties", {}).setdefault(key, {}).setdefault("Monitor0", {}).update(vals)
        pp = os.path.join(P, "project.json")
        pj = json.load(open(pp, encoding="utf-8"))
        for k, v in vals.items():
            if k in pj["general"]["properties"]:
                pj["general"]["properties"][k]["value"] = v
        tmp = pp + ".tmp"
        json.dump(pj, open(tmp, "w", encoding="utf-8"), ensure_ascii=False, indent="\t")
        os.replace(tmp, pp)
        print(nn, "defaults:", {k: pj["general"]["properties"][k]["value"] for k in vals if k in pj["general"]["properties"]})
    atomic_json(CFGP, cfg)
    print("config written (单曲45, 播放列表已备份)")
    # 启动
    subprocess.Popen([os.path.join(WEROOT, "wallpaper32.exe")], cwd=WEROOT)
    time.sleep(14)
    # 校验：进程/log/config 回读
    ok = subprocess.run(["tasklist", "/FI", "IMAGENAME eq wallpaper32.exe"], capture_output=True, text=True).stdout
    print("渲染进程:", "在" if "wallpaper32.exe" in ok else "不在!")
    logp = os.path.join(WEROOT, "log.txt")
    if os.path.exists(logp):
        import datetime
        cutoff = datetime.datetime.utcnow() - datetime.timedelta(seconds=60)
        errs = []
        for line in open(logp, encoding="utf-8", errors="ignore"):
            m = line[:20]
            try:
                t = datetime.datetime.strptime(m.strip().rstrip("Z"), "%Y-%m-%d %H:%M:%S") if m.count("-") == 2 else None
            except ValueError:
                t = None
            if t and t >= cutoff and "error" in line.lower():
                errs.append(line.strip()[:120])
        print("log 新增 error:", len(errs))
        for e in errs[:5]:
            print("  ", e)
    cfg2 = json.load(open(CFGP, encoding="utf-8"))
    k45 = os.path.join(BASE, dirs_of("45"), "scene.json").replace(os.sep, "/")
    m0 = cfg2["25485"]["wproperties"].get(k45, {}).get("Monitor0", {})
    print("config 回读 45:", {k: m0.get(k) for k in ("pupulseax", "pupulseay", "pupulsebx", "pupulseby", "pupulse")})
    print("选中回读:", str(cfg2["25485"]["general"]["wallpaperconfig"]["selectedwallpapers"]["Monitor0"].get("file", ""))[-40:])
    print("播放列表备份在:", os.path.join(BACKUP, "monitor0_selection.json"))


if __name__ == "__main__":
    main()
