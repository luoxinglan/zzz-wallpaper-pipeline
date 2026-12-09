# -*- coding: utf-8 -*-
"""v43 全库推广：一律以 6影画（bg3）为唯一基准（用户 2026-11-12 拍板，五项目目验通过后全库推广）。

对每个项目：用户 X-AnyLabeling 标注（wiki 原图，与 bg3 同源 corr≥0.995 实测全配）按 % 投影到 bg3
画布 → closing9+fill+σ圆化(自适应)+fill → RGB=bg3×1.35（暗像素保底 colnorm×0.45）→ 向内羽化 σ3.2 →
eyeglow.png → 回收 .tex → apply_v41b（POT/frag/材质绑定/pupils 前置）→ 质心回写 results。
26 扳机闭眼跳过；17/43/52/27/60 五项目已做完（只参与坐标同步）；68 奥波勒斯拼贴走专用路径
（13 形状、微小瞳自适应 σ、8 槽 frag 常量 g_A0..H0 贪心匹配、2048×2048 半分辨率 POT、
pupulse{a..h}x/y 16 键）。

模式：
  bake            只烘焙（不杀 WE、不写 config）
  sync            只同步（杀 WE → config 坐标 + 播放列表恢复 → 重启 → 校验）
  all [--shutdown] 无人值守全流程：杀 WE → bake → 同步 → 重启校验 →（守卫后关机）
  任一模式加 --dry   干跑：全部计算与匹配照做，但不写任何文件、不杀进程
"""
import json, os, re, sys, time, shutil, subprocess
import numpy as np
from PIL import Image, ImageDraw
from scipy import ndimage

HERE = os.path.dirname(os.path.abspath(__file__))
BASE = r"E:\Program Files (x86)\Steam\steamapps\common\wallpaper_engine\projects\myprojects"
WEROOT = r"E:\Program Files (x86)\Steam\steamapps\common\wallpaper_engine"
CFGP = WEROOT + "/config.json"
RESULTS = os.path.join(HERE, "results")
TM = os.path.join(HERE, "trace_masks")
QC = os.path.join(HERE, "qc_v43_all")
BACKUP = r"C:\Users\25485\.zcode\workspace\default\temp\we_v43_backup"
ANN = r"C:\Users\25485\.zcode\workspace\default\zzz-iris-annot\images"
PLAYLIST_BAK = os.path.join(BACKUP, "monitor0_selection.json")
OV_PATH = os.path.join(HERE, "circle_overrides.json")

DRY = "--dry" in sys.argv
SHUTDOWN = "--shutdown" in sys.argv

DONE = ["17", "43", "52", "27", "60"]          # 已 v43 烘焙过（只同步坐标）
SKIP_CLOSED = ["26"]                            # 闭眼，永久跳过
# 54 个标准项目 -> wiki 标注文件（缩略相关全 ≥0.995，2026-11-13 实测）
PAIRS_AUTO = {
    "01": "「11号」 (1)", "02": "「席德」 (1)", "03": "亚历山德丽娜·莎芭丝缇安 (1)",
    "04": "仪玄 (1)", "05": "伊德海莉·墨菲 (1)", "06": "伊芙琳·舒瓦利耶 (1)",
    # !! 07 佩洛伊斯特殊：bg3=哲版男体双色调画（非显示基准），2026-11-14 起烘焙基准改为
    #    bg2(3影)+铃(2)标注+虹膜定位平移(+10,-41)px，走 rebake_v44_1114.py 专用路径，
    #    勿用 bake_standard 从 bg3 烘焙（会回退成哲版错位蒙版）。
    "07": "佩洛伊斯·哲 (1)", "08": "克拉蕾·弗林特 (3)", "09": "冯·莱卡恩 (1)",
    "11": "凯撒·金 (1)", "12": "千夏 (2)", "13": "南宫羽 (1)", "14": "卢西娅·艾洛温 (3)",
    "16": "可琳·威克斯 (1)", "18": "奥菲丝·马格努森&「鬼火」 (1)", "20": "妮可·德玛拉 (1)",
    "21": "安东·伊万诺夫 (1)", "23": "安比·德玛拉 (1)", "24": "希希芙 (1)",
    "25": "希格莉德·德拉叙尔 (1)", "28": "星见雅 (1)", "29": "普罗米娅 (3)",
    "30": "月城柳 (1)", "32": "本·比格 (1)", "33": "朱鸢 (1)", "34": "柏妮思·怀特 (1)",
    "35": "格莉丝·霍华德 (1)", "36": "橘福福 (1)", "37": "比利·奇德 (1)",
    "39": "波可娜·费雷尼 (1)", "40": "洛克茜·伊芙莉塔·普莱斯 (2)", "41": "派派·韦尔 (1)",
    "42": "浅羽悠真 (1)", "44": "潘引壶 (1)", "45": "照 (2)", "46": "爱丽丝·泰姆菲尔德 (1)",
    "47": "爱芮 (1)", "48": "狛野真斗 (3)", "49": "猫宫又奈 (1)", "50": "珂蕾妲·贝洛伯格 (1)",
    "51": "琉音 (1)", "53": "维琳娜·艾嘉德 (1)", "54": "耀嘉音 (1)", "55": "般岳 (3)",
    "56": "艾莲·乔 (1)", "57": "苍角 (1)", "58": "莱特 (1)", "59": "蕾米埃尔·丹 (3)",
    "61": "诺姆·霍洛维尔 (3)", "63": "赛斯·洛威尔 (1)", "64": "雨果·维拉德 (1)",
    "65": "零号·安比 (1)", "66": "露西亚娜·德·蒙特夫 (3)", "67": "青衣 (1)",
}
W68 = "奥波勒斯小队拼贴 (1)"
SLOTS68 = [("A", "ax", "ay", "奥菲丝眼1"), ("B", "bx", "by", "鬼火眼"),
           ("C", "ax", "ay", "11号眼1"), ("D", "bx", "by", "11号眼2"),
           ("E", "ax", "ay", "席德眼1"), ("F", "bx", "by", "席德眼2"),
           ("G", "ax", "ay", "安比眼1"), ("H", "bx", "by", "安比眼2")]

sys.path.insert(0, HERE)
import apply_v41b
apply_v41b.RESULTS = RESULTS  # monkeypatch 迁移前旧路径


def dirs_of(nn):
    cands = [d for d in os.listdir(BASE)
             if d.startswith("zzz_mindscape_%s_" % nn) and not d.endswith("_obol")]
    if not cands:
        raise FileNotFoundError(nn)
    return cands[0]


def res_path(nn):
    return os.path.join(RESULTS, "%d.json" % int(nn))


def atomic_json(path, obj):
    if DRY:
        return
    tmp = path + ".tmp"
    json.dump(obj, open(tmp, "w", encoding="utf-8"), ensure_ascii=False, indent="\t")
    os.replace(tmp, path)


def recycle_ps(path):
    if DRY:
        return
    ps = ("Add-Type -AssemblyName Microsoft.VisualBasic; "
          "[Microsoft.VisualBasic.FileIO.FileSystem]::DeleteFile('%s', 'OnlyErrorDialogs', 'SendToRecycleBin')" % path)
    r = subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", ps],
                       capture_output=True, text=True)
    if r.returncode != 0:
        raise RuntimeError("recycle failed: %s" % r.stderr[-150:])


def ann_mask_on(jd, W, H):
    """labelme % 投影到目标画布；每形状自适应圆化（大 σ9 / 中 σ4 / 小 σ1.5，防微小瞳被 σ9 抹掉）。"""
    JW, JH = jd["imageWidth"], jd["imageHeight"]
    mask = np.zeros((H, W), bool)
    for s in jd["shapes"]:
        pts = np.array(s["points"], float)
        px = (pts[:, 0] / JW * W).astype(int)
        py = (pts[:, 1] / JH * H).astype(int)
        tile = np.zeros((H, W), np.uint8)
        im = Image.fromarray(tile)
        ImageDraw.Draw(im).polygon(list(zip(px.tolist(), py.tolist())), fill=255)
        m = np.asarray(im) > 0
        ys, xs = np.where(m)
        if not len(xs):
            continue
        md = min(xs.max() - xs.min(), ys.max() - ys.min())
        m = ndimage.binary_closing(m, structure=np.ones((9, 9)))
        m = ndimage.binary_fill_holes(m)
        sigma = 9.0 if md >= 200 else (4.0 if md >= 80 else 1.5)
        g = ndimage.gaussian_filter(m.astype(float), sigma)
        m = ndimage.binary_fill_holes(g > 0.5)
        mask |= m
    return mask


def comps_of(mask, W, H, minpx):
    lab, n = ndimage.label(mask)
    out = []
    for k in range(1, n + 1):
        sel = lab == k
        sz = int(sel.sum())
        if sz < minpx:
            continue
        cy, cx = ndimage.center_of_mass(sel)
        ys, xs = np.where(sel)
        r_pct = max(xs.max() - xs.min(), (ys.max() - ys.min()) * W / H) / 2 / W * 100
        out.append({"cx": cx / W * 100, "cy": cy / H * 100, "r": r_pct, "px": sz})
    out.sort(key=lambda c: c["cx"])
    return out


def assign_ab(comps, old):
    """A/B 槽位分配：1 眼 B=A；2 眼左=A（与五项目验收约定一致）；>3 眼按旧真值最近邻唯一分配。"""
    if len(comps) == 1:
        return comps[0], comps[0], "1comp B=A"
    if len(comps) == 2:
        return comps[0], comps[1], "left=A"
    oa = (old.get("ax"), old.get("ay"))
    ob = (old.get("bx"), old.get("by"))
    if oa[0] is None or (abs(oa[0] - ob[0]) < 0.5 and abs(oa[1] - ob[1]) < 0.5):
        return comps[0], comps[1], "left=A(old退化)"
    cand = []
    for i, c in enumerate(comps):
        cand.append((((c["cx"] - oa[0]) ** 2 + (c["cy"] - oa[1]) ** 2) ** 0.5, 0, i))
        cand.append((((c["cx"] - ob[0]) ** 2 + (c["cy"] - ob[1]) ** 2) ** 0.5, 1, i))
    cand.sort()
    A = B = None
    for d, slot, i in cand:
        if slot == 0 and A is None:
            A = comps[i]
        elif slot == 1 and B is None:
            B = comps[i]
        if A is not None and B is not None:
            break
    return A, B, "nearest-old(+%d纹理附加)" % (len(comps) - 2)


def bake_glow_rgba(bg3f, mask):
    """v42b 向内羽化 + RGB=bg3×1.35（colnorm×0.45 保底），预乘 RGBA。"""
    alpha = ndimage.gaussian_filter(mask.astype(float), 3.2) * mask
    peak = float(alpha[mask].max())
    alpha = np.clip(alpha / max(peak, 1e-6), 0, 1)
    rgb = np.clip(bg3f * 1.35, 0, 1)
    colnorm = bg3f / np.maximum(bg3f.max(axis=2, keepdims=True), 1e-6)
    rgb = np.maximum(rgb, colnorm * 0.45)
    return (np.dstack([rgb * alpha[..., None], alpha[..., None]]) * 255).astype(np.uint8)


def qc_save(nn, bg3, mask, glow_rgba, comps):
    if DRY:
        return
    os.makedirs(QC, exist_ok=True)
    W, H = bg3.size
    ov = np.asarray(bg3).copy()
    ov[mask] = (ov[mask] * 0.35 + np.array([0, 255, 0]) * 0.65).astype(np.uint8)
    gnat = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    gnat.paste(Image.fromarray(glow_rgba, "RGBA"), (0, 0))
    over3 = bg3.convert("RGBA")
    over3.alpha_composite(gnat)
    ys, xs = np.where(mask)
    pw, ph = int((xs.max() - xs.min()) * 0.35), int((ys.max() - ys.min()) * 0.35)
    box = (max(0, xs.min() - pw), max(0, ys.min() - ph), min(W, xs.max() + pw), min(H, ys.max() + ph))
    zw = max(400, box[2] - box[0])
    zh = max(1, int((box[3] - box[1]) * zw / (box[2] - box[0])))
    zst = Image.new("RGB", (zw * 2 + 4, zh), (20, 20, 20))
    zst.paste(Image.fromarray(ov[box[1]:box[3], box[0]:box[2]]).resize((zw, zh), Image.LANCZOS), (0, 0))
    zst.paste(over3.crop(box).convert("RGB").resize((zw, zh), Image.LANCZOS), (zw + 4, 0))
    zst.save(os.path.join(QC, "%s_zoom.png" % nn))
    strip = Image.new("RGB", (W * 2 + 6, H), (20, 20, 20))
    strip.paste(Image.fromarray(ov), (0, 0))
    strip.paste(over3.convert("RGB"), (W + 6, 0))
    strip.thumbnail((1500, 1500), Image.LANCZOS)
    strip.save(os.path.join(QC, "%s.png" % nn))


def bake_standard(nn, wiki):
    d = dirs_of(nn)
    P = os.path.join(BASE, d)
    M = os.path.join(P, "materials")
    bdir = os.path.join(BACKUP, nn)
    if not DRY:
        os.makedirs(bdir, exist_ok=True)
        for rel in ("materials/eyeglow.png", "materials/effects/eyeflash.json",
                    "shaders/effects/eyeflash.frag", "project.json", "scene.json"):
            src = os.path.join(P, rel.replace("/", os.sep))
            if os.path.exists(src) and not os.path.exists(os.path.join(bdir, rel.replace("/", "_"))):
                shutil.copy2(src, os.path.join(bdir, rel.replace("/", "_")))
        rp = res_path(nn)
        if os.path.exists(rp) and not os.path.exists(os.path.join(bdir, "results.json")):
            shutil.copy2(rp, os.path.join(bdir, "results.json"))
    jd = json.load(open(os.path.join(ANN, wiki + ".json"), encoding="utf-8"))
    bg3 = Image.open(os.path.join(M, "bg3.png")).convert("RGB")
    W, H = bg3.size
    assert Image.open(os.path.join(M, "bg2.png")).size == (W, H), "%s bg2/bg3 画布不一致" % nn
    mask = ann_mask_on(jd, W, H)
    comps = comps_of(mask, W, H, 300)
    assert comps, "%s 蒙版无有效组件" % nn
    old = json.load(open(res_path(nn), encoding="utf-8")) if os.path.exists(res_path(nn)) else {}
    A, B, note = assign_ab(comps, old)
    dxa = A["cx"] - old.get("ax", A["cx"]); dya = A["cy"] - old.get("ay", A["cy"])
    if not DRY:
        res = dict(old)
        res.update({"ax": round(A["cx"], 2), "ay": round(A["cy"], 2),
                    "bx": round(B["cx"], 2), "by": round(B["cy"], 2),
                    "r_pct": round(max(c["r"] for c in comps), 2), "eyes_visible": "true"})
        res["notes"] = str(res.get("notes", ""))[:110] + (
            "; v43all(11-14) bg3标注投影 src=%s %dcomp %s" % (wiki, len(comps), note))
        atomic_json(res_path(nn), res)
        assert json.load(open(res_path(nn), encoding="utf-8"))["ax"] == res["ax"], nn + " results 回读失败"
        os.makedirs(TM, exist_ok=True)
        Image.fromarray((mask * 255).astype(np.uint8)).save(os.path.join(TM, "%s_mask_bg3.png" % nn))
        glow = bake_glow_rgba(np.asarray(bg3).astype(float) / 255, mask)
        Image.fromarray(glow, "RGBA").save(os.path.join(P, "materials", "eyeglow.png"))
        recycle_ps(os.path.join(P, "materials", "eyeglow.tex"))
        apply_v41b.apply_project(d)
        qc_save(nn, bg3, mask, glow, comps)
    return "A(%.2f,%.2f) B(%.2f,%.2f) %dcomp %s ΔA(%.2f,%.2f)" % (
        A["cx"], A["cy"], B["cx"], B["cy"], len(comps), note, dxa, dya)


def bake_68():
    d = dirs_of("68")
    P = os.path.join(BASE, d)
    M = os.path.join(P, "materials")
    bdir = os.path.join(BACKUP, "68")
    if not DRY:
        os.makedirs(bdir, exist_ok=True)
        for rel in ("materials/eyeglow.png", "materials/effects/eyeflash.json",
                    "shaders/effects/eyeflash.frag", "project.json", "scene.json"):
            src = os.path.join(P, rel.replace("/", os.sep))
            if os.path.exists(src) and not os.path.exists(os.path.join(bdir, rel.replace("/", "_"))):
                shutil.copy2(src, os.path.join(bdir, rel.replace("/", "_")))
    jd = json.load(open(os.path.join(ANN, W68 + ".json"), encoding="utf-8"))
    bg3 = Image.open(os.path.join(M, "bg3.png")).convert("RGB")
    W, H = bg3.size
    mask = ann_mask_on(jd, W, H)
    comps = comps_of(mask, W, H, 50)
    # 旧 8 槽常量 → 贪心唯一匹配
    frag = open(os.path.join(P, "shaders", "effects", "eyeflash.frag"), encoding="utf-8", errors="ignore").read()
    slots = {t: (float(a), float(b)) for t, a, b in
             re.findall(r"const vec2 g_([A-H])0 = vec2\(([\d.]+), ([\d.]+)\);", frag)}
    assert len(slots) == 8, "68 frag 槽位常量缺失: %s" % sorted(slots)
    cand = []
    for t, (ox, oy) in slots.items():
        for i, c in enumerate(comps):
            cand.append((((c["cx"] - ox) ** 2 + (c["cy"] - oy) ** 2) ** 0.5, t, i))
    cand.sort()
    slot2comp, used = {}, set()
    for dist, t, i in cand:
        if t not in slot2comp and i not in used:
            slot2comp[t] = comps[i]
            used.add(i)
    extra = [c for i, c in enumerate(comps) if i not in used]
    if not DRY:
        # 烘焙：RGB 预乘内容 → 半分辨率 2048×1126 垫进 2048×2048（沿用 68 专用 POT/frag 约定）
        bg3f = np.asarray(bg3).astype(float) / 255
        alpha = ndimage.gaussian_filter(mask.astype(float), 3.2) * mask
        peak = float(alpha[mask].max())
        alpha = np.clip(alpha / max(peak, 1e-6), 0, 1)
        rgb = np.clip(bg3f * 1.35, 0, 1)
        colnorm = bg3f / np.maximum(bg3f.max(axis=2, keepdims=True), 1e-6)
        rgb = np.maximum(rgb, colnorm * 0.45)
        content = rgb * alpha[..., None]
        small = Image.fromarray(np.clip(content, 0, 255).astype(np.uint8), "RGB").resize((2048, 1126), Image.LANCZOS)
        canvas = Image.new("RGB", (2048, 2048), (0, 0, 0))
        canvas.paste(small, (0, 0))
        canvas.save(os.path.join(P, "materials", "eyeglow.png"))
        recycle_ps(os.path.join(P, "materials", "eyeglow.tex"))
        # frag 重写（update_equal.py 模板，常量=新槽位质心）
        pairs = "\n".join(
            'uniform float g_G%s; // {"material":"%s水平(%%)"}' % (t, lab) +
            '\nuniform float g_G%sy; // {"material":"%s垂直(%%)"}' % (t, lab)
            for t, _, _, lab in SLOTS68)
        consts = "\n".join("const vec2 g_%s0 = vec2(%.3f, %.3f);" % (
            t, slot2comp[t]["cx"], slot2comp[t]["cy"]) for t, _, _, _ in SLOTS68)
        blocks = []
        for t, _, _, _ in SLOTS68:
            blocks.append(
                '\tfloat d%s = length(vec2((pc.x - g_%s0.x) * 1.8194, pc.y - g_%s0.y));\n'
                '\tvec2 o%s = vec2(g_G%s.x - g_%s0.x, g_G%sy - g_%s0.y) * 0.01;\n'
                '\toff = mix(off, o%s, step(d%s, best));\n'
                '\tbest = mix(best, d%s, step(d%s, best));'
                % (t, t, t, t, t, t, t, t, t, t, t, t))
        frag_new = '''varying vec4 v_TexCoord;
varying float v_Pulse;

uniform sampler2D g_Texture0; // {"hidden":true}
uniform sampler2D g_Texture1; // {"material":"eyeglow","mode":"rgbmask","default":"util/black"}

%s
uniform float g_Gr; // {"material":"瞳孔半径(层高%%)"}

const vec2 g_GlowUV = vec2(1.0, 0.5498);
// 眼坐标常量 = 等宽拼图画布%% v43all(11-14) 用户标注投影 bg3 (奥菲丝/鬼火/11号x2/席德x2/安比x2; 26扳机闭眼无)
%s
// eyeglow.png 自带POT画布2048x2048, 内容2048x1126置左上, 采样UV乘内容占比
void main() {
	vec4 base = texSample2D(g_Texture0, v_TexCoord.xy);
	vec2 pc = v_TexCoord.xy * 100.0;
	float best = 100000.0;
	vec2 off = vec2(0.0, 0.0);
%s
	vec2 uvg = (v_TexCoord.xy - off) * g_GlowUV;
	vec4 glow = texSample2D(g_Texture1, uvg);
	vec3 outc = base.rgb + glow.rgb * (v_Pulse * 1.35 + 0.08);
	gl_FragColor = vec4(min(outc, vec3(1.0, 1.0, 1.0)), base.a);
}
''' % (pairs, consts, "\n".join(blocks))
        open(os.path.join(P, "shaders", "effects", "eyeflash.frag"), "w", encoding="utf-8").write(frag_new)
        # project.json 滑块默认值
        pp = os.path.join(P, "project.json")
        pj = json.load(open(pp, encoding="utf-8"))
        props = pj["general"]["properties"]
        for t, _, _, _ in SLOTS68:
            props["pupulse%sx" % t.lower()]["value"] = round(slot2comp[t]["cx"], 2)
            props["pupulse%sy" % t.lower()]["value"] = round(slot2comp[t]["cy"], 2)
        tmp = pp + ".tmp"
        json.dump(pj, open(tmp, "w", encoding="utf-8"), ensure_ascii=False, indent="\t")
        os.replace(tmp, pp)
        # results 记录（68 无历史 results，新建供工具兼容）
        ab = [slot2comp.get("A"), slot2comp.get("B")]
        atomic_json(res_path("68"), {
            "nn": "68", "eyes_visible": "true",
            "ax": round(ab[0]["cx"], 2), "ay": round(ab[0]["cy"], 2),
            "bx": round(ab[1]["cx"], 2), "by": round(ab[1]["cy"], 2),
            "r_pct": round(max(c["r"] for c in comps), 2),
            "confidence": "v43all_annotation",
            "notes": "v43all(11-14) 用户13形状标注投影 bg3；8槽frag g_A0..H0+pupulse{a..h}；%dcomp/%d纹理附加" % (
                len(comps), len(extra)),
            "eyes": [{"tag": t, "label": lab, "cx_pct": round(slot2comp[t]["cx"], 2),
                      "cy_pct": round(slot2comp[t]["cy"], 2), "r_pct": round(slot2comp[t]["r"], 2)}
                     for t, _, _, lab in SLOTS68]})
        # 材质绑定核验
        mat = json.load(open(os.path.join(P, "materials", "effects", "eyeflash.json"), encoding="utf-8"))
        if mat["passes"][0].get("textures") != [None, "eyeglow"]:
            mat["passes"][0]["textures"] = [None, "eyeglow"]
            atomic_json(os.path.join(P, "materials", "effects", "eyeflash.json"), mat)
        # QC：全图叠加 + 8 槽特写
        os.makedirs(QC, exist_ok=True)
        ov = np.asarray(bg3).copy()
        ov[mask] = (ov[mask] * 0.35 + np.array([0, 255, 0]) * 0.65).astype(np.uint8)
        ovim = Image.fromarray(ov)
        ovim.thumbnail((1500, 1500), Image.LANCZOS)
        ovim.save(os.path.join(QC, "68.png"))
        cells = []
        for t, _, _, lab in SLOTS68:
            c = slot2comp[t]
            cxp, cyp = c["cx"] / 100 * W, c["cy"] / 100 * H
            rad = 0.025 * W
            box = (int(max(0, cxp - rad)), int(max(0, cyp - rad)),
                   int(min(W, cxp + rad)), int(min(H, cyp + rad)))
            im = Image.fromarray(ov[box[1]:box[3], box[0]:box[2]])
            im.thumbnail((420, 420), Image.LANCZOS)
            head = Image.new("RGB", (im.width, 22), (16, 16, 16))
            ImageDraw.Draw(head).text((4, 4), "%s %s" % (t, lab), fill=(255, 255, 120))
            cel = Image.new("RGB", (im.width, im.height + 22), (0, 0, 0))
            cel.paste(head, (0, 0))
            cel.paste(im, (0, 22))
            cells.append(cel)
        wmax = max(c.width for c in cells)
        sheet = Image.new("RGB", (wmax * 2 + 6, (cells[0].height + cells[1].height) * 2 + 18), (20, 20, 20))
        sheet.paste(cells[0], (0, 0)); sheet.paste(cells[1], (wmax + 6, 0))
        sheet.paste(cells[2], (0, cells[0].height + 6))
        sheet.paste(cells[3], (wmax + 6, cells[1].height + 6))
        sheet.paste(cells[4], (0, cells[0].height + cells[2].height + 12))
        sheet.paste(cells[5], (wmax + 6, cells[1].height + cells[3].height + 12))
        sheet.paste(cells[6], (0, cells[0].height + cells[2].height + cells[4].height + 18))
        sheet.paste(cells[7], (wmax + 6, cells[1].height + cells[3].height + cells[5].height + 18))
        sheet.save(os.path.join(QC, "68_slots.png"))
    mtxt = "; ".join("%s(%.2f,%.2f)" % (t, slot2comp[t]["cx"], slot2comp[t]["cy"])
                     for t, _, _, _ in SLOTS68)
    return "%dcomp %d纹理附加 | %s" % (len(comps), len(extra), mtxt)


def kill_we():
    if DRY:
        return
    for exe in ("wallpaper64.exe", "wallpaper32.exe", "wallpaperui.exe"):
        subprocess.run(["taskkill", "/F", "/IM", exe], capture_output=True)
    time.sleep(6.5)


def write_configs():
    """标准+五项目：pupulseax/ay/bx/by 进 config 现值 + project.json 默认值；68 写 16 槽键。"""
    if DRY:
        for nn in sorted(PAIRS_AUTO) + DONE:
            print("  sync", nn, "->", json.load(open(res_path(nn), encoding="utf-8")))
        print("  sync 68 -> 16 槽键（frag 常量）")
        return
    cfg = json.load(open(CFGP, encoding="utf-8"))
    gen = cfg["25485"]["general"]
    sel = gen["wallpaperconfig"]["selectedwallpapers"]["Monitor0"]
    json.dump(sel, open(os.path.join(BACKUP, "monitor0_pre_sync_all.json"), "w", encoding="utf-8"),
              ensure_ascii=False, indent=1)
    shutil.copy2(PLAYLIST_BAK, os.path.join(BACKUP, "monitor0_selection_backup_allsync.json"))
    gen["wallpaperconfig"]["selectedwallpapers"]["Monitor0"] = json.load(open(PLAYLIST_BAK, encoding="utf-8"))
    for nn in sorted(PAIRS_AUTO) + DONE:
        r = json.load(open(res_path(nn), encoding="utf-8"))
        P = os.path.join(BASE, dirs_of(nn))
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
    # 68 槽位（读 frag 常量）
    P68 = os.path.join(BASE, dirs_of("68"))
    frag = open(os.path.join(P68, "shaders", "effects", "eyeflash.frag"), encoding="utf-8").read()
    slots = {t: (float(a), float(b)) for t, a, b in
             re.findall(r"const vec2 g_([A-H])0 = vec2\(([\d.]+), ([\d.]+)\);", frag)}
    key68 = P68.replace(os.sep, "/") + "/scene.json"
    vals68 = {}
    for t, _, _, _ in SLOTS68:
        vals68["pupulse%sx" % t.lower()] = round(slots[t][0], 2)
        vals68["pupulse%sy" % t.lower()] = round(slots[t][1], 2)
    cfg["25485"].setdefault("wproperties", {}).setdefault(key68, {}).setdefault("Monitor0", {}).update(vals68)
    pp = os.path.join(P68, "project.json")
    pj = json.load(open(pp, encoding="utf-8"))
    for k, v in vals68.items():
        if k in pj["general"]["properties"]:
            pj["general"]["properties"][k]["value"] = v
    tmp = pp + ".tmp"
    json.dump(pj, open(tmp, "w", encoding="utf-8"), ensure_ascii=False, indent="\t")
    os.replace(tmp, pp)
    atomic_json(CFGP, cfg)
    print("config written（播放列表已恢复自 %s）" % PLAYLIST_BAK)


def verify_restart():
    if DRY:
        return
    subprocess.Popen([os.path.join(WEROOT, "wallpaper32.exe")], cwd=WEROOT)
    time.sleep(14)
    tl = subprocess.run(["tasklist"], capture_output=True, text=True).stdout or ""
    print("渲染进程:", "在" if "wallpaper32.exe" in tl else "不在!")
    logp = os.path.join(WEROOT, "log.txt")
    if os.path.exists(logp):
        import datetime
        cutoff = datetime.datetime.utcnow() - datetime.timedelta(seconds=90)
        errs = []
        for line in open(logp, encoding="utf-8", errors="ignore"):
            m = line[:19]
            try:
                t = datetime.datetime.strptime(m.replace("T", " "), "%Y-%m-%d %H:%M:%S")
            except ValueError:
                continue
            if t >= cutoff and "error" in line.lower():
                errs.append(line.strip()[:120])
        print("log 新增 error:", len(errs))
        for e in errs[:6]:
            print("  ", e)


def other_work_running():
    """关机守卫：另一任务（train_v4.py / fix_v43_all.py 非本进程）仍在跑则 True。"""
    try:
        r = subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass",
                            "-File", os.path.join(HERE, "list_py_procs.ps1")],
                           capture_output=True, text=True, timeout=60)
        me = os.getpid()
        for ln in (r.stdout or "").splitlines():
            if "|" not in ln:
                continue
            pid, cmd = ln.split("|", 1)
            if pid.strip().isdigit() and int(pid.strip()) == me:
                continue
            if "train_v4" in cmd or "fix_v43_all" in cmd:
                return True
    except Exception as e:
        print("守卫探测失败，保守跳过关机:", e)
        return True
    return False


def main():
    mode = next((a for a in sys.argv[1:] if not a.startswith("--")), "bake")
    print("模式=%s dry=%s shutdown=%s" % (mode, DRY, SHUTDOWN))
    if mode in ("all", "bake"):
        if mode == "all":
            kill_we()
        fails = []
        for nn in sorted(PAIRS_AUTO):
            try:
                print("%s ->" % nn, bake_standard(nn, PAIRS_AUTO[nn]))
            except Exception as e:
                fails.append(nn)
                print("%s 失败: %r" % (nn, e))
        try:
            print("68 ->", bake_68())
        except Exception as e:
            fails.append("68")
            print("68 失败: %r" % e)
        if fails:
            print("失败项目:", fails)
        if not DRY and not fails:
            ov = json.load(open(OV_PATH, encoding="utf-8")) if os.path.exists(OV_PATH) else {}
            if ov:
                shutil.copy2(OV_PATH, os.path.join(BACKUP, "circle_overrides_backup_all.json"))
                atomic_json(OV_PATH, {})
                print("circle_overrides: 清空 %d 个陈旧条目（已备份）" % len(ov))
    if mode in ("all", "sync"):
        write_configs()
        verify_restart()
    if mode == "all" and SHUTDOWN and not DRY:
        if other_work_running():
            print("守卫：另一任务仍在运行，跳过关机")
        else:
            subprocess.run(["shutdown", "-s", "-t", "120"])
            print("已排定 120s 后关机")
    print("完成")


if __name__ == "__main__":
    main()
