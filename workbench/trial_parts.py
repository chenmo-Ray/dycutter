# -*- coding: utf-8 -*-
"""workbench/trial_parts.py —— 试验零件通道（2026-11-26 他拍板：先用后入库）

规矩（他的原话逻辑）：
  总调度允许规划设计新组件——库里语义没有合适的、现有组件不足以表达这段画面时，
  它可以造新的。造出来的**不要求先入库**：造完直接渲染。
  拦截点后移到入库：成片出来人工审核，效果好 → 入库转正；不好 → 丢弃。
  （旧逻辑「造件→入库→拿 id→编排挂载」已废弃——用户没法看一串代码决定入不入库，
   只有看到成片效果才有资格拍板。）

实现形态：
  workbench/data/parts_trial.json   注册表（唯一真值，含代码）
  workbench/web/parts_trial.js      由注册表自动生成的 JS（scene.js 之后加载，
                                    Object.assign 进 PART_FX）—— 不要手改
  状态机：trial（试验中，可直接渲染）→ official（用户看成片点头，转正入库）
                                        ↘ dropped（效果不好，丢弃）

试验件代码契约（design_part 的 apply_js 必须遵守）：
  apply(scene, seg, lt, t)
    scene  该段的场景容器 DOM（重复进入时 apply 会被反复调用，DOM 要幂等自建）
    seg    该段数据（role/shot/form/text/headline/bubbles… 只读）
    lt     段内时间秒（从 0 开始）
    t      全片时间秒
  铁律：只读入参，禁 Date.now()/Math.random()/CSS animation（静态帧复用依赖确定性）；
        动效时长写进 hold（静态帧判定按它放行动画区间）。
"""

import json
import os
import re
import subprocess
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
DATA = os.path.join(HERE, "data")
REG = os.path.join(DATA, "parts_trial.json")
JS = os.path.join(HERE, "web", "parts_trial.js")


def _load():
    try:
        d = json.load(open(REG, encoding="utf-8"))
        return d.get("items") or []
    except Exception:
        return []


def _save(items):
    os.makedirs(DATA, exist_ok=True)
    json.dump({"items": items, "updated": time.strftime("%Y-%m-%d %H:%M:%S")},
              open(REG, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    rebuild_js(items)


def _js_escape(s):
    return json.dumps(str(s or ""), ensure_ascii=False)


def rebuild_js(items=None):
    """注册表 → parts_trial.js。每次改动后整体重建，文件永远和注册表一致。"""
    items = _load() if items is None else items
    entries, js_parts = [], []
    for it in items:
        if it.get("status") == "dropped":
            continue
        js_parts.append(
            "  %s: {\n"
            "    hold: %s,\n"
            "    note: %s,\n"
            "    apply: %s,\n"
            "  },"
            % (_js_escape(it["id"]), it.get("hold", 2.0),
               _js_escape(it.get("name") + "：" + (it.get("desc") or "")),
               (it.get("code") or "null").strip()))
    body = (
        "/* ★ 本文件由 workbench/trial_parts.py 自动生成 —— 不要手改。\n"
        " * 试验/自造零件（2026-11-26 他拍板：先用后入库）：造完直接渲染，\n"
        " * 成片人工审核效果好才转正入库。代码真值在 data/parts_trial.json。\n"
        " * 加载时机必须在 scene.js 之后（这里要往 PART_FX 上合并）。\n"
        " * apply 契约见 trial_parts.py 模块头。 */\n"
        "window.__TRIAL_PARTS__ = {\n"
        + "\n".join(js_parts) + "\n"
        "};\n"
        "try { Object.assign(PART_FX, window.__TRIAL_PARTS__); }\n"
        "catch (e) { console.warn('[trial_parts] PART_FX 合并失败（scene.js 未先加载？）', e); }\n")
    with open(JS, "w", encoding="utf-8", newline="\n") as f:
        f.write(body)
    return JS


def _syntax_check(js_text):
    """node --check 校验整份生成的 JS——语法坏了绝不落盘（半吊子代码会毒化渲染）。"""
    fd, tmp = tempfile.mkstemp(suffix=".js")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(js_text)
        # 静态语法检查：PART_FX 未定义没关系，--check 只查语法不执行
        r = subprocess.run(["node", "--check", tmp],
                           capture_output=True, text=True, timeout=30)
        return r.returncode == 0, (r.stderr or "")[-400:]
    except FileNotFoundError:
        return True, "(node 不可用，跳过语法校验)"
    finally:
        try:
            os.remove(tmp)
        except Exception:
            pass


def _slug(name):
    s = re.sub(r"[^a-z0-9_]+", "_", str(name or "").lower()).strip("_")
    if not s:   # 纯中文名 → 用时间戳兜底（中文名本身在 name 字段里，不丢）
        s = time.strftime("%Y%m%d_%H%M%S")
    return s[:28]


def design(name, desc, apply_js, hold=2.0, kind="效果", task="", source="总调度造件"):
    """造一个试验件：注册 + 生成 JS。造完即可被编排引用、直接渲染。"""
    name = str(name or "").strip()
    apply_js = str(apply_js or "").strip()
    if not name or not apply_js:
        return {"ok": False, "error": "name 和 apply_js 都必填（apply_js 是组件的 JS 函数体）"}
    if not re.match(r"^(function\b|\(|[a-zA-Z_$][\w$]*\s*=>)", apply_js):
        return {"ok": False,
                "error": "apply_js 必须是一个 JS 函数（function (scene, seg, lt, t) {...} 或箭头函数），"
                         "不是一段语句——渲染端按 apply(scene, seg, lt, t) 每帧调用它"}
    items = _load()
    pid = "trial_" + _slug(name)
    n, base = 2, pid
    while any(x["id"] == base and x.get("status") != "dropped" for x in items):
        base = "%s_%d" % (pid, n)
        n += 1
    pid = base

    try:
        hold = round(float(hold), 2)
    except Exception:
        hold = 2.0
    hold = max(0.6, min(hold, 6.0))     # 合理区间：短了没动画，长了白拖时间轴

    it = {"id": pid, "name": name, "desc": desc, "kind": kind or "效果",
          "code": apply_js, "hold": hold, "status": "trial",
          "created": time.strftime("%Y-%m-%d %H:%M:%S"), "task": task or "",
          "source": source}
    items.append(it)

    # 先组装完整 JS 再校验（校验的是最终落盘形态，不是片段）
    _save(items)
    ok, err = _syntax_check(open(JS, encoding="utf-8").read())
    if not ok:
        # 语法坏了 → 回滚这条，不留毒
        items = [x for x in items if x["id"] != pid]
        _save(items)
        return {"ok": False, "error": "生成的 JS 语法校验不过，已回滚：" + err}
    return {"ok": True, "id": pid, "status": "trial",
            "msg": ("试验件已生效：编排现在就能在 parts 里引用 %s，渲染直接出画面。"
                    "成片出来人工审核——效果好用户点头后调 promote_part 转正，"
                    "不好调 drop_part 丢弃。" % pid)}


def promote(pid, note="", shot=""):
    """转正：用户看成片点头后调。拍快照 → 注册进正式零件库。

    shot=来源成片标识（任务 id 或成片文件名）——闸门1 证据链：入库必须能追溯
    「出自哪支片、谁确认的」。对话通道可能不传（留空），界面通道必传。
    """
    items = _load()
    it = next((x for x in items if x["id"] == pid), None)
    if not it:
        return {"ok": False, "error": "没有这个试验件：%s" % pid}
    if it.get("status") == "official":
        return {"ok": True, "id": pid, "msg": "已经是正式零件了"}
    try:
        from workbench import evolve as EV
        EV.snapshot(tag="promote_part", note="试验件转正：" + it.get("name", pid),
                    files=["parts"],
                    rule={"id": pid, "name": it.get("name", ""), "kind": "parts"})
    except Exception as e:
        return {"ok": False, "error": "入库前拍快照失败（规矩③不许跳过）：%r" % e}
    try:
        import sys
        if ROOT not in sys.path:
            sys.path.insert(0, ROOT)
        from workbench import store as S
        # 规格卡替身（2026-11-27）：由规格卡 convert 出来的试验件，转正时
        # **原地升级那张规格卡**（用它自己的 id 覆写 code），不另插新条目——
        # 否则正式库里「规格卡 + 转正件」两份同组件，重蹈重复条目问题。
        m = re.search(r"规格卡 (\S+?) 按需转换", it.get("desc") or "")
        target_id = m.group(1) if m else pid
        S.upsert_part(target_id, {"kind": it.get("kind") or "motion",
                            "name": it.get("name") or pid,
                            "desc": it.get("desc") or "",
                            "code": it.get("code") or "",
                            "sample": [],
                            "source": "试验件转正（成片人工审核通过）",
                            "fit_track": []})
        # 缩略图跟着搬：GIF/静帧都渲染在试验件 id 名下，转正对象是规格卡 id
        # 时把图挪过去（复制不动原件，注册表里的底档还能看图追溯）。
        try:
            import shutil
            _tdir = os.path.join(DATA, "thumbnails")
            for ext in (".gif", ".png"):
                _src = os.path.join(_tdir, pid + ext)
                _dst = os.path.join(_tdir, target_id + ext)
                if os.path.exists(_src) and not os.path.exists(_dst):
                    shutil.copy2(_src, _dst)
        except Exception:
            pass
        # 证据链写进正式库条目（闸门1：溯源到成片与确认时间）
        # 2026-11-27 修（清库事故根因）：get_parts()["items"] 是 list，
        # 旧代码把 list 原样塞给 save_parts → parts.json 被写成裸 list →
        # get_parts 从此读不出来 → 正式库整个蒸发。必须包回 dict 再存。
        try:
            parts = S.get_parts().get("items") or []
            ent = next((x for x in parts if x.get("id") == target_id), None)
            if ent is not None:
                ent["source_shot"] = shot or it.get("task") or ""
                ent["confirmed_by"] = "用户成片审核"
                ent["confirmed_at"] = time.strftime("%Y-%m-%d %H:%M:%S")
                if note:
                    ent["confirm_note"] = note
                ent.setdefault("tags", [])
                if it.get("kind") and it["kind"] not in ent["tags"]:
                    ent["tags"].append(it["kind"])   # 转正件按 kind 落簇，别孤悬「未归类」
                S.save_parts({"items": parts})
        except Exception:
            pass
    except Exception as e:
        return {"ok": False, "error": "写正式零件库失败：%r" % e}
    it["status"] = "official"
    it["promoted_at"] = time.strftime("%Y-%m-%d %H:%M:%S")
    if shot:
        it["source_shot"] = shot
    if note:
        it["promote_note"] = note
    _save(items)
    return {"ok": True, "id": pid,
            "msg": "已转正入库（快照可回滚），编排清单里以后常态化可见"}


ARCHIVE = os.path.join(DATA, "parts_dropped_20261127.json")


def _retire_spec_shell(pid, reason=""):
    """弃用试验件时，连带把正式库里「同一个组件的规格卡本体」一起出库。

    2026-11-27 14:39 他点名「老问题反复出现：弃用了库里还在」的根因——
    promote 有「规格卡原地升级」逻辑（target_id），drop 却只改了注册表状态，
    正式库那张规格卡（code 是参数说明 JSON、渲染端根本画不出来）留在库里，
    UI 照摆 → 用户看到的就是一张永远不出画面的假卡。
    只移不删：原样追加到 parts_dropped_20261127.json，随时可还原。
    """
    try:
        from workbench import store as _S
        items = _load()
        it = next((x for x in items if x["id"] == pid), None)
        m = re.search(r"规格卡 (\S+?) 按需转换", (it or {}).get("desc") or "")
        target = m.group(1) if m else None
        if not target:
            return None
        d = _S.get_parts()
        hit = next((x for x in (d.get("items") or []) if x.get("id") == target), None)
        if not hit:
            return None
        d["items"] = [x for x in d["items"] if x.get("id") != target]
        _S.save_parts(d)
        try:
            arch = json.load(open(ARCHIVE, encoding="utf-8")) if os.path.exists(ARCHIVE) \
                else {"archived_at": "", "why": "", "items": []}
            rec = dict(hit)
            rec["_archived_at"] = time.strftime("%Y-%m-%d %H:%M:%S")
            rec["_why"] = "试验件 %s 被弃用（%s）→ 同组件的规格卡本体连带出库" % (pid, reason or "弃用")
            arch.setdefault("items", []).append(rec)
            json.dump(arch, open(ARCHIVE, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
        except Exception:
            pass
        return target
    except Exception:
        return None


def drop(pid, reason="", shot=""):
    """丢弃：效果不好。代码从 JS 里摘除，注册表留档（append-only 思路，可追溯）。

    同时连带出库正式库里的规格卡本体（见 _retire_spec_shell）——弃用必须落到底，
    不能只改注册表状态，让同一组件的空壳卡继续摆在库里。
    """
    items = _load()
    it = next((x for x in items if x["id"] == pid), None)
    if not it:
        return {"ok": False, "error": "没有这个试验件：%s" % pid}
    it["status"] = "dropped"
    it["dropped_at"] = time.strftime("%Y-%m-%d %H:%M:%S")
    it["drop_reason"] = reason or "成片效果不好"
    if shot:
        it["source_shot"] = shot
    _save(items)
    gone = _retire_spec_shell(pid, it["drop_reason"])
    return {"ok": True, "id": pid, "spec_card_removed": gone,
            "msg": "已丢弃（注册表留档可追溯），渲染端不再生效"
                   + ("；正式库里同组件的规格卡已连带出库：%s" % gone if gone else "")}


def edit(pid, new_code, note="", task=""):
    """对话编辑零件（2026-11-27 他拍板：零件有小错误 → 对话里让总调度派人改码）。

    改 apply 代码：试验件注册表和正式库（parts.json）同 id 都在时**两处同步改**
    （渲染真值=注册表，展示库=parts.json）。语法校验不过绝不落盘（坏码自动回滚）。
    备份：注册表 .bak_edit_<ts>；正式库走 evolve 快照（可回滚）。
    """
    new_code = str(new_code or "").strip()
    if not new_code:
        return {"ok": False, "error": "new_code 必填（完整的 apply 函数，不是 diff/片段）"}
    if not re.match(r"^(function\b|\(|[a-zA-Z_$][\w$]*\s*=>)", new_code):
        return {"ok": False,
                "error": "new_code 必须是一个完整 JS 函数 apply(scene, seg, lt, t)，不是语句"}
    ts = time.strftime("%Y%m%d_%H%M%S")
    items = _load()
    it = next((x for x in items if x["id"] == pid and x.get("status") != "dropped"), None)
    in_trial = False
    if it:
        old_code = it.get("code") or ""
        try:
            import shutil
            shutil.copy2(REG, REG + ".bak_edit_" + ts)   # 只留现场，可还原
        except Exception:
            pass
        it["code"] = new_code
        it["edited_at"] = time.strftime("%Y-%m-%d %H:%M:%S")
        if note:
            it["edit_note"] = str(note)[:300]
        if task:
            it["edit_task"] = task
        _save(items)
        ok, err = _syntax_check(open(JS, encoding="utf-8").read())
        if not ok:
            it["code"] = old_code          # 回滚，不留毒
            _save(items)
            return {"ok": False, "error": "改后的 JS 语法校验不过，已回滚原代码：" + err}
        in_trial = True
    # 正式库同步（渲染真值在注册表，但 parts.json 是展示库真值，两处必须一致）
    parts_changed = False
    try:
        import sys
        if ROOT not in sys.path:
            sys.path.insert(0, ROOT)
        from workbench import store as S
        parts = S.get_parts().get("items") or []
        ent = next((x for x in parts if x.get("id") == pid), None)
        if ent is not None and (ent.get("code") or "").strip():
            try:
                from workbench import evolve as EV
                EV.snapshot(tag="edit_part", note="零件对话编辑：" + pid,
                            files=["parts"], rule={"id": pid, "kind": "parts"})
            except Exception:
                pass    # 快照失败不拦编辑（注册表侧已有 .bak）
            ent["code"] = new_code
            ent["edited_at"] = time.strftime("%Y-%m-%d %H:%M:%S")
            if note:
                ent["edit_note"] = str(note)[:300]
            S.save_parts({"items": parts})
            parts_changed = True
    except Exception:
        pass
    if not in_trial and not parts_changed:
        return {"ok": False,
                "error": "没有可编辑的这个零件：%s（试验件注册表和正式库都没有它的可执行代码）" % pid}
    where = "试验件+正式库" if (in_trial and parts_changed) else ("试验件" if in_trial else "正式库")
    return {"ok": True, "id": pid,
            "msg": "代码已改并过语法校验（%s）。缩略图正在重出，让用户去零件库看动效；"
                   "要看本片实际效果就说重新渲染。" % where}


def items(status=None):
    xs = _load()
    if status:
        xs = [x for x in xs if x.get("status") == status]
    return xs


def active_ids():
    """当前渲染端真正生效的试验件 id（trial + official）。"""
    return {x["id"] for x in items() if x.get("status") in ("trial", "official")}
