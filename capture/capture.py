"""
抖音样本采集器 —— 把"读链接 -> 拿画面和文案"固化进工具台。

固化来源：2026-11-21 对 6 条对标视频的实跑，修复了上游 skill 的三个真实缺陷：
  1. 选流 bug：纯音频流与视频流评分相同，按出现顺序取到音频 -> 下载成功但没画面
  2. 抖音已把音轨/视频轨拆成两条独立 URL -> 只下视频流会没声音，必须下载两轨后合并
  3. 候选地址抓取存在竞态，首次运行可能只抓到 1 条非 http 地址 -> 需要过滤 + 重试

本模块不重新实现抓取逻辑，而是：
  - 直接复用上游 skill 的 grab / download / transcribe / extract_frames
  - 在外层增加"结果校验"和"结构化清单"，使产物可被下游工具台消费

用法（命令行）：
    python capture.py one  <抖音短链或视频ID>  <输出目录>
    python capture.py batch <链接清单.txt>     <输出根目录>

产物（每个样本目录下）：
    <video_id>.mp4        音画合流后的视频（可抽帧、可转写）
    transcript_plain.txt  纯文本口播稿
    segments.json         词/句级时间戳
    frames/               每秒一帧（用于画面理解与风格测量）
    sample.json           本模块生成的统一索引（下游只读这个）
"""

import json
import os
import sys
import glob
import subprocess
import datetime

SKILL_SCRIPTS = r"C:/Users/Administrator/.workbuddy/skills/douyin-video-transcript/scripts"
sys.path.insert(0, SKILL_SCRIPTS)

import douyin_transcript as D  # noqa: E402

# ---------- 统一的产物索引 ----------


def probe_video(path: str) -> dict:
    """读取视频真实规格。工具台只信这个，不信上游的日志。"""
    try:
        out = subprocess.run(
            ["ffprobe", "-v", "error", "-show_entries",
             "stream=codec_type,codec_name,width,height,r_frame_rate,bit_rate,duration",
             "-of", "json", path],
            capture_output=True, text=True, timeout=60,
        ).stdout
        data = json.loads(out or "{}")
        streams = data.get("streams", [])
        v = next((s for s in streams if s.get("codec_type") == "video"), {})
        a = next((s for s in streams if s.get("codec_type") == "audio"), {})
        fps = v.get("r_frame_rate", "0/1")
        try:
            num, den = fps.split("/")
            fps_f = float(num) / float(den) if float(den) else 0.0
        except Exception:
            fps_f = 0.0
        return {
            "width": int(v.get("width") or 0),
            "height": int(v.get("height") or 0),
            "fps": round(fps_f, 2),
            "duration": round(float(v.get("duration") or a.get("duration") or 0), 2),
            "video_codec": v.get("codec_name"),
            "audio_codec": a.get("codec_name"),
            "has_audio": bool(a),
            "has_video": bool(v),
        }
    except Exception as e:
        return {"error": repr(e)[:200]}


def build_index(sample_dir: str, video_id: str, source_url: str) -> dict:
    """生成下游唯一入口 sample.json。"""
    mp4s = sorted(
        [p for p in glob.glob(os.path.join(sample_dir, "*.mp4"))
         if "stream_" not in os.path.basename(p) and "merged" not in os.path.basename(p)],
    )
    main_mp4 = os.path.join(sample_dir, f"{video_id}.mp4")
    if not os.path.exists(main_mp4) and mp4s:
        main_mp4 = mp4s[0]

    frames = sorted(glob.glob(os.path.join(sample_dir, "frames", "f_*.png")))
    plain = os.path.join(sample_dir, "transcript_plain.txt")
    segs = os.path.join(sample_dir, "segments.json")

    idx = {
        "video_id": video_id,
        "source_url": source_url,
        "captured_at": datetime.datetime.now().isoformat(timespec="seconds"),
        "sample_dir": sample_dir.replace("\\", "/"),
        "video": main_mp4.replace("\\", "/") if os.path.exists(main_mp4) else None,
        "spec": probe_video(main_mp4) if os.path.exists(main_mp4) else None,
        "transcript": plain.replace("\\", "/") if os.path.exists(plain) else None,
        "segments": segs.replace("\\", "/") if os.path.exists(segs) else None,
        "frames": len(frames),
        "frames_dir": os.path.join(sample_dir, "frames").replace("\\", "/") if frames else None,
        "checks": {},
    }

    # 三条硬校验：缺任何一条，下游都不该开工
    spec = idx["spec"] or {}
    idx["checks"]["有画面"] = bool(spec.get("has_video")) and spec.get("width", 0) > 0
    idx["checks"]["有声音"] = bool(spec.get("has_audio"))
    idx["checks"]["有文案"] = os.path.exists(plain) and os.path.getsize(plain) > 50
    idx["checks"]["有帧"] = len(frames) > 0
    idx["ok"] = all(idx["checks"].values())

    with open(os.path.join(sample_dir, "sample.json"), "w", encoding="utf-8") as f:
        json.dump(idx, f, ensure_ascii=False, indent=1)
    return idx


# ---------- 单条 ----------


def capture_one(raw: str, out_dir: str, prompt: str = "", interval: float = 1.0,
                headed: bool = False, onstep=None, want_frames: bool = True,
                want_transcript: bool = True) -> dict:
    """采集一条。onstep(msg, data) 用来把过程吐给界面 —— 下载+转写要 1-3 分钟，
    中间不给反馈，用户会以为卡死了（2026-11-24 用户要求「页面有过程信息」）。

    want_frames=False 时不抽每秒帧：反拆只要十来张，由调用方按全片均分抽即可，
    免得多抽几十张白等。转写稿仍照常产出（文案那路必需）。
    want_transcript=False 时跳过转写：只为反拆画面而来时能省掉最慢的一步。
    """
    def step(msg, **kw):
        if onstep:
            try:
                onstep(msg, kw)
            except Exception:
                pass

    os.makedirs(out_dir, exist_ok=True)
    step("解析链接…")
    video_id = D.resolve_video_id(raw)
    D.log(f"[工具台] video_id = {video_id}")
    step(f"链接解析成功：{video_id}")

    # grab 有竞态，最多重试 3 次直到拿到同时含视频流和音频流的候选
    info = None
    for attempt in range(1, 4):
        step(f"抓取播放地址（第 {attempt}/3 次）…")
        info = D.grab(video_id, out_dir, headed=headed)
        urls = info.get("urls", [])
        vids = [u for u in urls if not D._is_audio_only(u)]
        auds = [u for u in urls if D._is_audio_only(u)]
        D.log(f"[工具台] 抓取第 {attempt} 次：视频流 {len(vids)} 条 / 音频流 {len(auds)} 条")
        step(f"拿到视频流 {len(vids)} 条 / 音频流 {len(auds)} 条")
        if vids and auds:
            break
    else:
        if not any(not D._is_audio_only(u) for u in info.get("urls", [])):
            # 千万别用 D.die()：它内部 sys.exit()，在 server 线程里跑会**把整个工作台关掉**。
            # 这里一律抛异常，由上层转成「失败 + 原因」显示给用户。
            raise RuntimeError("拿不到视频流地址（可能需要在浏览器里登录抖音后重试）")

    step("下载音视频两轨并合流…")
    dest = D.download(info, out_dir)
    try:
        mb = round(os.path.getsize(dest) / 1024 / 1024, 1)
        step(f"视频已就位：{os.path.basename(dest)}（{mb} MB）")
    except Exception:
        step("视频已就位")

    asr = None
    if want_transcript:
        step("拆音轨…")
        D.extract_audio(dest, out_dir)
        step("转写口播（最慢的一步，请稍等）…")
        asr = D.transcribe(dest, out_dir, prompt=prompt)
        try:
            n_char = os.path.getsize(os.path.join(out_dir, "transcript_plain.txt"))
            step(f"转写完成：约 {n_char} 字")
        except Exception:
            step("转写完成")
    else:
        step("跳过转写（这次只要画面）")

    if want_frames:
        step("抽帧…")
        D.extract_frames(dest, out_dir, interval=interval)

    if asr is not None:
        D.write_report(out_dir, info, asr)

    idx = build_index(out_dir, video_id, raw)
    # 没转写时「有文案」不适用，不该拖累 ok
    if not want_transcript:
        (idx.get("checks") or {}).pop("有文案", None)
        idx["ok"] = all((idx.get("checks") or {}).values())
    D.log(f"[工具台] 索引已写入：{os.path.join(out_dir, 'sample.json')}")
    # 硬校验，缺哪项说哪项，别让下游拿到半成品还不知道
    bad = [k for k, v in (idx.get("checks") or {}).items() if not v]
    if bad:
        step("采集完成但缺：" + "、".join(bad))
    else:
        step("采集完成：画面 / 声音 / 文案 / 帧 齐全" if want_transcript
             else "采集完成：画面 / 声音 齐全")
    return idx


# ---------- 批量 ----------


def capture_batch(list_path: str, out_root: str, interval: float = 1.0) -> list:
    os.makedirs(out_root, exist_ok=True)
    lines = []
    with open(list_path, encoding="utf-8") as f:
        for ln in f:
            ln = ln.strip()
            if ln and not ln.startswith("#"):
                lines.append(ln)
    results = []
    for i, raw in enumerate(lines, 1):
        D.log(f"[工具台] ({i}/{len(lines)}) {raw}")
        try:
            vid = D.resolve_video_id(raw)
        except Exception as e:
            D.log(f"  ⚠️ 解析失败：{repr(e)[:120]}")
            results.append({"source_url": raw, "ok": False, "error": "解析失败"})
            continue
        out = os.path.join(out_root, f"{i:02d}_{D.safe_name(vid)}")
        try:
            idx = capture_one(raw, out, interval=interval)
            results.append(idx)
        except Exception as e:
            D.log(f"  ⚠️ 采集失败：{repr(e)[:200]}")
            results.append({"source_url": raw, "ok": False, "error": repr(e)[:200]})

    summary_path = os.path.join(out_root, "batch_index.json")
    with open(summary_path, "w", encoding="utf-8") as f:
        json.dump({"generated_at": datetime.datetime.now().isoformat(timespec="seconds"),
                   "count": len(results), "ok_count": sum(1 for r in results if r.get("ok")),
                   "samples": results}, f, ensure_ascii=False, indent=1)
    D.log(f"[工具台] 批量索引：{summary_path}")
    return results


def main():
    if len(sys.argv) < 2:
        print(__doc__)
        sys.exit(1)
    cmd = sys.argv[1]
    if cmd == "one":
        raw, out = sys.argv[2], sys.argv[3]
        prompt = sys.argv[4] if len(sys.argv) > 4 else ""
        print(json.dumps(capture_one(raw, out, prompt=prompt), ensure_ascii=False, indent=1))
    elif cmd == "batch":
        src, root = sys.argv[2], sys.argv[3]
        print(json.dumps(capture_batch(src, root), ensure_ascii=False, indent=1))
    else:
        print(__doc__)
        sys.exit(1)


if __name__ == "__main__":
    main()
