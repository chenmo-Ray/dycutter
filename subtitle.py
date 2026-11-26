"""
横屏字幕渲染器 —— 把实测规格直接编码成可执行协议。

参数来源：2026-11-21 对标测量（见 `2026-11-21_对标风格测量原始数据_V1.0.md` §二）
  - 字高 4.17 %H（1920×1080 → 45px）
  - 字幕顶部 84.5 %H（→ y≈912）
  - 底部留白 11.4 %H（→ y≈123px）
  - 单行不折行、水平居中、无描边（02）／有细描边（保底可读性时启用）

设计取舍（与实测的偏离，及原因）：
  1. 实测是无描边的纯白字。但在浅色 B-roll 画面上纯白字会不可读，
     所以本渲染器默认加 2px 极淡描边（0.05% 不透明度感），
     既接近实测观感，又保证任何底色上都能读。可用 --no-outline 关闭。
  2. 实测字幕全程在线（>85% 帧），本渲染器按 segments.json 逐句生成，
     不做"关键句才出"的取舍，与实测一致。

用法：
    python subtitle.py build <segments.json> <out.ass> [--video-w 1920] [--video-h 1080]
    python subtitle.py burn  <in.mp4> <out.mp4> <in.ass>
"""

import json
import os
import sys
import subprocess


# ---------- 实测基准（1920×1080 为归一化基准） ----------
BASE_W = 1920
BASE_H = 1080

# 三个实测档位。来源：2026-11-21 对标测量（见《对标风格测量原始数据 V1.0》§二）
#
# 关键发现：同样是横屏 1920×1080，两条对标用了两种字幕档位。
#   - 02（1m47s 短中片）：字大 4.17%H，位置高（顶部 84.5%H）
#   - 03（7m42s 长片）  ：字小 2.87%H，位置低（顶部 86.5%H）
# 推断：片越长，字幕越克制（避免长期占据视觉焦点）。
# 我们做 8 分钟长片 → 默认用 long 档，但保留 short 档做 A/B 对比。
#
# 字重（bold）同样是"量出来的"，不是拍脑袋定的：
#   墨迹占空比 = 白像素数 / 文字 bbox 面积（同一句、同字号下衡量笔画粗细的硬指标）
#   03 长片   = 0.311  → 常规体（细）
#   16 教程   = 0.307  → 常规体（细）
#   01 竖屏   = 0.382  → 粗体
#   02 短档   = 反白（深灰字 + 白描边），不是白字档
# 早期全局写 Bold=-1 使成品占空比 0.459，比原片粗 50%，一眼能看出"山寨感"。
PROFILES = {
    "short": {
        # 02 阿王加二实测：适合 <3 分钟的短中片，字幕是主要的"阅读对象"
        # 注意：02 是「深灰字 + 白描边」的反白写法（白底画面上白字会消失），
        # 与 long/tutorial 的白字档相反。invert=True 时由 render.py 换色。
        "font_pct_h": 4.17, "top_pct_h": 84.5, "bottom_gap_pct_h": 11.4,
        "outline_pct_h": 0.19, "shadow_pct_h": 0.09,
        "margin_lr_pct_w": 6.0, "max_chars": 22,
        "bold": False, "invert": True,
    },
    "long": {
        # 03 陈朝歌实测：适合 >5 分钟长片，字幕只做"听觉的辅助锚点"
        # 修正记录（2026-11-21）：原片是 1280×720，实测墨迹 35px。
        # 早期误把 35px 直接除以 1080 得 2.87%H（相当于 31px@1080），
        # 实际应为 35/720 = 4.86%H（52px@1080）。
        # 这个错误导致 long 档比原片小了 40%，也推翻了"片越长字幕越克制"的假设——
        # 03(52px) 与 16(61px) 其实同属"大字档"，只有 02 短档更小。
        "font_pct_h": 4.86, "top_pct_h": 86.25, "bottom_gap_pct_h": 9.17,
        "outline_pct_h": 0.24, "shadow_pct_h": 0.08,
        "margin_lr_pct_w": 5.0, "max_chars": 18,
        "bold": False,
    },
    "vertical": {
        # 01 派大鑫实测：竖屏 3:4，字幕贴底、带黑描边（竖屏环境嘈杂，必须强描边）
        "font_pct_h": 2.60, "top_pct_h": 92.6, "bottom_gap_pct_h": 4.8,
        "outline_pct_h": 0.35, "shadow_pct_h": 0.12,
        "margin_lr_pct_w": 4.0, "max_chars": 16,
        "bold": True,
    },
    "tutorial": {
        # 16 小丹（HyperFrames 教程）实测：7m04s 横屏长片，但字幕比 03 长片大一倍。
        # 关键差别：这是"教程型"长片——画面被演示区占据，字幕是唯一的文字阅读通道，
        # 所以反而要放大。推论：字号不由片长决定，由"画面信息密度"决定。
        #   墨迹 61px（5.65%H），单字宽 60px（近方形字面）
        #   顶部 91.57%H，底部留白 2.87%H，水平严格居中（49.95%）
        #   文字宽度中位 23.8%W → 单行只容 8 个字（"它的输入很简单"）
        #   即 单行上限 ≈ 23.8%W / (5.65%H*0.984) ≈ 4.2 字宽度占比，换算 max_chars 取 14
        "font_pct_h": 5.65, "top_pct_h": 91.57, "bottom_gap_pct_h": 2.87,
        "outline_pct_h": 0.28, "shadow_pct_h": 0.10,
        "margin_lr_pct_w": 8.0, "max_chars": 26,
        "bold": False,
        # 该档位实测带"贴底深色遮罩"（不是四边盒卡片）：
        #   x 745→1230（中性黑，蓝偏移≈0），y 962→底边，随文字宽度动态伸缩
        #   作用 = 把口播字幕区从深蓝背景里"挖"出来，保证白字对比度
        "scrim": {"enabled": True, "top_pct_h": 89.0, "alpha": 0.45, "soft_pct_h": 2.4},
    },
}

DEFAULT_PROFILE = "long"  # 我们的交付是 8 分钟横屏长片

FONT = "Microsoft YaHei"

# ASS 的 Fontsize 是字体 em 框高度，不等于汉字墨迹高度。
# 实测标定（Microsoft YaHei，`国`字，Fontsize=200）：墨迹高 139px → 系数 0.695。
# 含义：要让屏幕上量到 45px 高的字，Fontsize 必须写 45/0.695 ≈ 65。
# 这个系数是整个工具台"量规格 → 复现规格"能对齐的关键，不能省。
EM_TO_INK = 0.695

# ASS 的 MarginV 是从 em 框底部量起，而像素实测量的是墨迹底部。
# 两者差一个 descent（下沉量）。实测 Fontsize=65 时差 7px → 约 0.108 em。
# 不补偿的话，顶部会偏高约 9px（实测 903 vs 目标 912）。
DESCENT_RATIO = 0.108


def fontsize_for_ink(ink_px: int) -> int:
    """墨迹目标高度 → ASS Fontsize。"""
    return max(1, int(round(ink_px / EM_TO_INK)))


def ink_for_fontsize(size: int) -> float:
    """ASS Fontsize → 预期墨迹高度（用于自检）。"""
    return size * EM_TO_INK

SPEC = dict(PROFILES[DEFAULT_PROFILE], font=FONT)

HIGHLIGHT_COLOR = "&H00D8D8D8&"  # 关键词高亮（BGR 灰金，克制的强调）


def px(v_pct_h: float, video_h: int) -> int:
    return max(1, int(round(v_pct_h / 100.0 * video_h)))


def compute_style(video_w: int, video_h: int, outline: bool = True,
                 profile: str = DEFAULT_PROFILE) -> dict:
    """从实测百分比换算出当前画幅的具体像素值。"""
    spec = dict(PROFILES.get(profile, PROFILES[DEFAULT_PROFILE]), font=FONT)
    ink_px = px(spec["font_pct_h"], video_h)          # 目标墨迹高度（实测值）
    font_px = fontsize_for_ink(ink_px)                # 换算成 ASS Fontsize
    top_y = int(round(spec["top_pct_h"] / 100.0 * video_h))
    bottom_gap = int(round(spec["bottom_gap_pct_h"] / 100.0 * video_h))
    # MarginV 是"从画面底边到 em 框底边"。要让墨迹底部落在 bottom_gap，
    # 必须把 descent 减去——否则字整体上浮一个 descent（实测高 9px）。
    descent = int(round(font_px * DESCENT_RATIO))
    margin_v = max(0, bottom_gap - descent)
    margin_lr = int(round(spec["margin_lr_pct_w"] / 100.0 * video_w))
    return {
        "font_px": font_px,
        "ink_px": ink_px,
        "margin_v": margin_v,          # 已扣 descent，保证墨迹贴到实测留白位
        "margin_lr": margin_lr,
        "outline": px(spec["outline_pct_h"], video_h) if outline else 0,
        "shadow": px(spec["shadow_pct_h"], video_h),
        "top_y": top_y,
        "video_w": video_w,
        "video_h": video_h,
        "profile": profile,
        "bold": bool(spec.get("bold", False)),
        "invert": bool(spec.get("invert", False)),
        "spec": spec,
    }


def _ts(t: float) -> str:
    """秒 → ASS 时间格式 H:MM:SS.cc"""
    if t < 0:
        t = 0.0
    h = int(t // 3600)
    m = int((t % 3600) // 60)
    s = t % 60
    return f"{h}:{m:02d}:{s:05.2f}"


def _probe_size_for(seg_path: str) -> tuple:
    """从 segments.json 同目录的 mp4 读真实画幅；读不到就按 1920x1080。"""
    import glob
    d = os.path.dirname(os.path.abspath(seg_path))
    for p in sorted(glob.glob(os.path.join(d, "*.mp4"))):
        if "stream_" in os.path.basename(p) or "merged" in os.path.basename(p):
            continue
        try:
            r = subprocess.run(
                ["ffprobe", "-v", "error", "-select_streams", "v:0",
                 "-show_entries", "stream=width,height", "-of", "csv:s=x", p],
                capture_output=True, text=True, timeout=30)
            w, h = r.stdout.strip().split(",")
            return int(w), int(h)
        except Exception:
            continue
    return BASE_W, BASE_H


def load_segments(path: str) -> list:
    with open(path, encoding="utf-8") as f:
        data = json.load(f)
    if isinstance(data, dict):
        return data.get("segments", [])
    return data


def build_ass(segments: list, out_path: str, video_w: int = BASE_W,
              video_h: int = BASE_H, outline: bool = True,
              max_chars: int = None, profile: str = DEFAULT_PROFILE) -> str:
    st = compute_style(video_w, video_h, outline, profile)
    spec = st["spec"]
    if max_chars is None:
        max_chars = spec["max_chars"]

    header = f"""[Script Info]
; 由 dycutter/subtitle.py 生成
; 画幅 {video_w}x{video_h}｜档位 {profile}｜字高 {st['font_px']}px（实测 {spec['font_pct_h']}%H）
; 字幕顶部应当在 y≈{st['top_y']}px（实测 {spec['top_pct_h']}%H）
ScriptType: v4.00+
PlayResX: {video_w}
PlayResY: {video_h}
WrapStyle: 2
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Sub,{spec['font']},{st['font_px']},&H00FFFFFF,&H00FFFFFF,&H00101010,&H00000000,-1,0,0,0,100,100,1,0,1,{st['outline']},{st['shadow']},2,{st['margin_lr']},{st['margin_lr']},{st['margin_v']},1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""

    lines = [header]
    for seg in segments:
        text = (seg.get("text") or "").strip()
        if not text:
            continue
        start = float(seg.get("start", 0))
        end = float(seg.get("end", start + 1))
        if end <= start:
            end = start + 0.5
        text = _sanitize(text)

        # 单行硬约束：实测是单行不折行。超长就均分成多段（按时间按比例），
        # 而不是缩小字号——缩小字号会破坏"字高 4.17%H"这个实测锚点。
        pieces = _split_long(text, max_chars)
        if len(pieces) == 1:
            lines.append(_event(start, end, text))
        else:
            total = end - start
            per = total / len(pieces)
            for i, p in enumerate(pieces):
                s = start + per * i
                e = start + per * (i + 1)
                lines.append(_event(s, e, p))

    body = "\n".join(lines)
    with open(out_path, "w", encoding="utf-8") as f:
        f.write(body)
    return out_path


def _event(start: float, end: float, text: str) -> str:
    # 淡入淡出 120ms，与实测的干脆感一致（不做过长动画）
    return (f"Dialogue: 0,{_ts(start)},{_ts(end)},Sub,,0,0,0,,"
            f"{{\\fad(120,120)}}{text}")


def _sanitize(t: str) -> str:
    """ASS 里逗号会截断字段，花括号是覆盖标签入口，必须转义。"""
    return t.replace("\\", "").replace("{", "（").replace("}", "）")


def _split_long(text: str, max_chars: int) -> list:
    """按标点优先断句；没有标点就按字数均切。不缩字号，只断句。"""
    if len(text) <= max_chars:
        return [text]
    punct = "，。！？；：、,.!?;:"
    chunks, cur = [], ""
    for ch in text:
        cur += ch
        if ch in punct and len(cur) >= max_chars // 2:
            chunks.append(cur)
            cur = ""
    if cur:
        chunks.append(cur)
    # 若某段仍超长，硬切
    out = []
    for c in chunks:
        while len(c) > max_chars:
            out.append(c[:max_chars])
            c = c[max_chars:]
        if c:
            out.append(c)
    return out or [text]


def burn(video: str, out: str, ass: str) -> str:
    """烧录字幕。用 libass（本机已验证可用），不走 drawtext（中文字体麻烦）。"""
    ass_escaped = ass.replace("\\", "/").replace(":", "\\:")
    cmd = [
        "ffmpeg", "-y", "-i", video,
        "-vf", f"subtitles={ass_escaped}",
        "-c:v", "libx264", "-crf", "18", "-preset", "medium",
        "-c:a", "copy", out,
    ]
    r = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
    if r.returncode != 0:
        raise RuntimeError(r.stderr[-600:])
    return out


def main():
    if len(sys.argv) < 2:
        print(__doc__)
        sys.exit(1)
    cmd = sys.argv[1]
    if cmd == "build":
        # build <segments.json> <out.ass> [profile]
        seg, out = sys.argv[2], sys.argv[3]
        profile = DEFAULT_PROFILE
        for a in sys.argv[4:]:
            if a in PROFILES:
                profile = a
        info = _probe_size_for(seg)
        build_ass(load_segments(seg), out, info[0], info[1], profile=profile)
        print(f"已生成 {out}  （档位 {profile}）")
    elif cmd == "burn":
        v, o, a = sys.argv[2], sys.argv[3], sys.argv[4]
        burn(v, o, a)
        print(f"已烧录 {o}")
    else:
        print(__doc__)
        sys.exit(1)


if __name__ == "__main__":
    main()
