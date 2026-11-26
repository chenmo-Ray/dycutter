"""
dycutter 主入口 —— 把采集 / 蒸馏 / 装配 / 渲染串成一条命令。

子命令：
    python dycut.py capture   <链接清单.txt> <样本根目录>      # 批量采集
    python dycut.py analyze   <样本根目录>                     # 批量蒸馏结构
    python dycut.py plan      <片长秒>                         # 推荐骨架
    python dycut.py scaffold  <骨架T#> <总时长> <out.json>      # 生成可填槽稿
    python dycut.py audit     <timeline.json>                  # 校验填槽结果
    python dycut.py render    <segments.json> <out.ass> [档位]  # 生成字幕
    python dycut.py burn      <in.mp4> <out.mp4> <in.ass>      # 烧录字幕
    python dycut.py shoot     <timeline.json> <out.mp4> [选项]  # 出片

设计原则：
  - 每一步都可单独执行，失败不连坐
  - 每步产出写进磁盘，下一步只读磁盘，不依赖内存状态
  - 任何一个样本失败，不影响其他样本（批量用循环，不用事务）

一条完整链路：
  capture → analyze → plan → scaffold → 填 text → audit → shoot
"""

import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, "capture"))

# 包内 ffmpeg 优先（bin/ 插 PATH 最前），命令行单跑也能命中包内版本
try:
    import ffbin
    ffbin.ensure_path()
except Exception:                                  # noqa: BLE001
    pass


def cmd_capture(args):
    import capture as C
    if len(args) < 2:
        print("用法: dycut.py capture <链接清单.txt> <样本根目录>")
        return 1
    res = C.capture_batch(args[0], args[1])
    ok = sum(1 for r in res if r.get("ok"))
    print(f"\n采集完成：{ok}/{len(res)} 成功")
    return 0


def cmd_analyze(args):
    import structure as S
    if not args:
        print("用法: dycut.py analyze <样本根目录>")
        return 1
    root = args[0]
    dirs = [os.path.join(root, d) for d in sorted(os.listdir(root))
            if os.path.isdir(os.path.join(root, d)) and d[:1].isdigit()]
    ok, fail = [], []
    for d in dirs:
        try:
            r = S.analyze(d)
            with open(os.path.join(d, "structure.json"), "w", encoding="utf-8") as f:
                json.dump(r, f, ensure_ascii=False, indent=1)
            ok.append((os.path.basename(d), r["duration_s"], len(r["beats"])))
        except Exception as e:
            fail.append((os.path.basename(d), repr(e)[:100]))
    print(f"\n蒸馏完成：{len(ok)} 成功 / {len(fail)} 失败")
    for n, dur, nb in ok:
        print(f"  ✓ {n:34s} {dur:7.1f}s  {nb} beats")
    for n, e in fail:
        print(f"  ✗ {n:34s} {e}")
    return 0


def cmd_render(args):
    import subtitle as SB
    if len(args) < 2:
        print("用法: dycut.py render <segments.json> <out.ass> [short|long|vertical]")
        return 1
    seg, out = args[0], args[1]
    profile = args[2] if len(args) > 2 else SB.DEFAULT_PROFILE
    w, h = SB._probe_size_for(seg)
    SB.build_ass(SB.load_segments(seg), out, w, h, profile=profile)
    print(f"已生成 {out}（{w}x{h}，档位 {profile}）")
    return 0


def cmd_burn(args):
    import subtitle as SB
    if len(args) < 3:
        print("用法: dycut.py burn <in.mp4> <out.mp4> <in.ass>")
        return 1
    SB.burn(args[0], args[1], args[2])
    print(f"已烧录 {args[1]}")
    return 0


def cmd_plan(args):
    import skeleton as SK
    if not args:
        print("用法: dycut.py plan <片长秒>")
        return 1
    dur = float(args[0])
    cands = SK.recommend(dur)
    print(f"片长 {dur:.0f}s → 推荐骨架\n")
    for c in cands:
        mark = "★" if c["fit"] == "匹配" else " "
        print(f" {mark} {c['id']} {c['name']:12s} "
              f"适用 {c['range_s'][0]}–{c['range_s'][1]}s  "
              f"语速 {c['cpm'][0]}–{c['cpm'][1]} 字/分")
        print(f"      依据：{c['basis']}")
    if not cands:
        print("  无匹配骨架。建议片长调整到 60–500s。")
    return 0


def cmd_scaffold(args):
    import skeleton as SK
    if len(args) < 3:
        print("用法: dycut.py scaffold <骨架T#> <总时长秒> <out.json> [--title X]")
        return 1
    tid, dur, out = args[0], float(args[1]), args[2]
    title = None
    if "--title" in args:
        title = args[args.index("--title") + 1]
    doc = SK.scaffold(tid, dur, out, title)
    print(f"已生成 {out}（骨架 {tid} {doc['skeleton_name']}）")
    print(f"字幕档位 {doc['profile']}，共 {len(doc['scenes'])} 个槽\n")
    for sc in doc["scenes"]:
        b = sc["budget_chars"]
        print(f"  {sc['slot']:12s} {sc['start']:6.1f}-{sc['end']:6.1f}s "
              f"({sc['dur_s']:5.1f}s)  预算 {b[0]}–{b[1]} 字")
        print(f"      提示：{sc['hint']}")
    print("\n下一步：填每个槽的 text，然后 dycut.py audit 校验。")
    return 0


def cmd_audit(args):
    import skeleton as SK
    if not args:
        print("用法: dycut.py audit <timeline.json>")
        return 1
    info = SK.audit(args[0])
    print(json.dumps(info, ensure_ascii=False, indent=1))
    return 0 if info["pass"] else 1


def cmd_shoot(args):
    import render as R
    if len(args) < 2:
        print("用法: dycut.py shoot <timeline.json> <out.mp4> [--voice X] [--bgm X] "
              "[--profile X] [--preview] [--no-sub] [--keep]")
        return 1
    tl, out = args[0], args[1]
    kw = {}
    rest = args[2:]
    i = 0
    while i < len(rest):
        a = rest[i]
        if a in ("--voice", "--bgm", "--profile"):
            kw[a.lstrip("-")] = rest[i + 1]; i += 2
        elif a in ("--preview", "--no-sub", "--keep"):
            kw[a.lstrip("-").replace("-", "_")] = True; i += 1
        else:
            i += 1
    res = R.render(tl, out, kw.get("voice"), kw.get("bgm"),
                   kw.get("profile"), kw.get("keep", False),
                   kw.get("preview", False), kw.get("no_sub", False))
    print(json.dumps(res, ensure_ascii=False, indent=1) if isinstance(res, dict)
          else f"已出片 {out}")
    return 0


CMDS = {
    "capture": cmd_capture,
    "analyze": cmd_analyze,
    "plan": cmd_plan,
    "scaffold": cmd_scaffold,
    "audit": cmd_audit,
    "render": cmd_render,
    "burn": cmd_burn,
    "shoot": cmd_shoot,
}


def main():
    if len(sys.argv) < 2 or sys.argv[1] not in CMDS:
        print(__doc__)
        print("可用子命令：", ", ".join(CMDS))
        return 1
    return CMDS[sys.argv[1]](sys.argv[2:])


if __name__ == "__main__":
    sys.exit(main())
