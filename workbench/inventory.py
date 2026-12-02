# -*- coding: utf-8 -*-
"""落剪工具清单（2026-12-02 他 19:26 拍板：能力配置里把所有工具罗列出来，
标清楚是自己建的还是抄的）。

口径：
- origin 四档：自建 / 蒸馏重写（参考别人的思路自己重写）/ 第三方库 / 云API
- loc = 落点（本机文件或服务地址），给"它在哪"一个可核查的坐标
- 总调度工具一节是**动态**的：从 ai.tools SCHEMAS 现读，加工具自动跟上
- 这里只做"清单+溯源"，不做健康检查（那是库健康/数据复盘的事）
"""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

# ── 静态溯源表（手工维护，改架构时同步改这里）────────────────────
_GROUPS = [
    {
        "name": "剪辑引擎（渲染管线）",
        "desc": "从编排表到成片的整条渲染链：HTML 组件 → 帧图 → ffmpeg 合成",
        "items": [
            {"name": "ffmpeg 合成编排", "origin": "自建",
             "role": "四层合成（画面/字幕/音频/特效）+ 静态帧复用（实测 81% 复用率，80s 片 76s 渲完）",
             "loc": "engine/ 渲染管线"},
            {"name": "ffmpeg 本体", "origin": "第三方库",
             "role": "音视频编解码/合成/抽帧的开源二进制，渲染链的底座",
             "loc": "系统 PATH 里的 ffmpeg"},
            {"name": "Playwright（Chromium 无头）", "origin": "第三方库",
             "role": "把 HTML/JS 组件离屏渲染成帧图——组件动效的执行器",
             "loc": "engine/ 调用链自建，浏览器内核为第三方"},
            {"name": "film.js / scene.js 版式引擎", "origin": "自建",
             "role": "组件动效与版式的唯一真源（PART_FX 钩子/六种镜头形态/陪衬层）",
             "loc": "engine/film.js, engine/scene.js；部分手法蒸馏重写自对标视频与开源模板"},
            {"name": "人像抠像", "origin": "自建",
             "role": "绿/蓝/白三路色度键 + 白底填洞（深色衣服 + 开填洞）",
             "loc": "design/matte.py"},
            {"name": "透明预览", "origin": "自建",
             "role": "VP9+alpha webm 抠像预览，服务端检测到自动用",
             "loc": "engine/ cut_alpha 通道"},
        ],
    },
    {
        "name": "AI 能力（云端 API）",
        "desc": "云端优先（2026-11-27 拍板）：能力走线上，不新增本地重依赖",
        "items": [
            {"name": "豆包大模型（doubao-seed）", "origin": "云API",
             "role": "写稿/分镜/编排/反拆/Curator 提炼的总大脑；提示词管线全部自建",
             "loc": "火山方舟 · key 在 config/ark.key"},
            {"name": "火山 ASR 语音转写", "origin": "云API",
             "role": "口播转写 + 词级时间戳（粗剪真值/对齐审计的数据源）",
             "loc": "ai/timeline.py 包装"},
            {"name": "火山 TTS 配音", "origin": "云API",
             "role": "线上配音（本地音色克隆已出局）",
             "loc": "ai/tts.py 包装"},
            {"name": "豆包 embedding 向量", "origin": "云API",
             "role": "配方库/素材库语义检索（dim=2048），失败自动回落关键词",
             "loc": "ai/recipes.py / ai/asset_index.py 通道"},
        ],
    },
    {
        "name": "总调度工具",
        "desc": "对话里总调度能直接调的工具，全部自建；数量动态（加工具自动更新）",
        "items": [],          # 动态填充
        "dynamic": "tools",
    },
    {
        "name": "识别与处理库",
        "desc": "Python 侧的第三方库 + 自建包装",
        "items": [
            {"name": "PySceneDetect", "origin": "第三方库",
             "role": "对标视频内容切镜（短镜合并 0.8s，失败回落均匀抽帧）",
             "loc": "ai/scenes.py 包装自建"},
            {"name": "Pillow / OpenCV", "origin": "第三方库",
             "role": "帧图处理/缩略图/键控的基础图像操作",
             "loc": "多处"},
            {"name": "numpy", "origin": "第三方库",
             "role": "向量相似度计算（检索主路径）",
             "loc": "ai/recipes.py / ai/asset_index.py"},
        ],
    },
    {
        "name": "外部素材源",
        "desc": "联网取料的云 API，检索结果只做输入不直接进渲染管线",
        "items": [
            {"name": "Iconify 图标 API", "origin": "云API",
             "role": "组件里的矢量图标取料",
             "loc": "ai/ 联网取料通道"},
            {"name": "Pexels 图/视频 API", "origin": "云API",
             "role": "实拍空镜/图片素材检索",
             "loc": "ai/ 联网取料通道"},
            {"name": "WebSearch 联网检索", "origin": "云API",
             "role": "信源检索（写稿前查证/补料）",
             "loc": "总调度 fetch_media 工具"},
        ],
    },
    {
        "name": "进化与配套机制（全部自建）",
        "desc": "让系统越用越好的那部分：账本/配方库/Curator/出口",
        "items": [
            {"name": "经验账本", "origin": "自建",
             "role": "promote=好评/drop=差评/自检=返工/配方卡口碑，arrange 自动注入 digest",
             "loc": "ai/experience.py · workbench/data/experience.jsonl"},
            {"name": "配方库（说明体配方卡）", "origin": "自建",
             "role": "反拆产物→trial 卡→成片确认转正；向量检索+口碑加权排序",
             "loc": "ai/recipes.py · workbench/recipes/"},
            {"name": "Curator 进化岗", "origin": "自建",
             "role": "成片确认后自动提炼补记回卡（追加不重写，相似≥0.90 并卡）",
             "loc": "ai/curator.py"},
            {"name": "Git 快照落库", "origin": "自建",
             "role": "库文件改动即 commit（读侧取证/可回滚）；git 本体为第三方",
             "loc": "workbench/gitlog.py"},
            {"name": "MCP 出口", "origin": "自建",
             "role": "把总调度工具暴露给外部 Agent（WorkBuddy 已注册）",
             "loc": "mcp_server.py · ~/.workbuddy/mcp.json"},
        ],
    },
]

_ORIGIN_NOTE = {
    "自建": "从零自己写",
    "蒸馏重写": "参考别人思路自己重写，不是抄代码",
    "第三方库": "别人写的现成件，直接用",
    "云API": "调云端服务，包装层自建",
}


def _tool_items():
    """从 ai.tools SCHEMAS 动态读工具清单（名字+第一句 description）。"""
    try:
        from ai import tools as T
        schemas = T.SCHEMAS
    except Exception as e:
        return [{"name": "（读取失败）", "origin": "自建",
                 "role": str(e)[:80], "loc": "ai/tools.py"}]
    out = []
    for s in schemas:
        fn = s.get("function") or {}
        desc = (fn.get("description") or "").strip().split("\n")[0]
        out.append({"name": fn.get("name", "?"), "origin": "自建",
                    "role": desc[:70], "loc": "ai/tools.py"})
    return out


def inventory_payload() -> dict:
    groups = []
    total = 0
    for g in _GROUPS:
        items = _tool_items() if g.get("dynamic") == "tools" else g["items"]
        groups.append({"name": g["name"], "desc": g["desc"],
                       "items": items, "n": len(items)})
        total += len(items)
    return {"groups": groups, "total": total,
            "origin_note": _ORIGIN_NOTE}
