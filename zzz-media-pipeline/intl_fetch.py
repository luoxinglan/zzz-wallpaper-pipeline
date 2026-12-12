# -*- coding: utf-8 -*-
"""intl (sg ch288) wallpaper-post auto fetch (built 2026-11-12).

Fetches wallpaper-related intl posts left by intl_check.py and lands files
directly into the E:\\Pictures library. Scope (wallpaper pipeline only):
  壁纸分享 | X主题壁纸   -> 绝区零\\主题壁纸\\ 主题壁纸-{X}-[子目录-]原文件名
    (2026-12-12 用户规则: 主题壁纸\\ = 网盘(Drive/minas)专存目录, 包文件
     全量收入不判重——双分辨率都留、与库内任何来源不互斥、同名异内容 -N 共存;
     帖子 fastcdn 压缩预览图非网盘物, 仍按判重弃收)
  丽都有丽事|...          -> 国际服壁纸\\ intl丽都有丽事-{...}-NN
  月历/生日贺图帖不收 (2026-12-09 用户规则: 两者均以国服版本为唯一)
  other intl posts (活动说明/频段/机制/时装/未归档影像/头像...) -> skipped,
  they belong to other pipelines and are mirrored on the CN wiki.

Dedupe: md5 + aHash(hamming<=6) against the intl corpus (国际服壁纸+主题壁纸)
and everything downloaded this run — EXCEPT 主题壁纸 Drive 包文件, which are
collected in full with no dedup (2026-12-12 用户规则). Post preview images
still dedupe (2026-10-28 Roxie lesson). No library file is ever deleted.

State: reads state\\intl_ch288_fresh.json (falls back to .pending.json).
On full success merges post ids into tmp_gdrive all_posts.json and renames
the state file to .done. ANY failure -> exit 2, no promotion (next run retries;
intl_check re-collects unpromoted posts automatically).

All traffic via Clash 127.0.0.1:7897 (sg-public / hoyo.link / Drive are overseas).
Usage: python intl_fetch.py dry|download|refill
  refill = 对 all_posts.json 里全部「壁纸分享」帖重列 Drive 包, 按原文件名补齐
  主题壁纸\\ 缺失文件(两套命名[原始/编号偏移]任一存在即跳过, 不判重)——
  修复历史上被误判重弃收的包文件; 不动帖子图、不升级状态。
"""
import hashlib
import json
import os
import re
import sys
import time
import html as H

import requests
from PIL import Image

PIPE = os.path.dirname(os.path.abspath(__file__))
FRESH = os.path.join(PIPE, "state", "intl_ch288_fresh.json")
PENDING = os.path.join(PIPE, "state", "intl_ch288_fresh.pending.json")
DONE = os.path.join(PIPE, "state", "intl_ch288_fresh.done.json")
LOG = os.path.join(PIPE, "state", "intl_fetch.log")
ALL_POSTS = r"E:\Pictures\壁纸\壁纸更新工具\tmp_gdrive\all_posts.json"
RESOLVED = r"E:\Pictures\壁纸\壁纸更新工具\tmp_gdrive\resolved_links.json"
WP = r"E:\Pictures\壁纸\绝区零"  # 2026-11-29: intl 内容一律落 国际服壁纸\（非 wiki 不入收录）

# 2026-12-09 重构: 判重基座不再只看落点文件夹（11-29 迁移后曾变成空文件夹）。
# intl 语料 = 国际服壁纸 + 主题壁纸 两处 persistent 索引（md5 + aHash hamming<=6）。
# 与 wiki 镜像（收录）不互判——2026-11-24 用户裁定两种官方来源并存。
sys.path.insert(0, PIPE)
from library_index import LibraryIndex, AHashScope, ahash_bytes  # noqa: E402

INTL_ROOTS = [os.path.join(WP, "国际服壁纸"), os.path.join(WP, "主题壁纸")]

PX = {"http": "http://127.0.0.1:7897", "https": "http://127.0.0.1:7897"}
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36")
S = requests.Session()
S.proxies = PX
S.headers["User-Agent"] = UA
BASE = "https://sg-public-api-static.hoyoverse.com/content_v2_user/app/3e9196a4b9274bd7"

# 月历/生日贺图不收 (2026-12-09 用户规则: 两者均以国服版本为唯一; 误收的 intl 月历4张+仪玄生日1张已回收)
FETCH_KEYS = ("壁纸分享", "丽都有丽事")
MEDIA_EXT = (".jpg", ".jpeg", ".png", ".webp", ".gif", ".mp4")


def sanitize(s):
    s = re.sub(r'[\\/:*?"<>|\r\n]', "", s)
    s = re.sub(r"\s+", "", s)
    return s.strip("　-|")


def md5b(data):
    return hashlib.md5(data).hexdigest()


def md5f(path):
    h = hashlib.md5()
    with open(path, "rb") as f:
        for blk in iter(lambda: f.read(1 << 20), b""):
            h.update(blk)
    return h.hexdigest()


def ahash_img(im):
    g = im.convert("L").resize((8, 8), Image.LANCZOS)
    px = list(g.getdata())
    avg = sum(px) / len(px)
    return [1 if p > avg else 0 for p in px]


def ahash_bytes(data):
    try:
        import io
        return ahash_img(Image.open(io.BytesIO(data)))
    except Exception:
        return None


def ahash_file(path):
    try:
        return ahash_img(Image.open(path))
    except Exception:
        return None


def hamming(a, b):
    return sum(x != y for x, y in zip(a, b))


class FullDir:
    """Writer for full-collect categories (no per-run dedup index needed)."""

    def __init__(self, catdir):
        self.dir = os.path.join(WP, catdir)

    def add_bytes(self, data, base):
        os.makedirs(self.dir, exist_ok=True)
        stem, ext = os.path.splitext(base)
        cand = os.path.join(self.dir, base)
        i = 2
        while os.path.exists(cand):
            cand = os.path.join(self.dir, f"{stem}-{i}{ext}")
            i += 1
        with open(cand, "wb") as f:
            f.write(data)
        return cand


def dest_for(title):
    """2026-11-29 用户规则: intl 内容非 wiki 来源, 一律落 绝区零[国际服壁纸];
    文件名前缀保留原系列名以维持命名规律."""
    t = title.strip()
    m = re.search(r"《绝区零》(\d{4})年(\d{1,2})月月历壁纸", t)
    if m:
        return ("国际服壁纸", f"月历-{m.group(1)}年{m.group(2)}月-intl-")
    m = re.search(r"壁纸分享\s*\|\s*(.+?)主题壁纸", t)
    if m:
        # 2026-12-12 用户规则: 主题壁纸\ = 网盘(Drive)专存目录, 全量收入不判重
        return ("主题壁纸", f"主题壁纸-{sanitize(m.group(1))}-")
    m = re.search(r"生日快乐(.+?)丨(.+)", t)
    if m:
        return ("国际服壁纸", f"intl生日-{sanitize(m.group(1))}-{sanitize(m.group(2))}-")
    if "生日快乐" in t:
        return ("国际服壁纸", f"intl生日-{sanitize(t)}-")
    if "丽都有丽事" in t:
        tail = re.sub(r"^丽都有丽事\s*\|?\s*", "", t)
        return ("国际服壁纸", f"intl丽都有丽事-{sanitize(tail)}-")
    return ("国际服壁纸", f"intl其他-{sanitize(t)}-")


class CatCache:
    """md5 + aHash index of one destination category folder, updated on write."""

    def __init__(self, catdir):
        self.catdir = catdir
        self.dir = os.path.join(WP, catdir)
        self.m5 = set()
        self.ah = []
        if os.path.isdir(self.dir):
            for fn in os.listdir(self.dir):
                p = os.path.join(self.dir, fn)
                if os.path.isfile(p):
                    try:
                        self.m5.add(md5f(p))
                        h = ahash_file(p)
                        if h:
                            self.ah.append(h)
                    except OSError:
                        pass

    def is_dup(self, data):
        h = md5b(data)
        if h in self.m5:
            return True, h, None
        ah = ahash_bytes(data)
        if ah and any(hamming(ah, x) <= 6 for x in self.ah):
            return True, h, ah
        return False, h, ah

    def add_bytes(self, data, base):
        os.makedirs(self.dir, exist_ok=True)
        stem, ext = os.path.splitext(base)
        cand = os.path.join(self.dir, base)
        i = 2
        while os.path.exists(cand):
            cand = os.path.join(self.dir, f"{stem}-{i}{ext}")
            i += 1
        with open(cand, "wb") as f:
            f.write(data)
        self.m5.add(md5b(data))
        ah = ahash_file(cand)
        if ah:
            self.ah.append(ah)
        return cand


def resolve_link(link, resolved):
    if link in resolved and resolved[link].get("kind") in ("folder", "file"):
        return resolved[link]
    url = link
    try:
        for _ in range(6):
            r = S.get(url, allow_redirects=False, timeout=30)
            if r.status_code in (301, 302, 303, 307, 308):
                url = r.headers["Location"]
                if url.startswith("/"):
                    url = "https://hoyo.link" + url
            else:
                break
        kind, fid = "other", None
        m = re.search(r"drive\.google\.com/drive/folders/([A-Za-z0-9_-]+)", url)
        if m:
            kind, fid = "folder", m.group(1)
        else:
            m = re.search(r"drive\.google\.com/file/d/([A-Za-z0-9_-]+)", url)
            if m:
                kind, fid = "file", m.group(1)
        resolved[link] = {"final": url, "kind": kind, "id": fid, "status": r.status_code}
    except Exception as e:
        resolved[link] = {"final": url, "kind": "error", "error": str(e)}
    return resolved[link]


def list_drive_folder(folder_id, _depth=0, _seen=None):
    if _seen is None:
        _seen = set()
    if folder_id in _seen or _depth > 4:
        return []
    _seen.add(folder_id)
    out = []
    for attempt in range(3):
        try:
            r = S.get(f"https://drive.google.com/embeddedfolderview?id={folder_id}#list", timeout=60)
            break
        except Exception:
            if attempt == 2:
                return None
            time.sleep(2)
    blocks = re.split(r'<div class="flip-entry"', r.text)[1:]
    for b in blocks:
        mid = re.search(r'id="entry-([A-Za-z0-9_-]+)"', b)
        mhref = re.search(r'href="(https://drive\.google\.com/[^"]+)"', b)
        mtitle = re.search(r'flip-entry-title">([^<]+)</div>', b)
        if not (mid and mhref):
            continue
        fid, href = mid.group(1), mhref.group(1)
        name = H.unescape(mtitle.group(1)) if mtitle else fid
        if "/drive/folders/" in href:
            sub = list_drive_folder(fid, _depth + 1, _seen)
            if sub is None:
                return None
            for sid, sname, spath in sub:
                out.append((sid, sname, name + "/" + spath))
        else:
            out.append((fid, name, name))
    return out


def drive_download(fid):
    url = f"https://drive.usercontent.google.com/download?id={fid}&export=download&confirm=t"
    for attempt in range(3):
        try:
            r = S.get(url, timeout=300)
            ct = r.headers.get("content-type", "")
            if r.status_code == 200 and "text/html" not in ct:
                return r.content
            if "text/html" in ct and "confirm" in r.text:
                kv = dict(re.findall(r'name="([^"]+)" value="([^"]*)"', r.text))
                kv.update({"id": fid, "export": "download", "confirm": "t"})
                r = S.get("https://drive.usercontent.google.com/download", params=kv, timeout=300)
                if r.status_code == 200 and "text/html" not in r.headers.get("content-type", ""):
                    return r.content
            return None
        except Exception:
            time.sleep(2 * (attempt + 1))
    return None


def fetch_detail(pid):
    r = S.get(f"{BASE}/getContent",
              params={"iChanId": 288, "iInfoId": pid, "sLangKey": "zh-cn"}, timeout=30)
    j = r.json()
    if j.get("retcode") != 0:
        return None
    content = (j.get("data") or {}).get("sContent") or ""
    hl = sorted(set(re.findall(r"https?://hoyo\.link/[A-Za-z0-9]+", content)))
    imgs = sorted(set(re.findall(
        r"https?://[^\"'\\s\\\\]+?(?:\.jpg|\.png|\.jpeg|\.webp)[^\"'\\s\\\\]*", content)))
    imgs += sorted(set(re.findall(
        r"https?://fastcdn\.hoyoverse\.com/content-v2/nap/\d+/[a-f0-9]+_\d+\.jpg", content)))
    return hl, sorted(set(imgs))


def main():
    mode = sys.argv[1] if len(sys.argv) > 1 else "dry"
    logf = open(LOG, "a", encoding="utf-8")

    def log(msg):
        print(msg, flush=True)
        logf.write(msg + "\n")

    if mode == "refill":
        # 全量收入补齐: 遍历 all_posts.json 全部「壁纸分享」帖, 按原文件名补缺 主题壁纸\
        allp = json.load(open(ALL_POSTS, encoding="utf-8"))
        posts, hits, skipped = [], [], []
        for p in allp:
            t = (p.get("sTitle") or "").strip()
            if "壁纸分享" in t:
                q = {"iInfoId": p["iInfoId"], "sTitle": t}
                posts.append(q)
                hits.append(q)
        log(f"== refill {time.strftime('%Y-%m-%d %H:%M:%S')} 壁纸分享帖 {len(hits)}")
    else:
        src = FRESH if os.path.exists(FRESH) else (PENDING if os.path.exists(PENDING) else None)
        if not src:
            log("无 intl 待处理状态文件，结束。")
            logf.close()
            return
        posts = json.load(open(src, encoding="utf-8"))
        hits = [p for p in posts if any(k in (p.get("sTitle") or "") for k in FETCH_KEYS)]
        skipped = [p for p in posts if not any(k in (p.get("sTitle") or "") for k in FETCH_KEYS)]
        log(f"== run {time.strftime('%Y-%m-%d %H:%M:%S')} mode={mode} 帖子{len(posts)} "
            f"壁纸类{len(hits)} 跳过{len(skipped)}")

    cats = {}
    run_m5 = set()
    new = dup = fail = 0
    exists_skip = 0

    FULL_COLLECT = {"主题壁纸"}  # 2026-12-12 用户规则: 网盘专存目录, 包文件全量收入不判重

    if mode == "refill":
        # refill 只按文件名补缺, 不查也不建判重索引(新增文件由下次 download 的刷新纳新)
        idx = asc = None
    else:
        idx = LibraryIndex(INTL_ROOTS, cache_name="library_index_intl.json")
        asc = AHashScope("intl", INTL_ROOTS)
        if mode == "download":
            n_hash, n_gone, dt = idx.refresh()
            if n_hash or n_gone:
                log(f"intl 索引刷新: 新哈希 {n_hash} 失效 {n_gone} ({dt:.0f}s)")
            asc.ensure()  # 惰性：首次建 主题壁纸 分区索引较慢，之后秒级
        else:
            asc.ensure(build=False)  # dry 只用现有缓存，不现场解码

    def handle_bytes(data, cat, base):
        """Returns 'new' | 'dup' | 'fail-reason'."""
        nonlocal new, dup
        h = md5b(data)
        if h in run_m5 or idx.find_md5(h):
            dup += 1
            log(f"  = 重复弃收 {cat}\\{base}")
            return "dup"
        if asc.dup_of(data=data):
            dup += 1
            log(f"  = 感知重复弃收 {cat}\\{base}")
            return "dup"
        cand = cats[cat].add_bytes(data, base)
        run_m5.add(h)
        idx.add_file(cand)
        asc.note_add(cand)
        new += 1
        log(f"  + {cat}\\{base}")
        return "new"

    def add_full(data, cat, base, alt_base=None):
        """全量收入(主题壁纸 网盘专存目录): 不判重; 两套命名任一已存在即跳过
        (refill 用 alt_base 兼容编号偏移命名), 同名异内容 -N 后缀共存."""
        nonlocal new, exists_skip
        d = os.path.join(WP, cat)
        cand = os.path.join(d, base)
        hit = base
        if not os.path.exists(cand) and alt_base and alt_base != base:
            cand = os.path.join(d, alt_base)
            hit = alt_base
        if os.path.exists(cand):
            try:
                same = md5f(cand) == md5b(data)
            except OSError:
                same = False
            if same:
                exists_skip += 1
                log(f"  · 已存在 {cat}\\{hit}")
                return "exists"
        cand = cats[cat].add_bytes(data, base)
        run_m5.add(md5b(data))
        if idx is not None:
            idx.add_file(cand)
            asc.note_add(cand)
        new += 1
        log(f"  + 全量收入 {cat}\\{base}")
        return "new"

    resolved = json.load(open(RESOLVED, encoding="utf-8")) if os.path.exists(RESOLVED) else {}
    resolved_dirty = False
    for i, p in enumerate(hits):
        pid, title = p["iInfoId"], (p.get("sTitle") or "").strip()
        cat, prefix = dest_for(title)
        log(f"[{i+1}/{len(hits)}] {pid} {title} -> {cat}\\")
        try:
            det = fetch_detail(pid)
        except Exception as e:
            log(f"  详情获取失败: {e}")
            fail += 1
            continue
        if det is None:
            log("  详情 retcode != 0")
            fail += 1
            continue
        hl, imgs = det
        if cat not in cats:
            cats[cat] = FullDir(cat) if cat in FULL_COLLECT else CatCache(cat)
        # 1) Drive pack first (original quality; post inline images dedupe against it)
        # 包内裸数字文件名(1.jpg/2.jpg)补零并接在帖子图编号之后，与帖子图 {n:02d} 连成同一序列
        # (2026-12-09: 修月历包 intl-1/-2 与帖子图 intl-01 混排; refill 不重编号——
        #  12-09 前入库的老包用的是原始名，补缺必须对得上)
        pack_off = 0 if mode == "refill" else len(imgs)
        for link in hl:
            v = resolve_link(link, resolved)
            if link in resolved and resolved[link] is v:
                pass
            else:
                resolved_dirty = True
            if v["kind"] == "folder":
                items = list_drive_folder(v["id"])
                if items is None:
                    log(f"  Drive 列表失败 {v['id']}")
                    fail += 1
                    continue
                log(f"  Drive 包 {len(items)} 项")
                for fid, name, subpath in items:
                    if not name:
                        continue
                    if not name.lower().endswith(MEDIA_EXT):
                        log(f"  - 非媒体跳过 {name}")
                        continue
                    sub = subpath.rsplit("/", 1)[0] if "/" in subpath else ""
                    pre2 = prefix + (sanitize(sub.split("/")[-1]) + "-" if sub else "")
                    stem, _, ext2 = name.rpartition(".")
                    alt = None
                    if stem.isdigit():
                        raw_name = name
                        name = f"{int(stem) + pack_off:02d}.{ext2}"
                        # refill 时老包是原始名、新包是编号偏移名: 两套都查
                        if mode == "refill" and cat in FULL_COLLECT and name != raw_name:
                            alt = pre2 + f"{int(stem) + len(imgs):02d}.{ext2}"
                    if mode == "dry":
                        log(f"  (dry) 将下载 {pre2}{name}")
                        continue
                    data = drive_download(fid)
                    if data is None:
                        log(f"  下载失败 {pre2}{name}")
                        fail += 1
                        continue
                    if cat in FULL_COLLECT:
                        add_full(data, cat, pre2 + name, alt_base=alt)
                    else:
                        handle_bytes(data, cat, pre2 + name)
            elif v["kind"] == "file":
                if mode == "dry":
                    log(f"  (dry) 将下载 Drive 单文件 {v['id']}")
                    continue
                data = drive_download(v["id"])
                if data is None:
                    log("  Drive 单文件下载失败")
                    fail += 1
                    continue
                if cat in FULL_COLLECT:
                    add_full(data, cat, prefix + "单文件")
                else:
                    handle_bytes(data, cat, prefix + "单文件")
            else:
                log(f"  短链未解析到 Drive: {link} -> {v.get('kind')}")
                fail += 1
        # 2) post inline images (refill 不动帖子图——只补网盘包)
        if mode == "refill":
            continue
        n = 0
        for u in imgs:
            n += 1
            extm = re.search(r"\.(jpe?g|png|webp|gif)$", u)
            ext = extm.group(1).replace("jpeg", "jpg") if extm else "jpg"
            base = f"{prefix}{n:02d}.{ext}"
            if mode == "dry":
                log(f"  (dry) 将下载帖子图 {base}")
                continue
            try:
                r = S.get(u, timeout=120)
                if r.status_code == 200 and r.content[:4] not in (b"<!DO", b"<htm", b"<svg"):
                    handle_bytes(r.content, cat, base)
                else:
                    log(f"  帖子图下载异常 {base}")
                    fail += 1
            except Exception as e:
                log(f"  帖子图下载失败 {base}: {e}")
                fail += 1
        time.sleep(0.3)

    if idx is not None:
        idx.save()
        asc.save()

    if resolved_dirty:
        json.dump(resolved, open(RESOLVED, "w", encoding="utf-8"), ensure_ascii=False, indent=1)

    log(json.dumps({"mode": mode, "new": new, "exists_skip": exists_skip,
                    "dup": dup, "fail": fail,
                    "skipped": [f"{p['iInfoId']} {p.get('sTitle', '').strip()}" for p in skipped]},
                   ensure_ascii=False))

    if mode == "refill":
        if fail:
            log(f"refill 存在 {fail} 个失败。")
            logf.close()
            sys.exit(2)
        log("refill 完成（不动帖子图、不升级状态）。")
        logf.close()
        return

    if mode != "download":
        log("dry 模式结束，未下载。")
        logf.close()
        return
    if fail:
        log(f"存在 {fail} 个失败，不升级状态（下次运行重试）。")
        logf.close()
        sys.exit(2)

    # promote: merge fetched ids into all_posts.json, state -> .done
    old = json.load(open(ALL_POSTS, encoding="utf-8"))
    have = {q["iInfoId"] for q in old}
    add = [p for p in posts if p["iInfoId"] not in have]
    old.extend(add)
    json.dump(old, open(ALL_POSTS, "w", encoding="utf-8"), ensure_ascii=False)
    os.replace(src, DONE)
    log(f"intl 状态已升级 (+{len(add)} 帖入 all_posts.json，{os.path.basename(src)} -> done)")
    logf.close()


if __name__ == "__main__":
    main()
