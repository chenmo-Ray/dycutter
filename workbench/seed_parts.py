# -*- coding: utf-8 -*-
"""
seed_parts.py —— 预置零件库

零件是原子：文案零件 / 动效零件 / 版式零件。
用户从零件库里挑料，拼成自己的风格；AI 也可以帮着拼。

数据来源：
  · 动效/版式零件 ← design/tokens.json + scene.js 里真实在跑的版式
  · 文案零件 ← rules/ 里蒸馏出来的句式规律（通用骨架，不绑定某个博主）

用法：python -m workbench.seed_parts [--force]
"""
import argparse
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from workbench import store as S

SEED = [
    # ═══════ 文案零件 ═══════
    dict(id="cp_hook_number", kind="copy", name="数字钩子",
         desc="开场就甩一个具体数字，把观众的「具体感」勾住",
         tags=["开场", "抓人"],
         code="开场第一句必有数字或时间。例：「3 秒」「7 天」「90% 的人」",
         source="通用口播写法"),
    dict(id="cp_hook_counter", kind="copy", name="反常识钩子",
         desc="先说一个大家都信的错，再翻过来，制造认知落差",
         tags=["开场", "抓人"],
         code="很多人以为{{常见认知}}，其实是{{真相}}。",
         source="通用口播写法"),
    dict(id="cp_hook_question", kind="copy", name="提问钩子",
         desc="上来就问观众一个他自己也在想的问题",
         tags=["开场"],
         code="你有没有发现，{{现象}}？",
         source="通用口播写法"),
    dict(id="cp_struct_problem", kind="copy", name="痛点-方案-证明结构",
         desc="先立痛点，再给方案，最后拿证据压一压",
         tags=["结构"],
         code="1. 说出痛点（要具体到场景）\n2. 给方案（一句话说清）\n3. 拿证据（数据/实测/对比）",
         source="通用口播写法"),
    dict(id="cp_rhythm_short", kind="copy", name="短句推进",
         desc="每句不超过 15 字，靠节奏而不是靠形容词抓人",
         tags=["节奏"],
         code="一句话一个动作。一句一个信息。不堆形容词。",
         source="通用口播写法"),
    dict(id="cp_ending_close", kind="copy", name="收尾三句",
         desc="总结 + 行动指令 + 一句留白，不喊口号",
         tags=["收尾"],
         code="1. 一句话总结（重复核心结论）\n2. 一个具体动作（去干什么）\n3. 一句反问或留白",
         source="通用口播写法"),

    # ═══════ 动效零件 ═══════
    dict(id="mt_enter_up", kind="motion", name="上浮淡入",
         desc="元素从下往上 10px 淡入，最通用的入场",
         tags=["入场", "通用"],
         code="/* GSAP */\ngsap.from(el, {y:10, opacity:0, duration:.35, ease:'power2.out'})",
         source="scene.js 实装"),
    dict(id="mt_enter_scale", kind="motion", name="缩放弹出",
         desc="从 0.9 缩放到 1，带一点弹性，适合强调关键数字",
         tags=["入场", "强调"],
         code="/* GSAP */\ngsap.from(el, {scale:.9, opacity:0, duration:.4, ease:'back.out(1.4)'})",
         source="scene.js 实装"),
    dict(id="mt_number_roll", kind="motion", name="数字滚动",
         desc="数字从 0 快速涨到目标值，比静态数字更有冲击力",
         tags=["强调", "数字"],
         code="/* 参数 */\ncountTo(el, target, {dur:.8, suffix:'%', decimals:0})",
         source="通用做法"),
    dict(id="mt_transition_wipe", kind="motion", name="闪白转场",
         desc="段落之间极短的闪白，不要溶解，溶解廉价",
         tags=["转场"],
         code="/* 0.12s 白场 flash，仅用于段落切换 */",
         source="app.css #flash"),
    dict(id="mt_hold_long", kind="motion", name="长停留",
         desc="关键画面多停 2 秒，让观众看清，别急着切",
         tags=["节奏"],
         code="holdSec: 2.0  // 默认 1.2 不足以看清细节",
         source="通用做法"),
    dict(id="mt_highlight_line", kind="motion", name="划线强调",
         desc="重点句下方划一条线，从左往右长出来",
         tags=["强调"],
         code="/* scaleX 0→1，transform-origin left，0.3s */",
         source="通用做法"),

    # ═══════ 版式零件 ═══════
    dict(id="ly_portrait_full", kind="layout", name="人像全屏",
         desc="人像铺满画布，字压在人的腰线以下，不叠蒙版",
         tags=["版式", "人像"],
         code="人像 1920×1080 全屏；字幕 left:96px bottom:172px；字在人后",
         source="scene.js 实装"),
    dict(id="ly_portrait_pip", kind="layout", name="左下小窗人像",
         desc="人像缩到左下角小窗，右边留给图文，适合讲干货",
         tags=["版式", "人像"],
         code="人像窗口 640×360，left:0 bottom:0；右侧 1280px 放内容",
         source="scene.js 实装"),
    dict(id="ly_sub_bottom", kind="layout", name="底部字幕",
         desc="字幕固定底部安全区，44px，白字带黑阴影",
         tags=["版式", "字幕"],
         code="left:96px bottom:172px max-width:1200px font-size:44px",
         source="app.css #subs .sub"),
    dict(id="ly_hud_meta", kind="layout", name="HUD 信息层",
         desc="左上角放节目名，右上角放集数/时间码，HUD 是身份标识",
         tags=["版式", "HUD"],
         code="左上 brand / 右上 时间码 / 底部 tick 刻度",
         source="design/overlay.py 实装"),
    dict(id="ly_grid_bg", kind="layout", name="网格底纹",
         desc="80px 网格极淡网格，给画面「工程感」，透明度必须很低",
         tags=["版式", "背景"],
         code="grid 80px 80px, opacity 0.028（深色）/ 0.05（浅色）",
         source="app.css #stage .bg::before"),
    dict(id="ly_accent_bar", kind="layout", name="强调色竖条",
         desc="左侧一条主色竖条，标当前段落，位置固定不跳",
         tags=["版式", "强调"],
         code="border-left: 2px solid var(--acc)",
         source="app.css .railBtn.on"),
]


def main():
    ap = argparse.ArgumentParser(description="预置零件库")
    ap.add_argument("--force", action="store_true", help="覆盖同名零件")
    a = ap.parse_args()

    d = S.get_parts()
    by_id = {x["id"]: x for x in d["items"]}
    added = skipped = 0
    for item in SEED:
        it = dict(item)
        it.setdefault("sample", [])
        if it["id"] in by_id and not a.force:
            skipped += 1
            continue
        if it["id"] in by_id:
            by_id[it["id"]].update(it)
        else:
            d["items"].append(it)
            by_id[it["id"]] = it
        added += 1
    S.save_parts(d)

    cnt = {}
    for x in d["items"]:
        cnt[x.get("kind")] = cnt.get(x.get("kind"), 0) + 1
    print(f"零件库：新增/更新 {added}，跳过 {skipped}，共 {len(d['items'])} 个")
    for k in S.PART_KINDS:
        print(f"  {S.PART_KIND_CN[k]}：{cnt.get(k, 0)} 个")


if __name__ == "__main__":
    main()
