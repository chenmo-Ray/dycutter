"""ai/track.py —— 「这一期的音轨从哪来」

为什么单独一个文件：
  三种形态的分界不在「有没有视频文件」，而在「声音从哪来」：
    ① 人像口播视频 → 声音就在视频里
    ② 只有音频     → 用户上传/挂载的音频就是音轨，画面全靠排版
    ③ 只有文案     → 没有声音，必须先 TTS 合成
  以前渲染只看「cut_proxy.mp4 存不存在」，于是：
    · 用户明明传了音频，渲染照样出无声片（音频躺在 assets/ 里没人用）
    · 没有视频时直接报错，压根跑不到「用音频」那一步
  所以把「找音轨」这件事独立出来，让渲染和界面都调同一个判断，不许各猜一套。

优先级（明确、可解释，不做隐式魔法）：
  1. 任务里显式指定的 voice 字段（最高，用户说了算）
  2. assets/ 或 voice/ 下的音频文件，按「名字像主音轨」的排前面
  3. voice/voiceover.mp3（TTS 生成好的整条配音）
  4. 都没有 → 返回 none，由调用方决定是报错还是走 TTS
"""

import os

AUDIO_EXT = (".mp3", ".m4a", ".wav", ".aac", ".flac", ".ogg", ".opus")

# 名字里带这些词的更可能是「人声主音轨」而不是音效
_MAIN_HINTS = ("voice", "vocal", "narration", "配音", "人声", "口播", "录音", "audio", "main")
# 名字里带这些词的是音效/BGM，当主音轨会闹笑话
_SFX_HINTS = ("bgm", "music", "背景音乐", "音效", "sfx", "click", "whoosh")


def _score(name: str) -> int:
    n = name.lower()
    s = 0
    if any(h in n for h in _MAIN_HINTS):
        s += 10
    if any(h in n for h in _SFX_HINTS):
        s -= 20
    return s


def find_audio(project: str):
    """在任务目录里找可当音轨的音频。返回 (绝对路径, 来源说明) 或 (None, 原因)。"""
    if not project or not os.path.isdir(project):
        return None, "没有任务目录"

    cands = []
    for sub in ("assets", "voice"):
        d = os.path.join(project, sub)
        if not os.path.isdir(d):
            continue
        for f in os.listdir(d):
            if os.path.splitext(f)[1].lower() in AUDIO_EXT:
                p = os.path.join(d, f)
                # TTS 的逐段小文件不是整条音轨，别误选（seg_001.mp3 这种）
                if sub == "voice" and os.path.basename(f).startswith("seg_"):
                    continue
                cands.append((_score(f), sub, p, f))

    if not cands:
        return None, "任务里没有音频文件（assets/ 和 voice/ 都空）"

    cands.sort(key=lambda x: (-x[0], x[1] != "voice", x[3]))
    _, sub, p, f = cands[0]
    kind = "TTS 配音" if sub == "voice" or f == "voiceover.mp3" else "用户音频"
    return p, f"{kind}：{sub}/{f}"


def resolve(project: str, job_voice: str = None):
    """统一入口：返回 (音轨路径 or None, 说明, 形态标记)。

    形态标记给界面和自检用：person / audio / tts
    """
    if not project or not os.path.isdir(project):
        return None, "没有任务目录", "none"

    # ① 任务里显式指定的
    tj = os.path.join(project, "task.json")
    explicit = job_voice
    if not explicit and os.path.exists(tj):
        try:
            import json
            m = json.load(open(tj, encoding="utf-8"))
            explicit = (m.get("voice") or "").strip()
        except Exception:
            explicit = ""

    if explicit:
        if explicit in ("tts",):
            p, why = find_audio(project)
            return p, "已设为 TTS 配音 → " + (why if p else "还没合成，需要先跑配音"), "tts"
        if explicit in ("user",):
            p, why = find_audio(project)
            if p:
                return p, why, "audio"
            return None, "已设为用户音频，但任务里找不到音频文件", "audio"
        # 当成相对/绝对路径
        cand = explicit if os.path.isabs(explicit) else os.path.join(project, explicit)
        if os.path.exists(cand):
            return cand, "显式指定：" + explicit, "audio"
        p, why = find_audio(project)
        return p, f"指定的 {explicit} 不存在，改用 {why}", ("audio" if p else "none")

    # ② 没指定：有视频就用视频音轨，没视频就找音频
    proxy = os.path.join(project, "cut_proxy.mp4")
    if os.path.exists(proxy):
        return None, "有人像视频，音轨取视频里的", "person"

    p, why = find_audio(project)
    if p:
        # voice/ 下的是我们自己合成的 → 仍然是形态③，只是音轨已就绪。
        # 标成形态② 会误导用户以为「这是你上传的音频」，两者处置完全不同
        # （③ 可以重配、可以改音色；② 的音频是用户的，不能动）。
        kind = "tts" if os.path.dirname(p).endswith("voice") else "audio"
        return p, why + "（没有视频，自动当音轨）", kind
    return None, "既没有视频也没有音频 —— 只能先跑 TTS 配音", "tts"


def has_person(project: str) -> bool:
    """这一期有没有真人画面。渲染按它决定要不要人像层。"""
    if not project or not os.path.isdir(project):
        return False
    if not os.path.exists(os.path.join(project, "cut_proxy.mp4")):
        return False
    # 有视频但全是无人物的纯画面段？以 cut.json 里的 has_person 为准
    cj = os.path.join(project, "cut.json")
    if os.path.exists(cj):
        try:
            import json
            c = json.load(open(cj, encoding="utf-8"))
            segs = c.get("segments") or []
            if segs and all(s.get("has_person") is False for s in segs):
                return False
        except Exception:
            pass
    return True
