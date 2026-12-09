# -*- coding: utf-8 -*-
"""56 艾莲·乔单项目重烘焙（v43 规则，2026-11-16 用户指令）。

背景：用户 2026-11-16 重标 wiki「艾莲·乔 (1)」（56 号同源画 corr=1.000）。
质心偏差虽 <0.4%，但用户确认蒙版形状随新描线变化，56 需按新标注重烘上屏。
流程 = fix_v43_all 标准项目路径：
kill_we() -> bake_standard("56", PAIRS_AUTO["56"])（现读 zzz-iris-annot 新 JSON）
         -> write_configs()（三处同步+播放列表恢复） -> verify_restart()
其余 54 个标准项目标注未变，勿重烘；26 扳机闭眼永久跳过。
"""
import fix_v43_all as f


def main():
    print("kill_we ->", f.kill_we())
    ok = False
    try:
        r = f.bake_standard("56", f.PAIRS_AUTO["56"])
        print("bake_56 ->", r)
        ok = True
    except Exception as e:
        print("56 失败: %r" % e)
    f.write_configs()
    f.verify_restart()
    print("完成 ok=%s" % ok)
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
