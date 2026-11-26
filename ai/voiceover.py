"""ai/voiceover.py —— 形态③「只有文案」的配音链路

用户的第三种形态（2026-11-23 原话）：
  「用户不提供任何音视频素材，只有 AI 生成人工修改后的脚本文案，
   落剪不仅要剪辑排版动效等，还需要给视频配音」

这条链路的顺序必须是「先配音、再定时间轴」，不能反过来：
  配音的时长是**物理事实**（这段话说出来就是 7.3 秒），
  而 cut.json 里的 cut_in/cut_out 是排出来的数字。
  先排时间轴再配音 → 配音念不完或念完还剩一大截空白，字幕和声音永远对不上。
  所以这里先逐段合成，拿到每段真实时长，再回写 cut.json 的段落时间。

产出：
  voice/seg_<i>.mp3    逐段配音（方便单段重做，不用整条重合成）
  voice/voiceover.mp3  整条音轨（按段顺序拼接，给 render 的 --voice 用）
  voice/meta.json      每段时长 + 总计，供编排和自检读
"""

import json
import os
import subprocess

from ai import tts as T


def _dur(path: str) -> float:
    r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration",
                        "-of", "csv=p=0", path], capture_output=True, text=True)
    try:
        return float(r.stdout.strip())
    except Exception:
        return 0.0


# 段间呼吸停顿。和时间轴里垫的 tail 必须**是同一个数**，
# 否则音频和画面又会对不上（改一处就要改两处，这里只留一个常量）。
GAP_SEC = 0.25


def _make_silence(out_dir: str, dur: float) -> str:
    """生成一段静音 mp3，用来补段落之间的呼吸停顿。生成一次复用。"""
    p = os.path.join(out_dir, f"_sil_{int(dur * 1000)}ms.mp3")
    if os.path.exists(p) and abs(_dur(p) - dur) < 0.06:
        return p
    r = subprocess.run(
        ["ffmpeg", "-v", "error", "-y", "-f", "lavfi",
         "-i", f"anullsrc=r=24000:cl=mono", "-t", f"{dur:.3f}",
         "-c:a", "libmp3lame", "-b:a", "128k", p],
        capture_output=True, text=True)
    if r.returncode != 0:
        return ""          # 生成失败就退回不垫静音，不至于整条链路挂掉
    return p


def build(project: str, segs: list, voice: str = "", speed: float = 1.0,
          emit=None) -> dict:
    """逐段合成配音，并把真实时长写回 cut.json。

    segs：cut.json 的 segments 列表（每段要有 i / text）
    voice：音色 id，空则用默认
    speed：语速倍率（0.5~2.0）

    返回 {ok, total, segs:[{i,dur}], audio, chars}
    """
    emit = emit or (lambda k, d=None: None)
    out_dir = os.path.join(project, "voice")
    os.makedirs(out_dir, exist_ok=True)

    emit("step", {"step": "tts", "state": "run", "info": f"{len(segs)} 段台词"})

    results, part_files, chars = [], [], 0
    for s in segs:
        text = (s.get("text") or "").strip()
        i = s.get("i", len(results) + 1)
        if not text:
            emit("step", {"step": "tts", "state": "warn",
                          "info": f"第 {i} 段没有台词，跳过"})
            continue
        p = os.path.join(out_dir, f"seg_{int(i):03d}.mp3")
        # 已合成过且文本没变就复用 —— 改一段不该让全片重配音（按字计费，很费钱）
        stamp = os.path.join(out_dir, f"seg_{int(i):03d}.txt")
        old = open(stamp, encoding="utf-8").read().strip() if os.path.exists(stamp) else ""
        if os.path.exists(p) and old == text:
            d = _dur(p)
        else:
            r = T.synth(text, p, voice=voice, speed=speed)
            with open(stamp, "w", encoding="utf-8") as f:
                f.write(text)
            d = _dur(p)
            chars += r.get("chars", 0)
        if d <= 0:
            raise T.TTSError(f"第 {i} 段配音时长读不出来：{p}")
        results.append({"i": i, "dur": round(d, 3), "text": text[:40]})
        part_files.append(p)
        emit("progress", {"step": "tts", "done": len(results), "total": len(segs),
                          "line": f"第 {i} 段 {d:.2f}s"})

    if not part_files:
        raise T.TTSError("没有任何可配音的段落")

    # 整条音轨：按段落顺序拼，**段间插入静音对齐呼吸停顿**
    #
    # ★ 为什么必须插静音（实测踩过）：
    #   时间轴里每段末尾垫了 0.25s 呼吸，但纯拼接的音频没有这段静音，
    #   结果音轨比视频短 0.75s，mux 时 -shortest 直接把成片截短 ——
    #   12.7 秒的片子硬生生少 0.77 秒，最后一段话被切掉。
    #   正确做法是音频自己带上同样的静音，两边时长天然一致。
    silence = _make_silence(out_dir, GAP_SEC)
    padded = []
    for k, p in enumerate(part_files):
        padded.append(p)
        if k < len(part_files) - 1 and silence:
            padded.append(silence)
    all_audio = os.path.join(out_dir, "voiceover.mp3")
    _concat(padded, all_audio)

    total = sum(r["dur"] for r in results)

    # ── 回写 cut.json 时间轴 ──
    # 段落时长 = 配音时长（垫 0.25s 呼吸，最后一段不垫）
    # 这样字幕、动效、段落切换都跟着真人语速走，不会「话说完了画面还停着」
    cut_path = os.path.join(project, "cut.json")
    cut = json.load(open(cut_path, encoding="utf-8"))
    old_total = float(cut.get("total", 0) or 0)
    t = 0.0
    by_i = {r["i"]: r["dur"] for r in results}
    for k, s in enumerate(cut["segments"]):
        i = s.get("i", k + 1)
        d = by_i.get(i)
        if d is None:
            # 没台词的段落（纯画面段）：保留原时长，别让它塌成 0
            d = max(0.8, float(s.get("cut_out", 0)) - float(s.get("cut_in", 0)))
        tail = GAP_SEC if k < len(cut["segments"]) - 1 else 0.0
        s["cut_in"] = round(t, 3)
        s["cut_out"] = round(t + d + tail, 3)
        t = s["cut_out"]
    cut["total"] = round(t, 3)
    json.dump(cut, open(cut_path, "w", encoding="utf-8"), ensure_ascii=False, indent=1)

    meta = {"audio": all_audio, "total": cut["total"], "old_total": old_total,
            "segs": results, "chars": chars, "voice": voice or T.DEFAULT_VOICE,
            "speed": speed}
    json.dump(meta, open(os.path.join(out_dir, "meta.json"), "w", encoding="utf-8"),
              ensure_ascii=False, indent=1)

    emit("step", {"step": "tts", "state": "done",
                  "info": f"配音 {cut['total']:.1f}s · {len(results)} 段 · "
                          f"约 {chars} 字"})
    return {"ok": True, **meta}


def _concat(parts, out_path):
    listfile = out_path + "._list.txt"
    with open(listfile, "w", encoding="utf-8") as f:
        for p in parts:
            f.write("file '%s'\n" % os.path.abspath(p).replace("\\", "/"))
    r = subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "concat", "-safe", "0",
                        "-i", listfile, "-c", "copy", out_path],
                       capture_output=True, text=True)
    try:
        os.remove(listfile)
    except Exception:
        pass
    if r.returncode != 0:
        raise T.TTSError("配音拼接失败：" + r.stderr[-400:])
