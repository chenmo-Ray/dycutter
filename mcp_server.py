"""落剪 MCP 出口（stdio）：让外部总调度 AI 直接操作工作台的库。

2026-11-26 步骤 4（用户拍板做）。设计：
  - 零依赖手写 MCP stdio 协议（initialize / tools/list / tools/call，每行一个 JSON-RPC）
    不引入官方 SDK 的重依赖链；协议面小且稳定，够用且好维护。
  - 与工作台同一条实现：organize → workbench.organize，manage → workbench.feed_ref/store，
    绝不另写一份逻辑（库管理工具组同源铁律）。
  - 安全：只读操作随便调；save_ref 沿用「必须用户点头命名」约束（描述里写死，
    服务端不拦人但每次操作落 organize_log.jsonl 流水，可审计可回退）。
  - 成片链路（写稿/渲染）不在 MCP 面：那是工作台内部 Brain 的职责，
    外部总调度越过它直接渲染会绕开任务上下文与自检，先不开。

注册（WorkBuddy）：~/.workbuddy/mcp.json 的 mcpServers 里加
  "dycutter": {"command": "python", "args": ["<项目根>/mcp_server.py"]}
改完到连接管理页点「信任」才会启用。
"""

import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

PROTOCOL = "2024-11-05"
SERVER_INFO = {"name": "dycutter", "version": "1.0.0"}

TOOLS = [
    {
        "name": "dycutter_organize",
        "description": ("归拢落剪库（分类不预设，由你现场定义）。六操作：list_tags 看现状 / "
                        "tag untag 打标去标 / rename_tag 标签全库改名 / cluster 建命名簇 / "
                        "merge 合并重复。每次写操作自动备份+流水，可回退。"),
        "inputSchema": {
            "type": "object",
            "properties": {
                "action": {"type": "string",
                           "enum": ["list_tags", "tag", "untag", "rename_tag",
                                    "cluster", "merge"]},
                "ids": {"type": "string", "description": "零件/风格 id，逗号分隔"},
                "tags": {"type": "string", "description": "标签名，逗号分隔"},
                "old": {"type": "string"}, "new": {"type": "string"},
                "name": {"type": "string", "description": "cluster：簇名"},
                "members": {"type": "string", "description": "cluster：成员 id 逗号分隔"},
                "keep": {"type": "string", "description": "merge：保留的主条目 id"},
                "kind": {"type": "string", "description": "part|style；cluster 时为 create|update|dissolve"},
                "desc": {"type": "string"},
            },
            "required": ["action"],
        },
    },
    {
        "name": "dycutter_manage",
        "description": ("落剪库管理。save_ref：把拆对标的产物正式入库（必须用户看过产物并点头"
                        "命名后才许调）；mount：挂载/卸载规则（写稿真开关）或风格（渲染真开关）；"
                        "set_parts：给风格配零件清单（整体替换，有备份）；list：看规则/风格挂载现状。"),
        "inputSchema": {
            "type": "object",
            "properties": {
                "action": {"type": "string", "enum": ["list", "save_ref", "mount", "set_parts"]},
                "kind": {"type": "string", "description": "save_ref: copy|visual；mount: rule|style"},
                "file": {"type": "string", "description": "save_ref：产物 md 路径（或用 workdir 推导）"},
                "workdir": {"type": "string", "description": "save_ref：拆对标返回的 workdir"},
                "name": {"type": "string", "description": "save_ref：用户定的风格名"},
                "desc": {"type": "string"},
                "rid": {"type": "string", "description": "mount/set_parts：规则或风格 id"},
                "on": {"type": "boolean", "description": "mount：true 挂 false 卸"},
                "parts": {"type": "string", "description": "set_parts：零件 id 逗号分隔"},
            },
            "required": ["action"],
        },
    },
    {
        "name": "dycutter_read",
        "description": ("读落剪库数据（只读）。which: parts（零件，含 tags/tagAgg）/ "
                        "styles（风格）/ rules（文案规则）/ scriptlib（写稿规则库）/ "
                        "codelib（组件代码库）/ evolve（待确认池与快照）。"),
        "inputSchema": {
            "type": "object",
            "properties": {"which": {"type": "string",
                                     "enum": ["parts", "styles", "rules",
                                              "scriptlib", "codelib", "evolve"]}},
            "required": ["which"],
        },
    },
    {
        "name": "dycutter_status",
        "description": "落剪工作台总览：服务健康 + 任务列表 + 库计数（零件/风格/规则）。",
        "inputSchema": {"type": "object", "properties": {}},
    },
]


def _call_organize(a):
    from workbench import organize as OR
    ids = a.get("ids") or ""
    tags = a.get("tags") or ""
    ids_l = [x.strip() for x in ids.split(",") if x.strip()] if ids else []
    tags_l = [x.strip() for x in tags.split(",") if x.strip()] if tags else []
    act = a["action"]
    if act == "list_tags":
        return OR.list_tags()
    if act == "tag":
        return OR.tag(ids_l, tags_l, a.get("kind") or "part")
    if act == "untag":
        return OR.untag(ids_l, tags_l, a.get("kind") or "part")
    if act == "rename_tag":
        return OR.rename_tag(a.get("old") or "", a.get("new") or "")
    if act == "cluster":
        return OR.cluster(a.get("name") or "",
                          [x.strip() for x in (a.get("members") or "").split(",") if x.strip()],
                          a.get("kind") or "create", a.get("desc") or "")
    if act == "merge":
        return OR.merge(ids_l, a.get("keep") or "", a.get("kind") or "part")
    return {"ok": False, "error": "未知 action %s" % act}


def _call_manage(a):
    """与 ai/tools.py manage_library 同一底层（不 import Tools，避免任务目录依赖）。"""
    import glob as _g
    from workbench import store as S
    import workbench.feed_ref as FR
    act = a["action"]
    if act == "list":
        rules = S.get_script_lib().get("items") or []
        styles = S.get_styles().get("items") or []
        return {"ok": True,
                "rules": [{"id": x.get("id"), "title": (x.get("title") or "")[:40],
                           "mounted": bool(x.get("mounted"))} for x in rules],
                "styles": [{"id": x.get("id"), "name": x.get("name") or "",
                            "mounted": bool(x.get("mounted")),
                            "parts_n": len(x.get("parts") or [])} for x in styles]}
    if act == "save_ref":
        name = a.get("name") or ""
        if not name:
            return {"ok": False, "error": "save_ref 需要 name（用户定的风格名）"}
        kind = a.get("kind") or ""
        wd = a.get("workdir") or ""
        if kind == "copy":
            md = a.get("file") or os.path.join(wd, "copy_rule.md")
            return FR.save_copy_style(md, name, a.get("desc") or "MCP 蒸馏入库")
        if kind == "visual":
            md = a.get("file")
            if not md and wd:
                cand = sorted(_g.glob(os.path.join(wd, "library", "*.md")))
                md = cand[0] if cand else ""
            if not md or not os.path.exists(md):
                return {"ok": False, "error": "找不到反拆产物 md"}
            frames = _g.glob(os.path.join(wd, "frames", "*")) if wd else []
            forms = sorted(_g.glob(os.path.join(wd, "library", "form_*.json")))
            return FR.save_visual_style(md, name, a.get("desc") or "MCP 反拆入库",
                                        author="MCP", frames=frames,
                                        form_file=(forms[0] if forms else ""))
        return {"ok": False, "error": "kind 是 copy|visual"}
    if act == "mount":
        rid = a.get("rid") or ""
        on = bool(a.get("on"))
        if a.get("kind") == "rule":
            S.toggle_script_mount(rid, on)
        elif a.get("kind") == "style":
            S.toggle_style_mount(rid, on)
        else:
            return {"ok": False, "error": "kind 是 rule|style"}
        return {"ok": True, "mounted": rid, "on": on}
    if act == "set_parts":
        rid = a.get("rid") or ""
        pl = [x.strip() for x in (a.get("parts") or "").split(",") if x.strip()]
        from workbench.organize import _backup, _log
        bk = _backup("styles.json")
        S.upsert_style(rid, {"parts": pl})
        _log({"op": "set_parts", "style": rid, "parts": pl, "backup": bk})
        return {"ok": True, "style": rid, "parts_n": len(pl), "backup": bk}
    return {"ok": False, "error": "未知 action %s" % act}


def _call_read(a):
    from workbench import store as S
    w = a.get("which") or ""
    if w == "parts":
        d = S.get_parts()
        return {"ok": True, "count": len(d.get("items", [])),
                "items": d.get("items", []),
                "tagAgg": _tag_agg(d.get("items", []))}
    if w == "styles":
        d = S.get_styles()
        return {"ok": True, "count": len(d.get("items", [])), "items": d.get("items", []),
                "mounted": d.get("mounted", [])}
    if w == "rules":
        return {"ok": True, **_rules_read()}
    if w == "scriptlib":
        return {"ok": True, **S.get_script_lib()}
    if w == "codelib":
        lib = os.path.join(HERE, "library")
        items = []
        for n in sorted(os.listdir(lib)):
            fp = os.path.join(lib, n)
            if os.path.isfile(fp) and not n.startswith("_"):
                items.append({"name": n, "size": os.path.getsize(fp)})
        return {"ok": True, "dir": lib, "items": items}
    if w == "evolve":
        from workbench import evolve as EV
        return {"ok": True, **EV.payload()}
    return {"ok": False, "error": "which 是 parts|styles|rules|scriptlib|codelib|evolve"}


def _tag_agg(items):
    agg = {}
    for x in items:
        for t in (x.get("tags") if isinstance(x.get("tags"), list) and x.get("tags")
                  else ["未归类"]):
            agg[t] = agg.get(t, 0) + 1
    return dict(sorted(agg.items(), key=lambda kv: -kv[1]))


def _rules_read():
    rd = os.path.join(HERE, "rules")
    items = []
    for n in sorted(os.listdir(rd)) if os.path.isdir(rd) else []:
        fp = os.path.join(rd, n)
        if os.path.isfile(fp) and not n.startswith("_"):
            items.append({"name": n, "size": os.path.getsize(fp)})
    return {"dir": rd, "items": items}


def _call_status(_):
    from workbench import store as S
    tasks_f = os.path.join(S.DATA, "tasks.json")
    n_tasks = 0
    if os.path.exists(tasks_f):
        try:
            t = json.load(open(tasks_f, encoding="utf-8"))
            n_tasks = len(t.get("tasks") or t.get("items") or t or [])
        except Exception:
            pass
    return {"ok": True,
            "server": "http://127.0.0.1:7878",
            "parts": len(S.get_parts().get("items", [])),
            "styles": len(S.get_styles().get("items", [])),
            "script_rules": len(S.get_script_lib().get("items", [])),
            "rules_md": len(_rules_read()["items"]),
            "tasks": n_tasks}


HANDLERS = {"dycutter_organize": _call_organize, "dycutter_manage": _call_manage,
            "dycutter_read": _call_read, "dycutter_status": _call_status}


def _reply(rid, result=None, error=None):
    msg = {"jsonrpc": "2.0", "id": rid}
    if error is not None:
        msg["error"] = error
    else:
        msg["result"] = result
    sys.stdout.write(json.dumps(msg, ensure_ascii=False) + "\n")
    sys.stdout.flush()


def _dispatch(rid, method, params):
    if method == "initialize":
        _reply(rid, {"protocolVersion": PROTOCOL,
                     "capabilities": {"tools": {}},
                     "serverInfo": SERVER_INFO})
    elif method == "tools/list":
        _reply(rid, {"tools": TOOLS})
    elif method == "tools/call":
        name = (params or {}).get("name")
        args = (params or {}).get("arguments") or {}
        fn = HANDLERS.get(name)
        if not fn:
            _reply(rid, error={"code": -32602, "message": "未知工具 %s" % name})
            return
        try:
            r = fn(args)
            _reply(rid, {"content": [{"type": "text",
                                      "text": json.dumps(r, ensure_ascii=False)}]})
        except Exception as e:
            _reply(rid, {"content": [{"type": "text",
                                      "text": json.dumps({"ok": False, "error": str(e)},
                                                         ensure_ascii=False)}],
                           "isError": True})
    elif method == "ping":
        _reply(rid, {})
    elif rid is not None:
        _reply(rid, error={"code": -32601, "message": "method 不支持: %s" % method})
    # notification（无 id）静默


def main():
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            msg = json.loads(line)
        except Exception:
            continue
        rid = msg.get("id")
        _dispatch(rid, msg.get("method") or "", msg.get("params") or {})


if __name__ == "__main__":
    main()
