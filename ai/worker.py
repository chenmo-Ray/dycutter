# -*- coding: utf-8 -*-
"""worker 手脚驱动器（P0-3 架构改形，2026-11-30 他拍板开工）。

架构口径（方案 8.17）：总调度=CEO 贯穿全软件；其它大模型都是 worker；
工具=CEO 和 worker **共用**的手脚。本模块就是"把手脚发给 worker"的驱动器：
A2 手脚授权（岗位白名单工具箱）、A4 防失控三闸的循环侧实现。

一个小循环 = 拿到任务说明 → 带着岗位工具箱连转 N 轮（边干边查边试）→
最终一次性交"工作笔记"（文本）。调用方（tools.py 各工种）负责把笔记
存成阶段文件并注入自己的主 prompt——产出落文件由工种函数负责（接 P0-2）。

三闸（A4）：
1. 步数上限：默认 6 轮，config/ai.json 每岗位可调（成本封顶）；
2. 白名单硬过滤：名单外工具直接拒绝，拒绝留痕进事件流；
3. 产出落文件 + 摘要带路径（工种函数接 _rec 进度表），CEO 审收看文件。

安全设计：
- 永不抛异常给调用方——小循环失败由工种函数回落旧单次路径；
- worker 不许问用户问题（用户不在场），缺材料如实写进笔记；
- worker 用各岗位自己的模型（不换人，只给工具）。
"""
import json

from ai import llm as L
from ai import contract as CT

DEFAULT_MAX_STEPS = 6

WORKER_SYSTEM = """你是落剪生产线上的专业工种（worker）。总调度派给你一个单项任务，用户不在场——缺材料就如实写进工作笔记，不许提问、不许等回复。

## 交接规矩（2026-11-30 拍板，效力最高）
- 上一环的成果是**文件**不是转述：任务目录里的 script.json/cut.json/task_state.json 等都是真值，要看内容就用工具读或看 read_project 报告的路径。
- 你的最终产出=一次说清的**工作笔记**（纯文本收工）：查到了什么、决定了什么、造了什么、还缺什么。主线会把它存成阶段文件并注入主任务。
- 中途工具结果只是素材，别把原始结果复述一遍——笔记要的是结论和依据。

## 纪律
- 只用岗位工具箱里的工具，工具箱外的一律会被拒绝；
- 查库菜单是参考不是白名单：没有合适的就直说"库里没有，建议自造"（库是供应商不是出发点）；
- 造试验件（design_part）造完即生效可渲染，但要在笔记里写清 part_id 和效果说明；
- 一次任务最多转 max_steps 轮，到了必须收工交笔记，没做完就写明卡在哪。"""


def whitelist_of(role, path=None):
    """岗位工具箱：config/ai.json stages[role].tools / .max_steps。
    没配 = 该岗位暂未授权手脚（tools 为空列表）。"""
    try:
        cfg = (L.load_config(path).get("stages") or {}).get(role, {})
    except Exception:
        cfg = {}
    return list(cfg.get("tools") or []), int(cfg.get("max_steps") or DEFAULT_MAX_STEPS)


def run_job(role, tools, task, project=None, emit=None,
            system_extra="", llm=None, max_steps=None):
    """跑一个 worker 小循环。

    role         岗位名（config/ai.json stages 里的 key）
    tools        ai.tools.Tools 实例（手脚池，白名单过滤后调用）
    task         任务说明（人话，含要读哪些文件/产出什么笔记）
    llm          测试注入用；None 时用岗位配置的模型
    返回 {ok, note, steps, used_tools, denied, error}
      ok=True 表示循环完整跑完（笔记可能有用），ok=False 表示异常/无手脚
      note=最终工作笔记文本；调用方负责落文件。
    """
    wl, steps_limit = whitelist_of(role)
    if max_steps:
        steps_limit = int(max_steps)
    if not wl:
        return {"ok": False, "note": "", "steps": 0,
                "used_tools": [], "denied": [],
                "error": "岗位 %s 未配置工具箱（ai.json stages.%s.tools），不跑小循环" % (role, role)}
    try:
        o = llm or L.get(role)
    except Exception as e:
        return {"ok": False, "note": "", "steps": 0,
                "used_tools": [], "denied": [], "error": "岗位模型取不到：%s" % e}

    # 白名单内的工具 schema（从总调度的 SCHEMAS 里挑出来发给他）
    from ai.tools import SCHEMAS
    schemas = [s for s in SCHEMAS
               if s.get("function", {}).get("name") in wl]

    sys_prompt = WORKER_SYSTEM + \
        "\n\n## 你的岗位工具箱\n" + "、".join(wl) + \
        (("\n\n## 任务补充说明\n" + system_extra) if system_extra else "")
    history = [{"role": "system", "content": sys_prompt},
               {"role": "user", "content": task}]

    used, denied = [], []
    note, err = "", ""
    for step in range(steps_limit):
        try:
            r = o.chat(history, tools=schemas)
        except Exception as e:
            err = "第 %d 轮模型调用失败：%s" % (step + 1, str(e)[:160])
            break
        calls = r.get("tool_calls") or []
        text = (r.get("text") or "").strip()
        if not calls:
            note = text                      # 模型收工交笔记
            break
        if text:
            history.append({"role": "assistant", "content": text,
                            "tool_calls": calls})
        for c in calls:
            fn = c.get("function") or {}
            name = fn.get("name", "")
            try:
                args = json.loads(fn.get("arguments") or "{}")
            except Exception:
                args = {}
            if name not in wl:
                denied.append(name)
                # 三闸之二：白名单硬过滤，拒绝留痕
                try:
                    if emit:
                        emit("log", {"step": role, "line":
                                     "⚠ 工种 %s 调了岗位工具箱外的 %s，已拒绝" % (role, name)})
                except Exception:
                    pass
                history.append({"role": "tool", "tool_call_id": c.get("id", ""),
                                "content": "拒绝：%s 不在你这个岗位的工具箱里（可用：%s）。需要它就在笔记里说明，主线会处理。" % (name, "、".join(wl))})
                continue
            # 手脚共用：直接走总调度同一条分发链（_call_tool 只用 self.tools），
            # 用一层薄壳适配 Tools 实例的形状，避免为 worker 复制一份分发逻辑
            from ai.brain import Brain
            if not hasattr(tools, "tools"):
                tools.tools = tools          # 薄壳：_call_tool 里 t = self.tools
            result = Brain._call_tool(tools, name, args)
            used.append(name)
            history.append({"role": "tool", "tool_call_id": c.get("id", ""),
                            "content": CT.brief(name, result, project)})
    else:
        err = "步数用完（%d 轮）强制收工" % steps_limit

    if not note and not err:
        note = "（循环结束但工种没交笔记）"
    if err and not note:
        # 步数用完/调用失败：把最后的思考片段尽量捞出来当笔记
        for m in reversed(history):
            if m.get("role") == "assistant" and m.get("content"):
                note = str(m["content"])[:800]
                break
    return {"ok": True if note else False, "note": note,
            "steps": len(used) + len(denied), "used_tools": used,
            "denied": denied, "error": err}
