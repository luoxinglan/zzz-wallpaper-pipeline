# -*- coding: utf-8 -*-
"""v44 2026-11-14 用户重标重烘焙（四项目）：
  24 希希芙   希希芙(1)          bg3  标准自适应圆化（描线到眉，按描烘焙）
  45 照       照(2)              bg3  标准自适应圆化（描线到眉，按描烘焙）
  53 维琳娜   维琳娜·艾嘉德(1)   bg3  强制 σ6 圆化（用户反馈太方）
  07 佩洛伊斯 佩洛伊斯·铃(2)     bg2  眼位锚定平移转移（3影为底图，女款铃；bg3=哲版弃用）
用法: python rebake_v44_1114.py bake|sync
"""
import json, os, sys, shutil, subprocess, time
import numpy as np
from PIL import Image, ImageDraw
from scipy import ndimage

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import fix_v43_all as F
import apply_v41b

apply_v41b.RESULTS = F.RESULTS

HERE = os.path.dirname(os.path.abspath(__file__))
BACKUP = r"C:\Users\25485\.zcode\workspace\default\temp\we_v44_backup"
QC = os.path.join(HERE, "qc_v44")

JOBS = {
    "24": {"wiki": "希希芙 (1)", "base": "bg3", "sigma": None},
    "45": {"wiki": "照 (2)", "base": "bg3", "sigma": None},
    "53": {"wiki": "维琳娜·艾嘉德 (1)", "base": "bg3", "sigma": 6.0},
    "07": {"wiki": "佩洛伊斯·铃 (2)", "base": "bg2", "transfer": True},
}


def ann_shapes(jd, W, H):
    """[(多边形画布点阵, label)]"""
    out = []
    for s in jd["shapes"]:
        pts = np.array(s["points"], float)
        px = pts[:, 0] / jd["imageWidth"] * W
        py = pts[:, 1] / jd["imageHeight"] * H
        out.append((np.stack([px, py], 1), s.get("label", "?")))
    return out


def raster(shape_pts, W, H):
    tile = Image.fromarray(np.zeros((H, W), np.uint8))
    ImageDraw.Draw(tile).polygon([(int(x), int(y)) for x, y in shape_pts.tolist()], fill=255)
    return np.asarray(tile) > 0


def mask_from(jd, W, H, sigma):
    """v43 逐形状 closing9+fill+圆化+fill；sigma=None 用自适应，否则强制。"""
    m = np.zeros((H, W), bool)
    for pts, _ in ann_shapes(jd, W, H):
        mm = raster(pts, W, H)
        ys, xs = np.where(mm)
        if not len(xs):
            continue
        mm = ndimage.binary_closing(mm, structure=np.ones((9, 9)))
        mm = ndimage.binary_fill_holes(mm)
        if sigma is None:
            md = min(xs.max() - xs.min(), ys.max() - ys.min())
            sg = 9.0 if md >= 200 else (4.0 if md >= 80 else 1.5)
        else:
            sg = sigma
        g = ndimage.gaussian_filter(mm.astype(float), sg)
        m |= ndimage.binary_fill_holes(g > 0.5)
    return m


def bake(nn, cfgj):
    d = F.dirs_of(nn)
    P = os.path.join(F.BASE, d)
    M = os.path.join(P, "materials")
    os.makedirs(BACKUP, exist_ok=True)
    bdir = os.path.join(BACKUP, nn)
    os.makedirs(bdir, exist_ok=True)
    for rel in ("materials/eyeglow.png", "project.json"):
        src = os.path.join(P, rel.replace("/", os.sep))
        if os.path.exists(src) and not os.path.exists(os.path.join(bdir, rel.replace("/", "_"))):
            shutil.copy2(src, os.path.join(bdir, rel.replace("/", "_")))
    rp = F.res_path(nn)
    if os.path.exists(rp) and not os.path.exists(os.path.join(bdir, "results.json")):
        shutil.copy2(rp, os.path.join(bdir, "results.json"))

    jd = json.load(open(os.path.join(F.ANN, cfgj["wiki"] + ".json"), encoding="utf-8"))
    base = Image.open(os.path.join(M, cfgj["base"] + ".png")).convert("RGB")
    W, H = base.size
    base_gray = np.asarray(base.convert("L"), np.float32)

    if cfgj.get("transfer"):
        # —— 07: bg1/bg2 是同画两版渲染（发丝/高光不同），模板 NCC 两次实测失败
        #         (corr 0.49/0.22)。定案：内部蓝连通域虹膜定位（触边=手臂剔除），
        #         2026-11-14 实测 + 十字复核: bg1(56.10,35.53)% bg2(56.39,33.36)%
        b1a = np.asarray(Image.open(os.path.join(M, "bg1.png")).convert("RGB")).astype(np.float32)
        b2a = np.asarray(base).astype(np.float32)

        def iris_center(img, wx, wy, half=175):
            x0, x1, y0, y1 = wx - half, wx + half, wy - half, wy + half
            sub = img[y0:y1, x0:x1]
            r, g, b = sub[..., 0], sub[..., 1], sub[..., 2]
            blue = (b > 110) & (b > r + 30) & (b > g + 15)
            lab, n = ndimage.label(blue)
            best = None
            for k in range(1, n + 1):
                sel = lab == k
                if sel.sum() < 800:
                    continue
                if sel[0, :].any() or sel[-1, :].any() or sel[:, 0].any() or sel[:, -1].any():
                    continue  # 触边 = 手臂
                if best is None or sel.sum() > best[0].sum():
                    best = (sel, k)
            assert best is not None, "虹膜定位: 窗口内无内部蓝色连通域"
            ys, xs = np.where(best[0])
            return x0 + xs.mean(), y0 + ys.mean(), int(best[0].sum())

        raw = np.zeros((H, W), bool)
        for pts, _ in ann_shapes(jd, W, H):
            raw |= raster(pts, W, H)
        raw = ndimage.binary_fill_holes(
            ndimage.gaussian_filter(
                ndimage.binary_fill_holes(ndimage.binary_closing(raw, structure=np.ones((9, 9)))).astype(float), 6.0) > 0.5)
        ix1, iy1, npx = iris_center(b1a, int(raw.sum() and 0.5610 * W), int(0.3553 * H))
        ix2, iy2, mpx = iris_center(b2a, int(0.5610 * W), int(0.3500 * H))
        ddx, ddy = ix2 - ix1, iy2 - iy1
        assert abs(ddx) < 60 and abs(ddy) < 60 and npx > 1500 and mpx > 1500, \
            "07 虹膜定位异常: d(%.1f,%.1f) 面积(%d,%d)" % (ddx, ddy, npx, mpx)
        mask = np.roll(np.roll(raw, int(round(ddy)), axis=0), int(round(ddx)), axis=1)
        print("  07 虹膜定位: bg1(%.2f,%.2f)%% bg2(%.2f,%.2f)%% -> 平移(%+.1f,%+.1f)px" % (
            ix1 / W * 100, iy1 / H * 100, ix2 / W * 100, iy2 / H * 100, ddx, ddy))
    else:
        mask = mask_from(jd, W, H, cfgj.get("sigma"))

    comps = F.comps_of(mask, W, H, 300)
    assert comps, "%s 蒙版无有效组件" % nn
    old = json.load(open(rp, encoding="utf-8")) if os.path.exists(rp) else {}
    A, B, note = F.assign_ab(comps, old)
    dxa = A["cx"] - old.get("ax", A["cx"]); dya = A["cy"] - old.get("ay", A["cy"])

    res = dict(old)
    res.update({"ax": round(A["cx"], 2), "ay": round(A["cy"], 2),
                "bx": round(B["cx"], 2), "by": round(B["cy"], 2),
                "r_pct": round(max(c["r"] for c in comps), 2), "eyes_visible": "true"})
    res["notes"] = str(res.get("notes", ""))[:110] + (
        "; v44(11-14) 用户重标重烘焙 src=%s base=%s %dcomp %s" % (cfgj["wiki"], cfgj["base"], len(comps), note))
    F.atomic_json(rp, res)
    assert json.load(open(rp, encoding="utf-8"))["ax"] == res["ax"], nn + " results 回读失败"

    Image.fromarray((mask * 255).astype(np.uint8)).save(
        os.path.join(HERE, "trace_masks", "%s_mask_v44.png" % nn))
    glow = F.bake_glow_rgba(np.asarray(base).astype(float) / 255, mask)
    Image.fromarray(glow, "RGBA").save(os.path.join(P, "materials", "eyeglow.png"))
    F.recycle_ps(os.path.join(P, "materials", "eyeglow.tex"))
    apply_v41b.apply_project(d)

    # —— QC
    os.makedirs(QC, exist_ok=True)
    ov = np.asarray(base).copy()
    ov[mask] = (ov[mask] * 0.35 + np.array([0, 255, 0]) * 0.65).astype(np.uint8)
    gnat = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    gnat.paste(Image.fromarray(glow, "RGBA"), (0, 0))
    over = base.convert("RGBA")
    over.alpha_composite(gnat)
    ys, xs = np.where(mask)
    pw, ph = int((xs.max() - xs.min()) * 0.35), int((ys.max() - ys.min()) * 0.35)
    box = (max(0, xs.min() - pw), max(0, ys.min() - ph), min(W, xs.max() + pw), min(H, ys.max() + ph))
    zw = max(400, box[2] - box[0]); zh = max(1, int((box[3] - box[1]) * zw / (box[2] - box[0])))
    zst = Image.new("RGB", (zw * 2 + 4, zh), (20, 20, 20))
    zst.paste(Image.fromarray(ov[box[1]:box[3], box[0]:box[2]]).resize((zw, zh), Image.LANCZOS), (0, 0))
    zst.paste(over.crop(box).convert("RGB").resize((zw, zh), Image.LANCZOS), (zw + 4, 0))
    zst.save(os.path.join(QC, "%s_zoom.png" % nn))
    strip = Image.new("RGB", (W * 2 + 6, H), (20, 20, 20))
    strip.paste(Image.fromarray(ov), (0, 0))
    strip.paste(over.convert("RGB"), (W + 6, 0))
    strip.thumbnail((1500, 1500), Image.LANCZOS)
    strip.save(os.path.join(QC, "%s.png" % nn))
    return "A(%.2f,%.2f) B(%.2f,%.2f) %dcomp %s ΔA(%.2f,%.2f)" % (
        A["cx"], A["cy"], B["cx"], B["cy"], len(comps), note, dxa, dya)


def sync():
    cfgp = F.CFGP
    shutil.copy2(cfgp, os.path.join(BACKUP, "config_pre_v44.json"))
    cfg = json.load(open(cfgp, encoding="utf-8"))
    for nn in JOBS:
        r = json.load(open(F.res_path(nn), encoding="utf-8"))
        P = os.path.join(F.BASE, F.dirs_of(nn))
        key = P.replace(os.sep, "/") + "/scene.json"
        vals = {"pupulseax": r["ax"], "pupulseay": r["ay"], "pupulsebx": r["bx"], "pupulseby": r["by"]}
        cfg["25485"].setdefault("wproperties", {}).setdefault(key, {}).setdefault("Monitor0", {}).update(vals)
        pp = os.path.join(P, "project.json")
        pj = json.load(open(pp, encoding="utf-8"))
        for k, v in vals.items():
            if k in pj["general"]["properties"]:
                pj["general"]["properties"][k]["value"] = v
        tmp = pp + ".tmp"
        json.dump(pj, open(tmp, "w", encoding="utf-8"), ensure_ascii=False, indent="\t")
        os.replace(tmp, pp)
        print(nn, "coords ->", vals)
    F.atomic_json(cfgp, cfg)
    print("config 已写（不动播放列表/选中壁纸）")


def main():
    args = [a for a in sys.argv[1:] if not a.startswith("-")]
    mode = args[0] if args else "bake"
    only = [a for a in args[1:] if a in JOBS]
    jobs = {k: JOBS[k] for k in (only or sorted(JOBS))}
    if mode == "bake":
        F.kill_we()
        fails = []
        for nn in sorted(jobs):
            try:
                print("%s ->" % nn, bake(nn, jobs[nn]))
            except Exception as e:
                fails.append(nn)
                print("%s 失败: %r" % (nn, e))
        if fails:
            print("失败项目:", fails)
        print("bake 完成 —— QC 在 pupilfix\\qc_v44\\，目检后跑 sync")
    elif mode == "sync":
        sync()
        F.verify_restart()
    else:
        print(__doc__)


if __name__ == "__main__":
    main()
