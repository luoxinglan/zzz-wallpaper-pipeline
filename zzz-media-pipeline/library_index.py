# -*- coding: utf-8 -*-
"""库级判重索引 (2026-12-09 重构, 用户裁定"要建").

背景: 各管线原来只看"落点文件夹/目标路径"判重——11-29 把 intl 落点迁到
国际服壁纸\\ 后判重基座变成空文件夹, 跨管线重复自然堆积。现在统一:

  - LibraryIndex: md5 全库增量索引, (size, mtime_ns) 变了才重哈希, 缓存
    state\\library_index*.json。查 find_md5(h) -> 库内已有路径 or None。
  - AHashScope: 分区感知哈希缓存 (解码贵, 惰性按分区建, hamming<=6)。
    查 dup_of(data=bytes|path=path) -> 疑似重复路径 or None。

分区范围 (2026-12-09 用户裁定政策):
  - 新闻海报为败方: 与 收录/主线剧情/联动 重复或新闻海报内已有 -> 不收。
  - intl 判重范围 = intl 语料 (国际服壁纸 + 主题壁纸); wiki 镜像与 intl 包
    并存不互判是 2026-11-24 用户裁定, 保持不变。
  - merge_staging 判重范围 = 收录 + 表情包。
所有删除仍一律走回收站; 本模块只读库 + 自管理缓存, 绝不删改库文件。
"""
import hashlib
import io
import json
import os
import time

from PIL import Image

PIPE = os.path.dirname(os.path.abspath(__file__))
STATE = os.path.join(PIPE, "state")

IMG_EXT = (".png", ".jpg", ".jpeg", ".webp")


def md5f(path, chunk=1 << 20):
    h = hashlib.md5()
    with open(path, "rb") as f:
        for b in iter(lambda: f.read(chunk), b""):
            h.update(b)
    return h.hexdigest()


def md5b(data):
    return hashlib.md5(data).hexdigest()


def ahash_img(im, size=8):
    g = im.convert("L").resize((size, size), Image.LANCZOS)
    px = list(g.getdata())
    avg = sum(px) / len(px)
    return "".join("1" if p > avg else "0" for p in px)


def ahash_file(path):
    try:
        return ahash_img(Image.open(path))
    except Exception:
        return None


def ahash_bytes(data):
    try:
        return ahash_img(Image.open(io.BytesIO(data)))
    except Exception:
        return None


def hamming(a, b):
    return sum(x != y for x, y in zip(a, b))


def _save_json(path, obj):
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False)
    os.replace(tmp, path)


class LibraryIndex:
    """md5 index over roots; incremental via (size, mtime_ns)."""

    def __init__(self, roots, cache_name="library_index.json"):
        self.roots = roots
        self.cache_path = os.path.join(STATE, cache_name)
        self.meta = {}      # path -> [size, mtime_ns, md5]
        self.by_md5 = {}    # md5 -> [path, ...]
        if os.path.exists(self.cache_path):
            try:
                with open(self.cache_path, encoding="utf-8") as f:
                    self.meta = json.load(f)
            except Exception:
                self.meta = {}
        self._reindex()

    def _reindex(self):
        self.by_md5 = {}
        for p, rec in self.meta.items():
            self.by_md5.setdefault(rec[2], []).append(p)

    def refresh(self):
        """Walk roots, hash new/changed files, prune vanished. Returns (n_hashed, n_pruned, seconds)."""
        t0 = time.time()
        n_hash = 0
        live = set()
        for root in self.roots:
            if not os.path.isdir(root):
                continue
            for dp, _dns, fns in os.walk(root):
                for fn in fns:
                    p = os.path.join(dp, fn)
                    try:
                        st = os.stat(p)
                    except OSError:
                        continue
                    live.add(p)
                    rec = self.meta.get(p)
                    if rec and rec[0] == st.st_size and rec[1] == st.st_mtime_ns:
                        continue
                    h = md5f(p)
                    n_hash += 1
                    self.meta[p] = [st.st_size, st.st_mtime_ns, h]
        gone = set(self.meta) - live
        for p in gone:
            del self.meta[p]
        if n_hash or gone:
            self._reindex()
            _save_json(self.cache_path, self.meta)
        return n_hash, len(gone), time.time() - t0

    def find_md5(self, h):
        hits = self.by_md5.get(h) or []
        return hits[0] if hits else None

    def add_file(self, path):
        """Fold a freshly written file into the index (call save() at the end)."""
        try:
            st = os.stat(path)
        except OSError:
            return
        h = md5f(path)
        self.meta[path] = [st.st_size, st.st_mtime_ns, h]
        self.by_md5.setdefault(h, []).append(path)

    def save(self):
        _save_json(self.cache_path, self.meta)


class AHashScope:
    """Perceptual-dup cache for a set of folders; lazy build, hamming<=max."""

    def __init__(self, tag, roots):
        self.tag = tag
        self.roots = roots
        self.cache_path = os.path.join(STATE, f"ahash_{tag}.json")
        self.h = {}   # path -> ahash str
        if os.path.exists(self.cache_path):
            try:
                with open(self.cache_path, encoding="utf-8") as f:
                    self.h = json.load(f)
            except Exception:
                self.h = {}

    def ensure(self, build=True):
        """Index uncached image files. build=False only uses existing cache
        (cheap; for dry runs). Returns number newly hashed."""
        live = set()
        n = 0
        for root in self.roots:
            if not os.path.isdir(root):
                continue
            for dp, _dns, fns in os.walk(root):
                for fn in fns:
                    p = os.path.join(dp, fn)
                    if not fn.lower().endswith(IMG_EXT):
                        continue
                    live.add(p)
                    if p in self.h:
                        continue
                    if not build:
                        continue
                    v = ahash_file(p)
                    if v:
                        self.h[p] = v
                        n += 1
        gone = set(self.h) - live
        for p in gone:
            del self.h[p]
        if n or gone:
            self.save()
        return n

    def dup_of(self, data=None, path=None, max_ham=6):
        h = ahash_bytes(data) if data is not None else ahash_file(path)
        if not h:
            return None
        for p, v in self.h.items():
            if hamming(h, v) <= max_ham:
                return p
        return None

    def note_add(self, path):
        v = ahash_file(path)
        if v:
            self.h[path] = v

    def save(self):
        _save_json(self.cache_path, self.h)
