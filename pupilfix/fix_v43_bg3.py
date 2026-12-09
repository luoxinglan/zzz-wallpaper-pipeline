# -*- coding: utf-8 -*-
"""v43 存量库修复：一律以 6影画（bg3）为唯一基准 —— 用户 2026-11-12 拍板。

规则变更（铁律级）：
  烘焙的高光区域（蒙版）与颜色（RGB）都只取自 6影画（bg3）：
    - 蒙版 = 用户 X-AnyLabeling 标注（wiki 原图）按 % 投影到 bg3 画布
    - RGB  = bg3 原像素 ×1.35（暗像素保底 colnorm×0.45），不再用 bg2
    - 眼坐标/frag 常量/config = bg3 蒙版质心
  3影(bg2) 视角下位置可能略有偏移，属预期（用户明确"一律以6影画为主"）。

首批五项目（用户点名 + 截图实证）：
  17 叶瞬光(3影/6影构图朝向不同) / 43 浮波柚叶(烤片暗褐) / 52 简·杜(蓝眼闪红光)
  / 27 星徽·比利(按手动标注) / 60 薇薇安·班希

用法（分两段）：
  python fix_v43_bg3.py bake   # 蒙版+results+烘焙+回收tex+POT/frag/材质（不杀WE）
  python fix_v43_bg3.py sync   # 杀WE → config/defaults 同步 → 单曲启动52 → 校验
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
QC = os.path.join(HERE, "qc_v43")
BACKUP = r"C:\Users\25485\.zcode\workspace\default\temp\we_v43_backup"
ANN = r"C:\Users\25485\.zcode\workspace\default\zzz-iris-annot\images"
# 项目号 -> (wiki标注文件[与bg3同源 corr≥0.999], 上屏验证用项目号)
PAIRS = [
    ("17", "叶瞬光 (3)"),
    ("43", "浮波柚叶 (1)"),
    ("52", "简·杜 (1)"),
    ("27", "星徽·比利·奇德 (3)"),
    ("60", "薇薇安·班希 (1)"),
]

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


def ann_mask_on(jd, W, H):
    """labelme % 投影到目标画布 → closing9+fill+σ9圆化+fill（v42b finishing）。"""
    JW, JH = jd["imageWidth"], jd["imageHeight"]
    raw = np.zeros((H, W), bool)
    for s in jd["shapes"]:
        pts = np.array(s["points"], float)
        px = (pts[:, 0] / JW * W).astype(int)
        py = (pts[:, 1] / JH * H).astype(int)
        tile = np.zeros((H, W), np.uint8)
        im = Image.fromarray(tile)
        ImageDraw.Draw(im).polygon(list(zip(px.tolist(), py.tolist())), fill=255)
        raw |= np.asarray(im) > 0
    mask = ndimage.binary_closing(raw, structure=np.ones((9, 9)))
    mask = ndimage.binary_fill_holes(mask)
    g = ndimage.gaussian_filter(mask.astype(float), 9.0)
    mask = g > 0.5
    mask = ndimage.binary_fill_holes(mask)
    return mask


def bake(nn, wiki):
    d = dirs_of(nn)
    P = os.path.join(BASE, d)
    M = os.path.join(P, "materials")
    # —— 备份
    bdir = os.path.join(BACKUP, nn)
    os.makedirs(bdir, exist_ok=True)
    for rel in ("materials/eyeglow.png", "materials/effects/eyeflash.json",
                "shaders/effects/eyeflash.frag", "project.json", "scene.json"):
        src = os.path.join(P, rel.replace("/", os.sep))
        if os.path.exists(src) and not os.path.exists(os.path.join(bdir, rel.replace("/", "_"))):
            shutil.copy2(src, os.path.join(bdir, rel.replace("/", "_")))
    rpath = os.path.join(RESULTS, "%s.json" % nn)
    if os.path.exists(rpath) and not os.path.exists(os.path.join(bdir, "results.json")):
        shutil.copy2(rpath, os.path.join(bdir, "results.json"))

    # —— 用户标注投影到 bg3 画布（6影画为唯一基准）
    jd = json.load(open(os.path.join(ANN, wiki + ".json"), encoding="utf-8"))
    bg3 = Image.open(os.path.join(M, "bg3.png")).convert("RGB")
    W3, H3 = bg3.size
    bg2sz = Image.open(os.path.join(M, "bg2.png")).size
    assert bg2sz == (W3, H3), "%s bg2%s != bg3%s" % (nn, bg2sz, bg3.size)
    mask = ann_mask_on(jd, W3, H3)
    os.makedirs(TM, exist_ok=True)
    Image.fromarray((mask * 255).astype(np.uint8)).save(os.path.join(TM, "%s_mask_bg3.png" % nn))

    # —— 质心/r_pct → results（组件≥300px，按 cx 排序，A=左）
    lab, n = ndimage.label(mask)
    comps = []
    for k in range(1, n + 1):
        sel = lab == k
        if int(sel.sum()) >= 300:
            cy, cx = ndimage.center_of_mass(sel)
            ys, xs = np.where(sel)
            r_pct = max(xs.max() - xs.min(), (ys.max() - ys.min()) * W3 / H3) / 2 / W3 * 100
            comps.append((cx / W3 * 100, cy / H3 * 100, r_pct))
    comps.sort()
    assert comps, nn + " bg3 蒙版无有效组件"
    res = json.load(open(rpath, encoding="utf-8"))
    res["ax"], res["ay"], r_a = (round(comps[0][0], 2), round(comps[0][1], 2), comps[0][2])
    if len(comps) >= 2:
        res["bx"], res["by"] = round(comps[1][0], 2), round(comps[1][1], 2)
    else:
        res["bx"], res["by"] = res["ax"], res["ay"]
    res["r_pct"] = round(max([r_a] + [c[2] for c in comps[1:]]), 2)
    res["eyes_visible"] = "true"
    res["notes"] = str(res.get("notes", ""))[:110] + (
        "; v43(11-12) 6影画基准重烘焙 src=%s (%d眼)" % (wiki, len(comps)))
    atomic_json(rpath, res)
    assert json.load(open(rpath, encoding="utf-8"))["ax"] == res["ax"], nn + " results 回读失败"

    # —— 烘焙：RGB/蒙版全部来自 bg3（6影画）；v42b 向内羽化
    bg3f = np.asarray(bg3).astype(float) / 255
    alpha = ndimage.gaussian_filter(mask.astype(float), 3.2) * mask
    peak = float(alpha[mask].max())
    alpha = np.clip(alpha / max(peak, 1e-6), 0, 1)
    rgb = np.clip(bg3f * 1.35, 0, 1)
    colnorm = bg3f / np.maximum(bg3f.max(axis=2, keepdims=True), 1e-6)
    rgb = np.maximum(rgb, colnorm * 0.45)
    Image.fromarray((np.dstack([rgb * alpha[..., None], alpha[..., None]]) * 255).astype(np.uint8)
                    ).save(os.path.join(P, "materials", "eyeglow.png"))

    # —— 回收 .tex
    tex = os.path.join(P, "materials", "eyeglow.tex")
    if os.path.exists(tex):
        recycle_ps(tex)

    # —— POT 垫底 + frag 常量 + 材质绑定 + pupils 前置
    msg = apply_v41b.apply_project(d)

    # —— QC：bg3+蒙版叠加 | 烤片叠 bg3 | 眼部特写
    os.makedirs(QC, exist_ok=True)
    ov = np.asarray(bg3).copy()
    ov[mask] = (ov[mask] * 0.35 + np.array([0, 255, 0]) * 0.65).astype(np.uint8)
    glow = Image.open(os.path.join(P, "materials", "eyeglow.png")).convert("RGBA")
    gnat = Image.new("RGBA", (W3, H3), (0, 0, 0, 0))
    gnat.paste(glow, (0, 0))
    over3 = bg3.copy().convert("RGBA")
    over3.alpha_composite(gnat)
    strip = Image.new("RGB", (W3 * 2 + 6, H3), (20, 20, 20))
    strip.paste(Image.fromarray(ov), (0, 0))
    strip.paste(over3.convert("RGB"), (W3 + 6, 0))
    strip.thumbnail((1500, 1500), Image.LANCZOS)
    strip.save(os.path.join(QC, "%s.png" % nn))
    ys, xs = np.where(mask)
    pw, ph = int((xs.max() - xs.min()) * 0.35), int((ys.max() - ys.min()) * 0.35)
    box = (max(0, xs.min() - pw), max(0, ys.min() - ph), min(W3, xs.max() + pw), min(H3, ys.max() + ph))
    zov = Image.fromarray(ov[box[1]:box[3], box[0]:box[2]])
    zgl = over3.crop(box).convert("RGB")
    zw = max(400, box[2] - box[0])
    zh = int((box[3] - box[1]) * zw / (box[2] - box[0]))
    zst = Image.new("RGB", (zw * 2 + 4, zh), (20, 20, 20))
    zst.paste(zov.resize((zw, zh), Image.LANCZOS), (0, 0))
    zst.paste(zgl.resize((zw, zh), Image.LANCZOS), (zw + 4, 0))
    zst.save(os.path.join(QC, "%s_zoom.png" % nn))
    return "A(%.2f,%.2f) B(%.2f,%.2f) r%.2f %d眼 | %s" % (
        res["ax"], res["ay"], res["bx"], res["by"], res["r_pct"], len(comps), str(msg)[:50])


def sync():
    scene_sel = os.path.join(BASE, dirs_of("52"), "scene.json").replace(os.sep, "/")
    for exe in ("wallpaper64.exe", "wallpaper32.exe", "wallpaperui.exe"):
        subprocess.run(["taskkill", "/F", "/IM", exe], capture_output=True)
    time.sleep(6.5)
    os.makedirs(BACKUP, exist_ok=True)
    shutil.copy2(CFGP, os.path.join(BACKUP, "config_pre_sync.json"))
    cfg = json.load(open(CFGP, encoding="utf-8"))
    gen = cfg["25485"]["general"]
    sel = gen["wallpaperconfig"]["selectedwallpapers"]["Monitor0"]
    json.dump(sel, open(os.path.join(BACKUP, "monitor0_selection.json"), "w", encoding="utf-8"),
              ensure_ascii=False, indent=1)
    gen["wallpaperconfig"]["selectedwallpapers"]["Monitor0"] = {"file": scene_sel, "local": True}
    for nn, _w in PAIRS:
        r = json.load(open(os.path.join(RESULTS, "%s.json" % nn), encoding="utf-8"))
        P = os.path.join(BASE, dirs_of(nn))
        key = P.replace(os.sep, "/") + "/scene.json"
        vals = {"pupulseax": r["ax"], "pupulseay": r["ay"], "pupulsebx": r["bx"], "pupulseby": r["by"],
                "pupulse": "true", "pupulseona": 1, "pupulseonb": 1}
        cfg["25485"].setdefault("wproperties", {}).setdefault(key, {}).setdefault("Monitor0", {}).update(vals)
        pp = os.path.join(P, "project.json")
        pj = json.load(open(pp, encoding="utf-8"))
        for k, v in vals.items():
            if k in pj["general"]["properties"]:
                pj["general"]["properties"][k]["value"] = v
        tmp = pp + ".tmp"
        json.dump(pj, open(tmp, "w", encoding="utf-8"), ensure_ascii=False, indent="\t")
        os.replace(tmp, pp)
        print(nn, "defaults:", {k: pj["general"]["properties"][k]["value"]
                                for k in vals if k in pj["general"]["properties"]})
    atomic_json(CFGP, cfg)
    print("config written (单曲52, 播放列表已备份)")
    subprocess.Popen([os.path.join(WEROOT, "wallpaper32.exe")], cwd=WEROOT)
    time.sleep(14)
    ok = subprocess.run(["tasklist", "/FI", "IMAGENAME eq wallpaper32.exe"],
                        capture_output=True, text=True).stdout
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
    k52 = os.path.join(BASE, dirs_of("52"), "scene.json").replace(os.sep, "/")
    m0 = cfg2["25485"]["wproperties"].get(k52, {}).get("Monitor0", {})
    print("config 回读 52:", {k: m0.get(k) for k in ("pupulseax", "pupulseay", "pupulsebx", "pupulseby", "pupulse")})
    print("选中回读:", str(cfg2["25485"]["general"]["wallpaperconfig"]["selectedwallpapers"]["Monitor0"].get("file", ""))[-40:])
    print("播放列表备份:", os.path.join(BACKUP, "monitor0_selection.json"))


def main():
    mode = sys.argv[1] if len(sys.argv) > 1 else "bake"
    if mode == "bake":
        for nn, wiki in PAIRS:
            print(nn, "->", bake(nn, wiki))
        # 17/60 的 v41 时代 circle_overrides（bg2 基准坐标）已过时，移除防未来 rebake 复活
        ov_path = os.path.join(HERE, "circle_overrides.json")
        ov = json.load(open(ov_path, encoding="utf-8"))
        rm = [k for k in ("17", "60") if k in ov]
        for k in rm:
            ov.pop(k)
        if rm:
            atomic_json(ov_path, ov)
            print("circle_overrides: 移除", rm)
        print("bake 阶段完成 —— 请目检 qc_v43/*.png 后再跑 sync")
    elif mode == "sync":
        sync()
    else:
        print("用法: fix_v43_bg3.py bake|sync")


if __name__ == "__main__":
    main()
