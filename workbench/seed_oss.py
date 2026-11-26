# -*- coding: utf-8 -*-
"""
seed_oss.py —— 把已梳理的开源项目注入「开源项目」面板

数据来源：02_工具/2026-11-21_开源代码化剪辑全景清单_V1.0.md
        （GitHub Search API + Contents API 拉 README 原文，非二手文章）

用法：python -m workbench.seed_oss          # 注入（已有同 id 跳过，不覆盖用户改动）
      python -m workbench.seed_oss --force  # 覆盖同名条目

设计原则：
  · 只登记「有用」的，不把 108 条原始数据全灌进来
  · license 标注能不能商用，这是真金白银的事
  · stage 字段标它属于六环里的哪一环，方便按环节挑
"""
import argparse
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from workbench import store as S

# stage: listen=听清 / cut=砍干净 / think=懂内容 / visual=造视觉 / assemble=组装 / check=自检
SEED = [
    # ───────── ① 听清：词级时间戳 ─────────
    dict(id="faster-whisper", name="faster-whisper", repo="SYSTRAN/faster-whisper",
         version="1.2.1", license="MIT", stage="listen",
         note="本机已装、模型已缓存、中文实测跑通。Whisper 的 CTranslate2 加速版，带词级时间戳，零成本。"),
    dict(id="funasr", name="FunASR", repo="modelscope/FunASR",
         version="latest", license="MIT", stage="listen",
         note="中文识别与词级时间戳公认比 Whisper 准，带 VAD/标点/说话人分离。中文口播最优解。"),
    dict(id="sherpa-onnx", name="sherpa-onnx", repo="k2-fsa/sherpa-onnx",
         version="latest", license="Apache-2.0", stage="listen",
         note="纯 ONNX、超轻量 CPU 推理、带 TTS。想把工具做成可分发版本（不依赖 Python 环境）时用它。"),
    dict(id="whisperx", name="whisperX", repo="m-bain/whisperX",
         version="latest", license="BSD-2-Clause", stage="listen",
         note="对齐精度高 + 说话人分离，但要 GPU 才快。有显卡时可作备选。"),

    # ───────── ② 砍干净：去静音口误 ─────────
    dict(id="auto-editor", name="auto-editor", repo="WyattBlue/auto-editor",
         version="latest", license="Unlicense", stage="cut",
         note="按音频响度自动砍静音：auto-editor in.mp4 --margin 0.2s。还支持 --edit motion 砍静止画面。一条命令省掉 80% 手动活，口播第一步就该跑它。"),

    # ───────── ④ 造视觉：渲染与动效 ─────────
    dict(id="hyperframes", name="HyperFrames", repo="heygen-com/hyperframes",
         version="latest", license="Apache-2.0", stage="visual",
         note="HTML+CSS+GSAP → 无头 Chrome 逐帧 seek → ffmpeg。任意网页级动效，可编辑到单帧。内置 check 会报「文字停留过短/3秒无运动/首帧空白」5 类错误。需 Node+Chromium 本机装。"),
    dict(id="revideo", name="Revideo", repo="midrender/revideo",
         version="latest", license="MIT", stage="visual",
         note="Remotion 的 MIT 平替，带无头渲染 API（服务器可无人跑批量）。注意：README 承认用 PostHog 匿名上报渲染次数（可关）。"),
    dict(id="editly", name="editly", repo="mifi/editly",
         version="latest", license="MIT", stage="visual",
         note="最轻量：一个 JSON5 描述 clips/文字/转场/音乐，一条命令出片。支持自定义 Canvas/Fabric.js 覆盖层、GL shader。⚠️ 最后推送 2025-05，停滞 18 个月。"),
    dict(id="video-shotcraft", name="video-shotcraft", repo="Vincentwei1021/video-shotcraft",
         version="latest", license="Apache-2.0", stage="visual",
         note="动效配方库：150 个调好的 motion recipe，让 agent 抓真实页面再排片。偏产品宣传片，非口播。"),
    dict(id="manim", name="Manim", repo="ManimCommunity/manim",
         version="latest", license="MIT", stage="visual",
         note="公式/图表/几何动画最强，B 站知识区标配。只适合数学技术解释，做口播动效太重。"),

    # ───────── ③ 懂内容 / 整片驱动（参考，不直接用） ─────────
    dict(id="video-use", name="video-use", repo="browser-use/video-use",
         version="latest", license="MIT", stage="think",
         note="最接近你要的闭环：转写→打包成 12KB 文本让 LLM 读视频→出 EDL→ffmpeg 逐段渲→抽帧自检。⚠️ 强依赖 ElevenLabs Scribe（付费无 key 不能用）、英文停顿规则、必须挂 Claude Code 壳。"),
    dict(id="openmontage", name="OpenMontage", repo="OpenMontageInc/OpenMontage",
         version="latest", license="AGPL-3.0", stage="think",
         note="❌ 不要碰。12 条生产线含 Talking Head 口播线，但 AGPL：一旦让会员通过网络访问服务就必须开源全部代码，与卖社群直接冲突。"),
    dict(id="hypit", name="hypit", repo="hypit-ai/hypit",
         version="latest", license="Hypit 自定许可", stage="think",
         note="SVML 语言，把爆款视频复刻成可复用 workflow，锚定在词而非秒。⚠️ 非标准 OSI 许可，商用条款要逐条读。"),
    dict(id="fire-red-openstoryline", name="FireRed-OpenStoryline",
         repo="FireRedTeam/FireRed-OpenStoryline", version="latest",
         license="Apache-2.0", stage="think",
         note="对话式剪辑，Style Skills 可归档复用（做过的风格存下来下次直接套）。需自配模型凭证。"),

    # ───────── ⑤ 组装：时间线 → 成片 ─────────
    dict(id="remotion", name="Remotion", repo="remotion-dev/remotion",
         version="latest", license="源码可见·商用需付费", stage="assemble",
         note="⚠️ 生态最大但公司规模超阈值必须买商用许可。做会员制生意必须读条款后再决定。"),
    dict(id="openmotion", name="openmotion", repo="nexu-io/openmotion",
         version="latest", license="Apache-2.0", stage="assemble",
         note="CapCut 替代（GUI+时间线），可编辑 Studio 时间线。是编辑器不是渲染管线。"),

    # ───────── ⑥ 自检 / 辅助 ─────────
    dict(id="subtitleedit", name="SubtitleEdit", repo="SubtitleEdit/subtitleedit",
         version="latest", license="MIT", stage="check",
         note="字幕编辑器（C#），字幕校对兜底用。"),
    dict(id="pyvideotrans", name="pyvideotrans", repo="jianchang512/pyvideotrans",
         version="latest", license="GPL-3.0", stage="check",
         note="⚠️ GPL-3.0 传染性：集成就可能要求整体开源。做多语言版时才看它。"),

    # ───────── 不可用清单（登记在册，防止误用） ─────────
    dict(id="secut", name="SeeCut", repo="YeJe-cpu/SeeCut",
         version="latest", license="NOASSERTION", stage="think",
         note="❌ 许可不明（等于无授权，法律上默认保留所有权利），不能商用。"),
    dict(id="jsoncut", name="jsoncut-skill", repo="jsoncut/jsoncut-skill",
         version="latest", license="NONE", stage="visual",
         note="❌ 许可未声明，不可用。"),
    dict(id="opencut", name="OpenCut", repo="OpenCut-app/OpenCut",
         version="latest", license="MIT", stage="assemble",
         note="CapCut 免费替代，但是 GUI 不是代码化，不能脚本批量。仅作参考。"),
    dict(id="velocut", name="velocut", repo="open-ribbi/velocut",
         version="latest", license="MIT", stage="think",
         note="小型 Agent 剪辑引擎，文档薄。了解即可。"),
]


def main():
    ap = argparse.ArgumentParser(description="把已梳理的开源项目注入开源项目面板")
    ap.add_argument("--force", action="store_true", help="覆盖同名条目（默认跳过已有）")
    a = ap.parse_args()

    existing = S.get_oss() or []
    by_id = {x["id"]: x for x in existing}
    added = skipped = 0

    for item in SEED:
        it = dict(item)
        it.setdefault("status", "not_installed")
        it.setdefault("bundled", False)
        it.setdefault("install_dir", "")
        if it["id"] in by_id and not a.force:
            skipped += 1
            continue
        if it["id"] in by_id:
            by_id[it["id"]].update(it)
        else:
            existing.append(it)
            by_id[it["id"]] = it
        added += 1

    S.save_oss(existing)
    ok = [x for x in existing if x.get("license") in
          ("MIT", "Apache-2.0", "Unlicense", "BSD-2-Clause")]
    warn = [x for x in existing if "❌" in (x.get("note") or "")]
    print(f"注入完成：新增/更新 {added}，跳过 {skipped}，清单共 {len(existing)} 条")
    print(f"可直接商用（宽松许可）{len(ok)} 条；有许可风险标 ❌ 的 {len(warn)} 条")


if __name__ == "__main__":
    main()
