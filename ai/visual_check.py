"""视觉冲突自动检测（2026-11-27 P0救火，他拍板）。

背景：总调度编排时"看不见画面"，同帧挂两个字幕组件、字幕压标题，
在它眼里只是两个合法零件 id。这类基本错误不该等用户肉眼抓——
渲染前用代码拦。

两件事：
1. inject_chapters(cut)  把全片章节信息注入每段（chapterTabs/chapterDurs/totalSec），
   供"章节主题进度条"等零件读取——零件只拿到当前段，看不到全片，必须编排层喂。
2. check_and_fix(cut)    视觉冲突检测 + 自动修复。返回修复说明列表。

分区判定靠零件 id/名称关键词（保守清单，宁可漏判不可误杀）：
  bottom  = 字幕类（底部文案）
  top     = 顶部导航/进度/标题装饰
规则：
  R1 同一段 bottom 区最多 1 个字幕类零件（多了必重叠，自动剔除多余的）
  R2 大标题(seg.headline)与整段文案(seg.text)几乎相同时不改数据——
     这是 scene.js isNum 的老 bug，已修（2026-11-27），此处只记提示
"""

import re

# 字幕类零件关键词（id 或 kind 里出现即算底部字幕区）
_BOTTOM_KW = ("subtitle", "字幕", "caption", "safe_sub")
# 顶部导航/进度类
_TOP_KW = ("progress", "chapter", "nav", "进度", "章节")


def _pid_text(pid, registry=None):
    """零件 id + 注册表里的名称/kind 拼一起，供关键词判定。"""
    t = str(pid)
    if registry:
        it = registry.get(pid) or {}
        t += " " + str(it.get("name") or "") + " " + str(it.get("kind") or "")
    return t


def _is_bottom(pid, registry=None):
    t = _pid_text(pid, registry).lower()
    return any(k in t for k in _BOTTOM_KW)


def _is_top(pid, registry=None):
    t = _pid_text(pid, registry).lower()
    return any(k in t for k in _TOP_KW)


def inject_chapters(cut):
    """把章节主题/时长注入每段。零件只能看见当前段，全片信息必须在编排层喂。"""
    segs = cut.get("segments") or []
    tabs = [str(s.get("headline") or s.get("text") or "").strip()[:18] for s in segs]
    durs = [max(0.0, float(s.get("cut_out", 0)) - float(s.get("cut_in", 0))) for s in segs]
    for s in segs:
        s["chapterTabs"] = tabs
        s["chapterDurs"] = [round(x, 2) for x in durs]
        s["totalSec"] = round(sum(durs), 2)


def check_and_fix(cut):
    """检测 + 自动修复。返回修复说明（给总调度/用户的回显）。"""
    fixes = []
    segs = cut.get("segments") or []
    # 零件注册表（试验件 + 正式件），拿名称/kind 辅助判定
    registry = {}
    try:
        import json as _json
        import os as _os
        reg_path = _os.path.join(_os.path.dirname(_os.path.dirname(_os.path.abspath(__file__))),
                                 "workbench", "data", "parts_trial.json")
        d = _json.load(open(reg_path, encoding="utf-8"))
        items = d.get("items") if isinstance(d, dict) else d
        for it in (items or []):
            registry[it.get("id")] = it
    except Exception:
        pass
    try:
        from workbench import store as _S
        for it in (_S.get_parts().get("items") or []):
            registry.setdefault(it.get("id"), it)
    except Exception:
        pass

    for i, s in enumerate(segs):
        pl = s.get("parts") or []
        bottoms = [p for p in pl if _is_bottom(p, registry)]
        tops = [p for p in pl if _is_top(p, registry)]
        # R1：同段两个字幕类零件 = 必重叠（用户差评②：双层字幕并存），保留第一个
        if len(bottoms) > 1:
            drop = bottoms[1:]
            s["parts"] = [p for p in pl if p not in drop]
            fixes.append(f"第{i+1}段剔除多余字幕零件 {drop}（底部字幕区只允许 1 个）")
        # R2 提示：headline 与 text 几乎一致（scene.js 已修双渲染，这里只记账）
        hd = str(s.get("headline") or "").strip()
        tx = str(s.get("text") or "").strip()
        if hd and tx and (hd == tx or (len(hd) >= 4 and hd in tx)):
            fixes.append(f"第{i+1}段 headline 与文案重复（「{hd[:14]}…」）——"
                         "建议改 headline 为短标题，别照抄整句")
    # 全片：同一段零件去重 + 上限 4
    for i, s in enumerate(segs):
        pl = s.get("parts") or []
        ded = list(dict.fromkeys(pl))
        if len(ded) > 4:
            fixes.append(f"第{i+1}段零件超上限，截断 {ded[4:]}")
            ded = ded[:4]
        if ded != pl:
            s["parts"] = ded
    return fixes
