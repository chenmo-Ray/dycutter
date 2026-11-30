# -*- coding: utf-8 -*-
"""ai/scenes.py —— 分镜自动切分（PySceneDetect）

干什么：把「均匀抽帧」升级成「先切分镜、每个分镜取代表帧」。
    均匀抽帧的问题：一条 60s 片可能有 20 个分镜，均匀抽 12 帧会漏掉
    短分镜、又在长分镜里重复取样——反拆拿不到「每个分镜用了多少图层、
    什么动作」的分镜级事实。
    切分后：每个分镜一张中点代表帧 + 精确的起止秒，VLM 按「第 N 镜
    （t0-t1s）」逐镜盘点资产，产出直接喂 convert_spec 转零件。

云端优先原则不受影响：切分是纯 CPU 轻量（OpenCV 逐帧读内容熵），
不装任何模型权重，笔记本跑 60s 片约 10-20s。
"""
import os
import subprocess


def _ff():
    return "ffmpeg"


def scene_split(video, threshold=27.0, min_scene_sec=0.8, max_scenes=20):
    """内容切分镜头。返回 [{i, t0, t1, dur}]（秒，float）。

    threshold：ContentDetector 默认 27，对快剪口播片合适；
    min_scene_sec：抖动镜头会把一个分镜切成三块，短于 0.8s 的并进前一块；
    失败返回 []（调用方回落均匀抽帧，不拦主流程）。
    """
    try:
        from scenedetect import detect, ContentDetector
    except Exception:
        return []
    try:
        raw = detect(video, ContentDetector(threshold=threshold))
    except Exception:
        return []
    if not raw:
        return []
    # 合并过短场景
    merged = []
    for start, end in raw:
        t0, t1 = start.get_seconds(), end.get_seconds()
        if merged and t1 - merged[-1]["t0"] < min_scene_sec:
            merged[-1]["t1"] = t1
            continue
        merged.append({"t0": round(t0, 2), "t1": round(t1, 2)})
    if merged and (merged[-1]["t1"] - merged[-1]["t0"]) < min_scene_sec and len(merged) > 1:
        prev = merged[-2]
        prev["t1"] = merged[-1]["t1"]
        merged.pop()
    # 超上限时按时长均匀挑（保留首尾）
    if len(merged) > max_scenes:
        step = len(merged) / max_scenes
        keep = [merged[int(i * step)] for i in range(max_scenes)]
        keep[-1] = merged[-1]
        merged = keep
    for i, m in enumerate(merged, 1):
        m["i"] = i
        m["dur"] = round(m["t1"] - m["t0"], 2)
    return merged


def scene_frames(video, scenes, outdir, width=1280):
    """每个分镜取中点代表帧。返回 (frame_paths, shot_meta)。"""
    os.makedirs(outdir, exist_ok=True)
    frames, meta = [], []
    for s in scenes:
        mid = (s["t0"] + s["t1"]) / 2
        fp = os.path.join(outdir, "s%02d.jpg" % s["i"])
        if not os.path.exists(fp):
            subprocess.run(
                [_ff(), "-v", "error", "-y", "-ss", f"{mid:.2f}", "-i", video,
                 "-frames:v", "1", "-vf", f"scale={width}:-2", "-q:v", "3", fp],
                capture_output=True, timeout=120)
        if os.path.exists(fp):
            frames.append(fp)
            meta.append({"shot": s["i"], "t0": s["t0"], "t1": s["t1"],
                         "dur": s["dur"], "frame": os.path.basename(fp)})
    return frames, meta
