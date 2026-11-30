# -*- coding: utf-8 -*-
"""ai/feed.py —— 投喂总入口：一条视频 → 抽帧 → 反拆 → 量测 → 落库 + 挂载

为什么要有这个文件：
    之前反拆、量测、挂载是三个命令，中间还要人手动把 code_*.json 喂给下一步。
    实测最常断在「文件名记错了 / 忘了挂载 / 量的是字幕条目录」——
    全量投喂几十条的时候，这些手工步骤每一条都是一次出错机会。

    所以这里只做一件事：把三段串起来，中间不留手。

    用法：
      python -m ai.feed --video D:/x/y.mp4 --name "深底金格"
      python -m ai.feed --dir  D:/对标片/ --author "田一丁"     # 全量
      python -m ai.feed --video x.mp4 --measure-only            # 不调模型，只量版式

    ★ 只学「视觉」，不学文案。文案提取是另一条路（asr），这里不碰。
"""
import argparse
import glob
import json
import os
import re
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FEED = os.path.join(ROOT, "_feed")


def _log(msg):
    print(msg, flush=True)


def _slug(s, n=32):
    return re.sub(r"[\\/:*?\"<>|\s]+", "_", (s or "clip").strip())[:n] or "clip"


def duration(video):
    r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration",
                        "-of", "default=nw=1:nk=1", video],
                       capture_output=True, text=True)
    try:
        return float((r.stdout or "").strip())
    except Exception:                            # noqa: BLE001
        return 0.0


def extract(video, out_dir, n=12, width=1280):
    """均匀抽帧到 out_dir（jpg，宽 1280）。

    ★ 抽 12 张而不是 3 张：量测靠跨帧投票（蜂窝/字幕带都要「多帧都在」才算结构），
      帧太少噪声帧就当上结构了。12 张 × 200KB 对多模态模型也不贵。
    ★ 缩到 1280：base64 进模型的体积直接砍 2/3，量测全是百分比不受影响，
      只有 hexgrid 的 r 是像素，build() 里会按 1920 折算回去。
    """
    dur = duration(video)
    os.makedirs(out_dir, exist_ok=True)
    for f in glob.glob(os.path.join(out_dir, "*.jpg")):
        os.remove(f)
    if dur <= 0:
        raise SystemExit("读不到时长，抽帧失败：" + video)
    fps = max(0.05, n / dur)
    out = os.path.join(out_dir, "f_%03d.jpg")
    r = subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", video,
                        "-vf", f"fps={fps:.6f},scale={width}:-2",
                        "-q:v", "3", out], capture_output=True, text=True)
    got = sorted(glob.glob(os.path.join(out_dir, "*.jpg")))
    if not got:
        raise SystemExit("抽帧没出图：" + (r.stderr or "")[-400:])
    return got


def _name_of(video):
    """风格名：优先用视频所在目录名（`06_claude_jianji_shenmei` 这种是人起的名），
    目录名没意义（videos/in/sample）时退回文件名。"""
    d = os.path.basename(os.path.dirname(os.path.abspath(video)))
    if d and d.lower() not in ("videos", "video", "in", "sample", "samples",
                               "douyin_samples", "_research", "downloads"):
        return d[:40]
    return os.path.splitext(os.path.basename(video))[0][:40]


def _rel(p):
    return os.path.relpath(p, ROOT).replace(os.sep, "/")


def run_one(video, name="", author="", measure_only=False, limit=12, mount=True,
            quiet=False):
    """一条视频走完全程，返回 (form_path, style_id, n_frames)。"""
    from ai import form_from_reverse as F
    from workbench import store as S

    base = os.path.splitext(os.path.basename(video))[0]
    name = (name or base)[:40]
    work = os.path.join(FEED, _slug(name))
    frames_dir = os.path.join(work, "frames")

    _log(f"[1/4] 抽帧 {video}")
    fr = extract(video, frames_dir, limit)

    rev = {}
    code_md = ""
    if not measure_only:
        from ai import reverse as R
        _log(f"[2/4] 反拆视觉 {len(fr)} 帧（模型，约 1-3 分钟）")
        picked = R._pick_frames(frames_dir, 8)
        rev = R.reverse(picked, name)
        if rev.get("_parse_error"):
            _log("  ⚠ 反拆没返回合法 JSON，跳过组件库，只按量测出 form："
                 + str(rev.get("_raw", ""))[:200])
            rev = {}
        else:
            code_md, code_json, _saved = R.save_components(rev, name, None, picked)
            _log(f"  组件库：{_rel(code_md)}（{len(rev.get('components') or [])} 个手法）")
    else:
        _log("[2/4] 跳过反拆（--measure-only）")

    _log("[3/4] 量测版式（像素几何）")
    form = F.build(rev, frames_dir, name, limit)
    form["_feed"] = {"video": video.replace("\\", "/"), "frames": _rel(frames_dir),
                     "author": author or "", "video_id": base}
    fp = F.save(form)
    _log(f"  form：{_rel(fp)}  bg={form['palette']['bg']} acc={form['palette']['acc']} "
         f"cap_y={form['caption']['y']}% r={form['decor'][0]['r'] if form['decor'] else '-'}")

    _log("[4/4] 落风格库并挂载")
    sid = "st_feed_" + _slug(name, 20)
    it = S.upsert_style(sid, {
        "name": name,
        "desc": form.get("notes") or "投喂产出",
        "source": (("反拆自 " + os.path.basename(video)) if rev else
                   ("量测自 " + os.path.basename(video))),
        "forms": [_rel(fp)],
        "codes": ([_rel(code_md)] if code_md else []),
        "sample_frames": [{"url": "/library-file?rel=" + _rel(f),
                           "label": os.path.basename(f)} for f in fr[:4]],
        "author": author or "",
        "_source": "feed",
    })
    if mount:
        S.mount_if_empty(it["id"])            # 冷启动才挂：不抢用户的选择（2026-11-26 拍板）
        _log(f"  已挂载：{it['name']}（{it['id']}）")
    else:
        _log(f"  已入库（未挂载）：{it['name']}（{it['id']}）")
    return fp, it["id"], len(fr)


def main():
    ap = argparse.ArgumentParser(description="投喂：视频 → 版式（抽帧/反拆/量测/挂载一条龙）")
    ap.add_argument("--video", default="", help="单条视频")
    ap.add_argument("--dir", default="", help="目录：批量投喂里面的 mp4")
    ap.add_argument("--name", default="", help="风格名（默认用文件名）")
    ap.add_argument("--author", default="", help="博主名（同一博主 ≥3 条会归拢，由反拆登记逻辑处理）")
    ap.add_argument("--limit", type=int, default=12, help="抽几张帧（默认 12）")
    ap.add_argument("--measure-only", action="store_true", help="不调模型，只量版式")
    ap.add_argument("--no-mount", action="store_true",
                    help="落库但不挂载（批量默认就不挂，最后挑一套手动挂）")
    a = ap.parse_args()

    videos = []
    if a.video:
        videos = [a.video]
    elif a.dir:
        # 两层：对标样本库是「一视频一目录」，只 glob 一层会一条都扫不到
        pats = ["*.mp4", "*.mov", "*/*.mp4", "*/*.mov"]
        videos = sorted({p for pat in pats
                         for p in glob.glob(os.path.join(a.dir, pat))})
    if not videos:
        raise SystemExit("给 --video 或 --dir")

    ok, fail = [], []
    for i, v in enumerate(videos, 1):
        _log(f"\n===== [{i}/{len(videos)}] {os.path.basename(v)} =====")
        name = a.name if (a.name and len(videos) == 1) else _name_of(v)
        try:
            fp, sid, n = run_one(v, name, a.author, a.measure_only, a.limit,
                                 mount=not (a.no_mount or len(videos) > 1))
            ok.append((v, fp, sid))
        except SystemExit as e:
            _log(f"  ✗ 失败：{e}")
            fail.append((v, str(e)))
        except Exception as e:                   # noqa: BLE001
            _log(f"  ✗ 异常：{type(e).__name__}: {e}")
            fail.append((v, f"{type(e).__name__}: {e}"))

    _log(f"\n===== 汇总：成功 {len(ok)} / 失败 {len(fail)} =====")
    for v, fp, sid in ok:
        _log(f"  ✓ {os.path.basename(v)} → {sid}")
    for v, e in fail:
        _log(f"  ✗ {os.path.basename(v)}：{e[:160]}")


if __name__ == "__main__":
    main()
