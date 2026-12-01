# -*- coding: utf-8 -*-
"""ai/sfx.py —— SFX 自建音效库（S8 立项 2026-12-01）。

为什么自建合成而不是线上搜：
  Freesound 无 API key（方案 5.4 写明"无 API key"）；kick/whoosh 这类基础
  短音效用 numpy 合成质量完全够垫底用，且 CC0 自产零版权、零外部依赖。
  线上检索列为可选后补（他拍板过云端优先，但 key 没有就是没有，如实标注）。

合成口径（工程默认，不逐片调）：
  kick   低频衰减正弦（60Hz 起滑，指数衰减 0.25s）——砸数字/砸条用
  whoosh 带通噪声 + 频率扫升（0.35s，能量先升后降）——色带/卡片抽出
  tick   极短高通噪声脉冲（30ms）——指针到位/轻标记
  pop    频率快滑正弦（80ms，600→150Hz）——气泡/弹出
  ding   双泛音正弦衰减（0.6s，1567Hz+2349Hz）——完成/到账
  swipe  短亮 whoosh（0.18s，高通噪声）——切换/擦过
  thud   更闷更短的 kick（120Hz，0.15s）——落卡/落章

时间纪律：SFX 的**时刻**不由本模块管（编排表编译产物说了算，±0.05s 闸），
本模块只管"类型→声音文件"。
"""
import json
import math
import os
import struct
import wave

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SFX_DIR = os.path.join(ROOT, "sfx")            # 曲库同级：dycutter/sfx/*.wav
SR = 48000


def _synth_kick(d):
    t = np.linspace(0, d, int(SR * d), False)
    f = 60 + 40 * np.exp(-t * 40)            # 60Hz 起滑带一点 click 感
    env = np.exp(-t * 18)
    x = np.sin(2 * np.pi * f * t) * env
    x[:40] += np.linspace(0.6, 0, 40)        # 起音瞬态
    return x


def _synth_thud(d):
    t = np.linspace(0, d, int(SR * d), False)
    env = np.exp(-t * 30)
    return np.sin(2 * np.pi * 120 * t) * env * 0.9


def _synth_whoosh(d):
    n = int(SR * d)
    noise = np.random.default_rng(7).standard_normal(n)
    # 简易带通：差分近似高通 + 滑动平均近似低通，截止随时间扫升
    hp = np.diff(noise, prepend=0.0)
    win = max(8, int(n / 6))
    lp = np.convolve(hp, np.ones(win) / win, mode="same")
    env = np.sin(np.pi * np.linspace(0, 1, n)) ** 1.5   # 先升后降
    return lp * env * 2.2


def _synth_swipe(d):
    n = int(SR * d)
    rng = np.random.default_rng(11)
    noise = rng.standard_normal(n)
    hp = np.diff(noise, prepend=0.0)
    env = np.exp(-np.linspace(0, 6, n))
    env[: n // 5] *= np.linspace(0.2, 1.0, n // 5)      # 起音渐入
    return hp * env * 1.6


def _synth_tick(d):
    n = int(SR * d)
    rng = np.random.default_rng(3)
    x = rng.standard_normal(n)
    x = np.diff(x, prepend=0.0)              # 高通去闷
    return x * np.exp(-np.linspace(0, 9, n)) * 2.0


def _synth_pop(d):
    t = np.linspace(0, d, int(SR * d), False)
    f = 600 * np.exp(-t * 30) + 150
    return np.sin(2 * np.pi * f * t) * np.exp(-t * 45)


def _synth_ding(d):
    t = np.linspace(0, d, int(SR * d), False)
    x = (np.sin(2 * np.pi * 1567 * t) + 0.5 * np.sin(2 * np.pi * 2349 * t))
    return x * np.exp(-t * 6) * 0.8


# 类型 → (时长s, 合成函数名)；编排工只准用清单里的类型
TYPES = {
    "kick":   (0.25, _synth_kick),
    "whoosh": (0.35, _synth_whoosh),
    "tick":   (0.03, _synth_tick),
    "pop":    (0.08, _synth_pop),
    "ding":   (0.60, _synth_ding),
    "swipe":  (0.18, _synth_swipe),
    "thud":   (0.15, _synth_thud),
}


def path_for(kind):
    return os.path.join(SFX_DIR, "%s.wav" % kind)


def ensure_library(force=False):
    """确保音效库在盘上（不存在才合成；force=True 重出）。返回 {type: path}。"""
    os.makedirs(SFX_DIR, exist_ok=True)
    out = {}
    for kind, (dur, fn) in TYPES.items():
        p = path_for(kind)
        if force or not os.path.isfile(p):
            x = fn(dur)
            peak = float(np.max(np.abs(x))) or 1.0
            x = x / peak * 0.92              # 归一化留余量，音量交给混音链管
            pcm = (x * 32767).astype("<i2")
            with wave.open(p, "wb") as w:
                w.setnchannels(1)
                w.setsampwidth(2)
                w.setframerate(SR)
                w.writeframes(pcm.tobytes())
        out[kind] = p
    return out


def match(kind):
    """类型 → wav 路径；类型不合法/文件缺失返回 None（调用方如实标注跳过）。"""
    if kind not in TYPES:
        return None
    p = path_for(kind)
    return p if os.path.isfile(p) else None


def library_manifest():
    """给任务书/看板用的清单：类型+时长+一句话用途。"""
    return {k: {"dur": round(d, 3), "use": _USE[k]} for k, (d, _) in TYPES.items()}


_USE = {
    "kick": "砸数字/砸条的重击补强（BGM 鼓点同刻时不要）",
    "whoosh": "色带/卡片抽出的气流声（垫底 -12dB）",
    "tick": "指针到位/轻标记的极短声",
    "pop": "气泡/卡片弹出的短促声",
    "ding": "完成/到账的铃音（慎用，容易廉价）",
    "swipe": "切换/擦过的亮短声",
    "thud": "落卡/落章的闷击",
}
