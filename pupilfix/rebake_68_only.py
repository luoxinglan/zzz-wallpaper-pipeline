# -*- coding: utf-8 -*-
"""68 奥波勒斯小队拼贴单项目重烘焙（v43 规则）。

背景：2026-11-15 晚确认拼贴标注 JSON 里混入 2 个来自「11号」的串入形状（头盔/肩膀上），
v43 全库烘焙（11-14 02:00）用的是 13 形状旧 JSON；串入形状已删（剩 11 真形状），
需按 v43 规则重烘 68 并重启渲染器。54 个标准项目不受影响（其标注未变，勿重烘）。

流程与 fix_v43_all.py 的 all 模式对 68 的部分一致：
kill_we() -> bake_68() -> write_configs() -> verify_restart()
"""
import fix_v43_all as f


def main():
    print("kill_we ->", f.kill_we())
    ok = False
    try:
        r = f.bake_68()
        print("bake_68 ->", r)
        ok = True
    except Exception as e:
        print("68 失败: %r" % e)
    f.write_configs()
    f.verify_restart()
    print("完成 ok=%s" % ok)
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
