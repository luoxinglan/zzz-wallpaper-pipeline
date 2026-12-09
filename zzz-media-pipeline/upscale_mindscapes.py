# -*- coding: utf-8 -*-
"""意向影画 AI 增强：RealESRGAN x4plus-anime (GPU) -> 统一 3440 宽，输出到 AI增强
显存友好版：结果块直接写 CPU 缓冲，逐图 empty_cache。
同名变体（·/. 差异）直接复制既有增强图，不重复推理。
"""
import sys, re, time, shutil
from pathlib import Path

import numpy as np
import torch
from PIL import Image
from spandrel import ModelLoader

SRC = Path(r"E:\Pictures\壁纸\绝区零\意向影画\原图")
DST = Path(r"E:\Pictures\壁纸\绝区零\意向影画\AI增强")
WEIGHTS = Path(r"E:\Pictures\壁纸\壁纸更新工具\models\RealESRGAN_x4plus_anime_6B.pth")
OUT_WIDTH = 3440
TILE = 384
PAD = 16

def norm_name(s):
    return re.sub(r"[·.．\s]+", "", Path(s).stem.lower())

def upscale_tiled(model, t):
    scale = model.scale
    _, C, H, W = t.shape
    out = torch.zeros((1, C, H * scale, W * scale), dtype=torch.float32)  # CPU 缓冲
    with torch.no_grad():
        for y0 in range(0, H, TILE):
            for x0 in range(0, W, TILE):
                y1, x1 = min(y0 + TILE, H), min(x0 + TILE, W)
                ya, yb = max(0, y0 - PAD), min(H, y1 + PAD)
                xa, xb = max(0, x0 - PAD), min(W, x1 + PAD)
                patch = t[:, :, ya:yb, xa:xb].cuda()
                res = model(patch)
                cy0, cx0 = (y0 - ya) * scale, (x0 - xa) * scale
                ch, cw = (y1 - y0) * scale, (x1 - x0) * scale
                out[:, :, y0 * scale:y1 * scale, x0 * scale:x1 * scale] = \
                    res[0, :, cy0:cy0 + ch, cx0:cx0 + cw].cpu()
                del res
    return out

def main():
    only = sys.argv[1:]
    model = ModelLoader().load_from_file(str(WEIGHTS))
    model = model.to("cuda").eval()
    print(f"model loaded: scale={model.scale}", flush=True)

    # 变体名映射：AI增强里已有等价名字 -> 直接复制
    existing = {}
    for f in DST.glob("*.png"):
        existing.setdefault(norm_name(f.name), f)

    todo = []
    for f in sorted(SRC.glob("*.png")):
        if only and not any(o in f.name for o in only):
            continue
        if (DST / f.name).exists():
            continue
        todo.append(f)
    print(f"{len(todo)} files to process", flush=True)

    for i, f in enumerate(todo, 1):
        t0 = time.time()
        variant = existing.get(norm_name(f.name))
        if variant:
            shutil.copyfile(variant, DST / f.name)
            print(f"[{i}/{len(todo)}] {f.name} <- 复制自 {variant.name}", flush=True)
            continue
        im = Image.open(f).convert("RGB")
        if im.width >= OUT_WIDTH:
            # 2026-12-09 用户定: 原图已达标(>=3440宽), "增强"=原样 -> 直接把原图
            # 复制进 AI增强（该文件夹是最终取用处，必须每张都有）, 不做无意义推理
            shutil.copyfile(f, DST / f.name)
            existing[norm_name(f.name)] = DST / f.name
            print(f"[{i}/{len(todo)}] {f.name} 已达标 {im.width}w <- 原图直拷", flush=True)
            continue
        arr = np.asarray(im).astype(np.float32) / 255.0
        t = torch.from_numpy(arr).permute(2, 0, 1).unsqueeze(0)
        up = upscale_tiled(model, t)
        up = up.clamp(0, 1).squeeze(0).permute(1, 2, 0).numpy()
        upim = Image.fromarray((up * 255).round().astype(np.uint8))
        if upim.width > OUT_WIDTH:
            h = round(upim.height * OUT_WIDTH / upim.width)
            upim = upim.resize((OUT_WIDTH, h), Image.LANCZOS)
        upim.save(DST / f.name)
        del up, upim, t, arr
        torch.cuda.empty_cache()
        print(f"[{i}/{len(todo)}] {f.name} {im.size} -> ~{OUT_WIDTH}w {time.time()-t0:.1f}s", flush=True)

if __name__ == "__main__":
    main()
