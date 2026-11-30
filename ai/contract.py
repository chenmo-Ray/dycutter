# -*- coding: utf-8 -*-
"""交接契约（P0-2，2026-11-30 他拍板开工）——「靠嘴传」改「靠文件传」。

三件东西，对应开工提案三处改动：

1. task_state.json（施工进度表）：每个工种收工时 record() 追加一条
   （时间/环节/成败/成果文件/一句话），brain 派活只递这个文件路径，
   不递内容。旧任务没有就 ensure() 现补一份，兼容。

2. brief()（项目经理记事本压缩）：工具结果进 brain 历史前过这里——
   小结果（≤LIMIT_CHAR）原样放行（本来就小，不构成污染，砍了反而伤决策）；
   大结果压缩成「成败 + 关键数字 + 成果文件路径」几行，全文另存
   任务目录 _logs/tool_<时间戳>_<工具>.json 备查。替换旧的 [:4000] 砍头。

3. dump()：全量结果落盘。模型不看它（记事本里只有路径），排查时人能看。

纪律（来自方案 9.5/9.6）：本模块只做「交接」，不做业务；所有函数
尽量不抛异常——交接失败不能反过来弄死生产环节。
"""
import os
import json
import time

# 记事本放行阈值：序列化后不超过这个数的结果原样进历史（实测多数
# 工具结果在 200~600 字符；超过 800 就说明它把"成果"当"汇报"了）
LIMIT_CHAR = 800

# 压缩简报里保留语义的关键字段（值仍会截短）
KEY_FIELDS = ("ok", "error", "msg", "info", "note", "title", "name",
              "verdict", "why", "summary", "stage", "mode", "via")
# 疑似文件路径的字段名
PATH_FIELDS = ("path", "paths", "output", "outputs", "url", "file",
               "cut_path", "video", "shot_dir")
# 路径后缀白名单：扫结果里漏网的路径用
PATH_SUFFIX = (".json", ".md", ".mp4", ".webm", ".png", ".wav", ".mp3",
               ".srt", ".txt", ".html")

FIELD_MAX = 120      # 单字段截短
NOTE_MAX = 1000      # 整条简报截短
STAGES_KEEP = 20     # 进度表最多留最近 N 条


# ────────────────── 施工进度表 ──────────────────

def _state_path(project):
    return os.path.join(project, "task_state.json")


def ensure(project):
    """旧任务兜底：没有进度表就补一份空的。失败静默。"""
    try:
        p = _state_path(project)
        if not os.path.exists(p):
            os.makedirs(os.path.dirname(p) or ".", exist_ok=True)
            with open(p, "w", encoding="utf-8") as f:
                json.dump({"updated": _now(), "stages": []}, f,
                          ensure_ascii=False, indent=1)
    except Exception:
        pass


def record(project, stage, state, outputs=None, note=""):
    """工种收工时记账。outputs=成果文件路径列表（相对/绝对都收，存原名）。
    永不抛异常——交接是契约，不是生产环节本身。"""
    if not project:
        return
    try:
        ensure(project)
        p = _state_path(project)
        try:
            d = json.load(open(p, encoding="utf-8"))
        except Exception:
            d = {"updated": _now(), "stages": []}
        stages = d.get("stages") or []
        stages.append({
            "ts": _now(),
            "stage": str(stage)[:40],
            "state": str(state)[:20],
            "outputs": [str(o) for o in (outputs or [])][:8],
            "note": str(note)[:120],
        })
        d["stages"] = stages[-STAGES_KEEP:]
        d["updated"] = _now()
        with open(p, "w", encoding="utf-8") as f:
            json.dump(d, f, ensure_ascii=False, indent=1)
    except Exception:
        pass


def read(project):
    """读进度表（给人/给排查，模型一般不直接吃全表）。"""
    try:
        return json.load(open(_state_path(project), encoding="utf-8"))
    except Exception:
        return None


# ────────────────── 项目经理记事本压缩 ──────────────────

def brief(name, result, project=None):
    """工具结果 → 进 brain 历史的记事本内容。

    规矩：小结果原样放行；大结果压成「成败/关键字段/成果路径/全文位置」。
    返回字符串（直接进 history content）。
    """
    try:
        raw = json.dumps(result, ensure_ascii=False)
    except Exception:
        raw = str(result)
    if len(raw) <= LIMIT_CHAR:
        return raw                      # 本来就小，原样放行

    # 1) 全文落盘备查（模型不看，人排查用）
    dump_path = ""
    try:
        dump_path = dump(name, result, project)
    except Exception:
        dump_path = ""

    # 2) 压缩简报
    d = result if isinstance(result, dict) else {"result": result}
    lines = ["【记事本·交接简报】%s" % name]
    ok = d.get("ok")
    if ok is False:
        lines.append("结果：失败")
        err = str(d.get("error") or "")[:FIELD_MAX]
        if err:
            lines.append("原因：" + err)
    else:
        lines.append("结果：完成")

    # 关键语义字段
    for k in KEY_FIELDS:
        if k in ("ok",) or k not in d:
            continue
        v = d[k]
        s = v if isinstance(v, str) else json.dumps(v, ensure_ascii=False)
        if s and len(s) > FIELD_MAX:
            s = s[:FIELD_MAX] + "…"
        if s:
            lines.append("%s: %s" % (k, s))

    # 数字类字段（段数/字数/时长这类决策要用的）
    nums = []
    for k, v in d.items():
        if isinstance(v, (int, float, bool)) and k not in ("ok",):
            nums.append("%s=%s" % (k, v))
    if nums:
        lines.append("关键数: " + " ".join(nums[:10]))

    # 成果文件（模型拿路径，不拿内容）
    paths = _collect_paths(d)
    if paths:
        lines.append("成果文件（要看内容直接读文件，别等转述）:")
        for p in paths[:6]:
            lines.append("  - " + p)
    if dump_path:
        lines.append("完整结果备查: " + dump_path)

    out = "\n".join(lines)
    if len(out) > NOTE_MAX:
        out = out[:NOTE_MAX] + "…"
    return out


def _collect_paths(d):
    """从结果里收成果文件路径：已知字段名 + 按后缀扫一遍。"""
    paths = []

    def _add(v):
        s = str(v)
        if s and s.lower().endswith(PATH_SUFFIX):
            if s not in paths:
                paths.append(s)

    for k in PATH_FIELDS:
        v = d.get(k)
        if isinstance(v, (list, tuple)):
            for x in v:
                _add(x)
        elif v:
            _add(v)
    # 漏网扫描：嵌套 dict 里形如路径的字符串值也收（如 result["gate"]["path"]）
    stack = [d]
    seen = 0
    while stack and seen < 40:
        cur = stack.pop()
        seen += 1
        if isinstance(cur, dict):
            stack.extend(cur.values())
        elif isinstance(cur, (list, tuple)):
            stack.extend(cur)
        elif isinstance(cur, str):
            _add(cur)
    return paths[:8]


def dump(name, result, project=None):
    """全量结果落盘到任务目录 _logs/，返回落盘路径。"""
    if not project:
        return ""
    log_dir = os.path.join(project, "_logs")
    os.makedirs(log_dir, exist_ok=True)
    fn = "tool_%d_%s.json" % (int(time.time()), str(name)[:40])
    fp = os.path.join(log_dir, fn)
    with open(fp, "w", encoding="utf-8") as f:
        try:
            json.dump(result, f, ensure_ascii=False, indent=1)
        except Exception:
            f.write(str(result))
    return fp


def _now():
    return time.strftime("%Y-%m-%d %H:%M:%S")
