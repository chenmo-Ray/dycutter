"""ai/tools.py —— AI 的七只手（G3 规格 §4）

总调度（brain.py）不直接碰文件，只能通过这七个工具动项目 —— 保持单一真相：
  read_project   看当前状态（段数/时长/形态分布/已有产物）
  write_script   M1 写稿：语料 → 口播稿（走 script 环节的 LLM）
  ingest         M2 摄取：原始素材 → cut_proxy / matte / track
  arrange        M3 编排：稿+素材 → cut.json（走 arrange 环节的 LLM）
  render         M4 渲染：cut.json → 成片 mp4（subprocess 调 design.render）
  check_cut      M5 自检：五项判据，决定「一稿过」还是「再改一轮」
  preview        让前端播成片（不做事，只是回一个事件给 UI）

设计约定：
  - 每个工具返回 {ok, ...}，出错时 ok=False 且 error 里写清「哪一步、什么原因」
  - 重活（ingest/render）跑在 subprocess，超时给足
  - 进度通过 emit 回调往外吐（brain 转成 SSE 给前端）
  - cut.json 是唯一真相，本文件里不许有第二份时间轴逻辑
"""

import json
import os
import re
import shutil
import subprocess
import sys
import time


def _ev(level, where, msg, extra=None):
    """记一条运行时事件（总调度靠它看「最近发生了什么」）。
    记账失败绝不许拖垮主流程，所以一律吞异常。"""
    try:
        import store as _S
        _S.log_event(level, where, msg, extra)
    except Exception:
        pass

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)

PY = sys.executable

# 五项自检的阈值（G3 §4）。为什么是这些数：见规格表，改这里必须同步改文档。
CHECK_TARGET_DUR_TOL = 0.15   # 时长偏差 < 15%
CHECK_SEG_N_TOL = 0.30        # 段数偏差 < 30%
CHECK_SEG_MAX_S = 45.0        # 无超长段
CHECK_MONO_RUN = 5            # 连续 5 段同形态算单调
CHECK_PORTRAIT_LO, CHECK_PORTRAIT_HI = 0.25, 0.45  # 人像占比 25%–45%


def _read_json(path, default=None):
    if not os.path.exists(path):
        return default
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def _text_by_seg(rows, segs):
    """把转写句按时间重叠落到每一段，返回与 segs 等长的文本列表。

    转写跑在「剪定版成片」上，它的时间轴和 cut_in/cut_out 是同一条，
    所以直接按区间重叠判断即可，不需要再换算。
    """
    out = []
    for s in segs:
        a, b = float(s.get("cut_in") or 0), float(s.get("cut_out") or 0)
        out.append("".join(
            (r.get("text") or "").strip() for r in rows
            if float(r.get("end") or 0) > a + 0.01
            and float(r.get("start") or 0) < b - 0.01))
    return out


def _headline_sub(text):
    """一段口播文字 → (大字, 副行)。

    大字取首句或前 12 字（一行安全长度）；副行一律空 —— 完整文本保留在
    text（字幕层），字幕本来就是逐句显示的。审计 P2-4：原来副行截
    t[12:44]（半句话，读不通），与「副行留空、不截半句」的说明相悖。
    """
    t = (text or "").strip()
    if not t:
        return "", ""
    if len(t) <= 14:
        return t, ""
    # 有标点按首句拆，没有就取前 12 字；副行不截半句，留空
    for i, ch in enumerate(t[:20]):
        if ch in "，。、；：！？,;:!?" and i >= 4:
            return t[:i], ""
    return t[:12], ""


def resplit_by_sentences(cut, rows, max_sec=16.0, min_sec=3.0):
    """把过长的段按转写句子边界切开。返回 (新段数, 原段数)。

    为什么必须有这一步：
      粗剪只在「用户点了停顿」的地方切段。一条没点停顿的素材会整条落成一段 ——
      10 分钟的片就变成「一屏 10 分钟的字幕」，版式也没法一段一样式。
      而切点只有一个是安全的：ASR 句子的结束时间（切在字中间会截断口播）。
    源区间按段内偏移平移，so 渲染取帧仍然落在同一条剪定版上。
    """
    segs = cut.get("segments") or []
    if not segs or not rows:
        return len(segs), len(segs)
    out = []
    for s in segs:
        a = float(s.get("cut_in") or 0)
        b = float(s.get("cut_out") or 0)
        if b - a <= max_sec:
            out.append(s)
            continue
        # 段内可用的句末点（离两端至少 min_sec，免得切出碎片）
        ends = []
        for r in rows:
            e = float(r.get("end") or 0)
            if a + min_sec <= e <= b - min_sec:
                if not ends or e - ends[-1] > 0.05:
                    ends.append(e)
        if not ends:
            out.append(s)          # 段里没人声（长静音），不硬切
            continue
        cuts = [a]
        for e in ends:
            if e - cuts[-1] >= max_sec * 0.6:
                cuts.append(e)
        cuts.append(b)
        base_src = float(s.get("src_in") or a)
        for k in range(len(cuts) - 1):
            x, y = cuts[k], cuts[k + 1]
            if y - x < 0.3:
                continue
            ns = dict(s)
            ns["cut_in"] = round(x, 3)
            ns["cut_out"] = round(y, 3)
            ns["dur"] = round(y - x, 3)
            ns["src_in"] = round(base_src + (x - a), 3)
            ns["src_out"] = round(base_src + (y - a), 3)
            # 切出来的新段没有自己的文案，交给后续编排按转写重新填
            ns["text"] = ""
            ns["headline"] = ""
            ns["note"] = ""
            out.append(ns)
    for i, s in enumerate(out):
        s["i"] = i + 1      # 1 基（审计 P0-1）：与渲染段缓存 seg_00X 对齐，0 基会错位
    cut["segments"] = out
    return len(out), len(segs)


def _salvage_json(s: str) -> str:
    """从一段可能夹着废话/截断的文本里捞出最后一个完整的 JSON 对象。

    为什么需要：方舟 plan 渠道的推理模型会把答案写进 reasoning_content，
    content 有时为空、有时半截（2026-11-25 实测 glm-5.3 一次思考 9717 token，
    completion 10329，content 被 max_tokens 挤到空）。这时候干等重试没用，
    答案往往就在思维链末尾那一坨 JSON 里。从后往前找第一个能解析的对象。
    """
    s = s or ""
    i = s.rfind("{")
    tries = 0
    while i >= 0 and tries < 40:
        try:
            d = json.loads(s[i:])
            if isinstance(d, dict) and (d.get("segments") or d.get("items")):
                return json.dumps(d, ensure_ascii=False)
        except Exception:
            pass
        i = s.rfind("{", 0, i)
        tries += 1
    return ""


def _read_asr_rows(proj):
    """找任务里的转写结果，返回 [{start,end,text}]。

    路径按可靠性排序：粗剪产出的固定落在 _asr/，历史任务可能在 voice/ 或素材旁边。
    找不到就返回空列表 —— 由调用方决定怎么说人话，这里不抛异常。
    """
    for rel in ("_asr/segments.json", "voice/segments.json",
                "cut_proxy.segments.json", "segments.json"):
        p = os.path.join(proj, rel)
        d = _read_json(p)
        if d and (d.get("segments") or []):
            return d["segments"]
    return []


def _run(cmd, cwd=ROOT, timeout=3600, on_line=None):
    """跑 subprocess，实时把 stdout 按行吐给 on_line（渲染进度用）。

    返回 (returncode, last_lines)。子进程的输出永远是真相，
    这里只做转发和截尾，不做任何解释。
    """
    proc = subprocess.Popen(
        cmd, cwd=cwd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
        text=True, encoding="utf-8", errors="replace",
    )
    tail, n = [], 0
    for line in proc.stdout:
        line = line.rstrip()
        if not line:
            continue
        n += 1
        tail.append(line)
        if len(tail) > 30:
            tail.pop(0)
        if on_line:
            on_line(line)
    proc.wait(timeout=timeout)
    return proc.returncode, tail


class Tools:
    """绑定一个项目目录的七个工具。brain.py 每个会话建一个实例。"""

    def __init__(self, project: str, emit=None):
        # ★ 允许 project=None：没有当前任务时用户仍可以问「现在能干什么」，
        #   那是答疑，不该因为没任务就崩掉整轮对话。
        #   原来这里直接 os.path.abspath(None) → TypeError: expected str，
        #   前端只看到一条 dispatch fail，人却不知道为什么。
        self.project = os.path.abspath(project) if project else None
        self.emit = emit or (lambda kind, data=None: None)
        self._preview_url = None

    def _rec(self, stage, state, outputs=None, note=""):
        """交接契约·施工进度表（P0-2，2026-11-30 拍板）：工种收工必记账。
        brain 派活只递 task_state.json 路径不递内容；worker 之间传成果靠文件。
        永不抛异常——记账失败不能弄死生产。"""
        try:
            from ai import contract as CT
            CT.record(self.project, stage, state, outputs=outputs, note=note)
        except Exception:
            pass

    def _run_prep(self, role, task, note_file, system_extra=""):
        """P0-3 架构改形（A2 手脚授权）：工种前置小循环。

        干活前让工种带着岗位工具箱自己跑一轮（查库/读任务/造试验件），
        工作笔记落成 <note_file>（阶段文件），返回给工种函数注入主 prompt。
        回落保护（A3 保险丝）：小循环失败/岗位没配工具箱 → 返回 None，
        旧的单次调用路径原样跑——生产绝不因新机制卡死。永不抛异常。"""
        try:
            from ai import worker as WK
            wl, _ = WK.whitelist_of(role)
            if not wl:
                return None
            r = WK.run_job(role, self, task, project=self.project,
                           emit=self.emit, system_extra=system_extra)
            if not r.get("ok") or not (r.get("note") or "").strip():
                self.emit("log", {"step": role, "line":
                           "工种手脚阶段没跑成（%s），按旧路径直接干" % (r.get("error") or "无笔记")[:80]})
                return None
            import time as _t
            doc = {"role": role, "ts": _t.strftime("%Y-%m-%d %H:%M:%S"),
                   "note": r["note"],
                   "steps": r.get("steps", 0),
                   "used_tools": r.get("used_tools") or [],
                   "denied": r.get("denied") or [],
                   "loop_error": r.get("error") or ""}
            path = os.path.join(self.project, note_file)
            with open(path, "w", encoding="utf-8") as f:
                json.dump(doc, f, ensure_ascii=False, indent=1)
            self.emit("log", {"step": role, "line":
                       "工种手脚阶段完成：%d 步，用了 %s%s" % (
                           doc["steps"],
                           "、".join(doc["used_tools"]) or "没调工具",
                           ("；笔记已存 %s" % note_file))})
            return doc
        except Exception:
            return None

    def has_project(self) -> bool:
        return bool(self.project) and os.path.isdir(self.project)

    def _need_project(self, what: str) -> str:
        """工具入口统一前置检查。没任务就抛人话，别让下游 join(None) 崩。"""
        if not self.has_project():
            raise RuntimeError(
                f"现在没有当前任务，没法{what}。先建一个任务"
                f"（对话里说「做一条关于××的片子」，或点左上角新建）。")
        return self.project

    def peek_library(self, kind: str = "parts"):
        """只读查库菜单（P0-3 worker 手脚：编排/写稿/分镜小循环用）。

        之前查库只能走 prompt 注入（库内容由工种函数预先拼进 prompt），
        worker 小循环里模型没法"自己想看的时候看一眼"。这个工具补上。
        只读、无副作用、返回菜单文本，不改任何库数据。"""
        kind = (kind or "parts").strip().lower()
        try:
            if kind == "parts":
                from ai import knowledge as KB
                block, ok_ids = KB.parts_prompt()
                return {"ok": True, "kind": kind,
                        "renderable_ids": ok_ids,
                        "menu": (block or "（零件库空）")[:3000]}
            if kind == "styles":
                from ai import knowledge as KB
                return {"ok": True, "kind": kind,
                        "menu": (KB.styles_prompt() or "（模板清单空）")[:3000]}
            if kind == "script_rules":
                from ai import knowledge as KB
                block, n = KB.script_rules_prompt(None)
                return {"ok": True, "kind": kind, "rules_total": n,
                        "menu": (block or "（文案规则库空）")[:3000]}
            if kind == "assets":
                from ai import asset_index as AIX
                menu = AIX.menu(stage="visual", max_n=24)
                return {"ok": True, "kind": kind,
                        "menu": (menu or "（资产库空）")[:3000]}
            return {"ok": False, "error": "kind 只认 parts/styles/script_rules/assets，收到 %r" % kind}
        except Exception as e:
            return {"ok": False, "error": "查库失败：%r" % str(e)[:150]}

    # ── 配方库手脚（S5：编排工按语境挑卡，2026-11-30 他确认原型口径）──
    def recipes_search(self, query: str, category: str = "", top_k: int = 5):
        """配方库语义检索（向量+关键词混合）。返回卡名/一句话/类别/来源。"""
        try:
            from ai import recipes as RC
            results = RC.search(query, category=category or None, top_k=int(top_k))
            via = (results[0].get("via") if results else None)
            return {"ok": True, "via": via,
                    "hits": [{"id": h["id"], "一句话": h.get("one_liner") or h.get("one_line", ""),
                              "类别": h.get("category", ""), "score": h.get("score")}
                             for h in (results or [])]}
        except Exception as e:
            return {"ok": False, "error": "配方检索失败：%r" % str(e)[:150]}

    def recipes_read(self, card_id: str):
        """读配方卡全文（交接契约口径：给路径回读原件，不收二手转述）。"""
        try:
            from ai import recipes as RC
            full = RC.read_full((card_id or "").strip())
            if not full:
                return {"ok": False, "error": "卡不存在：%s" % card_id}
            return {"ok": True, "file": full["file"], "text": full["text"][:6000]}
        except Exception as e:
            return {"ok": False, "error": "读卡失败：%r" % str(e)[:150]}

    # ══════════════ S12 配方卡 trial 闸门（2026-12-01，方案 8.5/#15） ══════════════
    def recipe_trial(self, action: str = "list", name: str = "",
                     rename: str = "", note: str = ""):
        """配方卡 trial 状态机。对标反拆/文案蒸馏产 trial 卡自动入配方库
        （货架），生产可检索可选用；**拦截点在转正**——本片成片里用到
        的 trial 卡出现在成片确认卡，用户拍板后你执行：
          action=list     看 trial 卡清单（id/类别/一句话）
          action=promote  转正（用户点头；rename 可顺带改名，note 记缘由）
          action=drop     弃用（成片效果不好/连续差评；货架摘下可追溯）
        转正/弃用都自动记经验账（好评账/差评账，编排 digest 会消费）。"""
        self.emit("step", {"step": "recipe_trial", "state": "run"})
        try:
            from ai import recipes as RC
            from ai import experience as EX
            if action == "list":
                cards = RC.trial_cards()
                r = {"ok": True, "trial_n": len(cards),
                     "cards": [{"id": c["id"], "category": c["category"],
                                "one_liner": c.get("one_liner", ""),
                                "file": c.get("file", "")} for c in cards]}
            elif action == "promote":
                if not name:
                    return {"ok": False, "error": "promote 需要 name（卡名）"}
                r = RC.promote(name.strip(), rename=rename.strip(), note=note)
                if r.get("ok"):
                    EX.log("recipe_promote", task=self.project or "",
                           subject=r.get("id") or name, verdict="good",
                           note=note or "成片确认卡转正", ctx={"renamed": r.get("renamed")})
                    from ai import curator as CU
                    if self.project:
                        CU.run_async(os.path.basename(self.project))
            elif action == "drop":
                if not name:
                    return {"ok": False, "error": "drop 需要 name（卡名）"}
                r = RC.drop(name.strip(), note=note)
                if r.get("ok"):
                    EX.log("recipe_drop", task=self.project or "",
                           subject=name.strip(), verdict="bad",
                           note=note or "成片效果不好（用户拍板）")
                    from ai import curator as CU
                    if self.project:
                        CU.run_async(os.path.basename(self.project))
            else:
                return {"ok": False, "error": "未知 action: %s（list/promote/drop）" % action}
            self.emit("step", {"step": "recipe_trial",
                               "state": "done" if r.get("ok") else "fail",
                               "info": "配方卡 %s" % action})
            return r
        except Exception as e:
            self.emit("step", {"step": "recipe_trial", "state": "fail",
                               "error": str(e)[:200]})
            return {"ok": False, "error": "配方卡操作失败：%r" % str(e)[:200]}

    def curator_run(self, task: str):
        """Curator 岗手动跑一轮（P2，2026-12-02）。promote/drop 后已自动跑；
        本口只在补跑/复盘历史任务时用。同步执行（手动跑就该等结果）。"""
        task = str(task or "").strip()
        if not task:
            return {"ok": False, "error": "缺 task（任务 id）"}
        self.emit("step", {"step": "curator", "state": "run"})
        try:
            from ai import curator as CU
            r = CU.run(task)
            self.emit("step", {"step": "curator",
                               "state": "done" if r.get("ok") else "fail",
                               "info": "补记%d 追加%d 并入%d%s" % (
                                   len(r.get("updates") or []),
                                   len(r.get("added") or []),
                                   len(r.get("merged") or []),
                                   ("；" + r["note"]) if r.get("note") else
                                   ("；" + r["error"]) if r.get("error") else "")})
            return r
        except Exception as e:
            self.emit("step", {"step": "curator", "state": "fail", "error": str(e)[:200]})
            return {"ok": False, "error": "Curator 失败：%r" % str(e)[:200]}

    def page_write(self, filename: str, html: str):
        """S7 实现工写逐镜实现页。只准写进任务目录 pages/（路径白名单，
        单层文件名，防越界写别处）。"""
        name = os.path.basename((filename or "").strip())
        if not name.endswith(".html") or not re.match(r"^[A-Za-z0-9_\-]+\.html$", name):
            return {"ok": False, "error": "文件名不合法：只准 pages/ 下单层 "
                                          "英数_-.html（如 shot_01.html）"}
        d = os.path.join(self.project, "pages")
        os.makedirs(d, exist_ok=True)
        p = os.path.join(d, name)
        body = html or ""
        with open(p, "w", encoding="utf-8") as f:
            f.write(body)
        return {"ok": True, "file": "pages/" + name,
                "bytes": len(body.encode("utf-8")),
                "has_seek": "__seek" in body, "has_ready": "__READY__" in body}

    # ── 内部 ──
    def _cut(self):
        return _read_json(os.path.join(self.project, "cut.json")) or {}

    def _latest_film(self):
        """任务目录里最新的成片 mp4（对位率测量输入；无就 None）。"""
        import glob as _g
        cands = [p for p in _g.glob(os.path.join(self.project, "*.mp4"))
                 if not os.path.basename(p).startswith("cut_proxy")]
        return max(cands, key=os.path.getmtime) if cands else None

    def _segs(self):
        return self._cut().get("segments") or []

    def _llm(self, role):
        from ai import llm as L
        o = L.get(role)
        # think_budget：调用方给的推理预算上限。
        # 「照单改」这类活模型会一路想到底（实测 4.9 万字，正文被挤空），
        # 但普通编排需要它多想想，所以默认不动，只在具体环节按需收紧。
        b = getattr(self, "think_budget", None)
        if b and not o.cfg.get("thinking"):
            o.cfg["thinking"] = {"type": "enabled", "budget_tokens": int(b)}
        return o

    def _emit_render_line(self, line):
        """从 design.render 的 stdout 里抠进度行，转成进度事件。

        render.py 的输出格式没有约定，只能宽松匹配：
        [segs x/y] 这类「x/y」都算进度；不匹配就当日志行转发。
        """
        m = re.search(r"(\d+)\s*/\s*(\d+)", line)
        if m:
            self.emit("progress", {"step": "render", "done": int(m.group(1)),
                                   "total": int(m.group(2)), "line": line})
        else:
            self.emit("log", {"step": "render", "line": line})

    # ══════════════ 1. read_project ══════════════
    def read_project(self):
        cut = self._cut()
        segs = cut.get("segments") or []
        forms = {}
        for s in segs:
            forms[s.get("form", "full")] = forms.get(s.get("form", "full"), 0) + 1
        assets = []
        adir = os.path.join(self.project, "assets")
        if os.path.isdir(adir):
            assets = [f for f in os.listdir(adir)
                      if os.path.splitext(f)[1].lower() in (".png", ".jpg", ".mp4")]
        out = {
            "ok": True, "project": self.project,
            "total": cut.get("total", 0),
            "seg_n": len(segs),
            "chapter_n": len(cut.get("chapters") or []),
            "forms": forms,
            "has_matte": os.path.exists(os.path.join(self.project, "matte.json")),
            "has_track": os.path.exists(os.path.join(self.project, "track.json")),
            "has_proxy": os.path.exists(os.path.join(self.project, "cut_proxy.mp4")),
            "has_alpha": os.path.exists(os.path.join(self.project, "cut_alpha.webm")),
            "has_render": os.path.exists(os.path.join(self.project, "film_0_80.mp4")),
            "assets_n": len(assets),
            "segs_head": segs[:3],   # 给调度看几段找感觉，不给全量省 token
        }
        # 上次渲染产物（可能叫别的名字，扫 mp4 里最大的）
        if not out["has_render"]:
            mp4s = []
            for f in os.listdir(self.project) if os.path.isdir(self.project) else []:
                if f.endswith(".mp4") and f != "cut_proxy.mp4":
                    p = os.path.join(self.project, f)
                    mp4s.append((os.path.getmtime(p), p))
            if mp4s:
                out["last_render"] = sorted(mp4s)[-1][1]
        return out

    # ══════════════ 2. write_script ══════════════
    def write_script(self, topic: str, corpus: str = "", target_sec: float = 480,
                     rules=None):
        """写口播稿。产出去哪：

        script.json 放进项目目录，字段和 cut.json 的 segment 对齐
        （role/shot/text/headline/kicker/accent），arrange 直接吃。
        语料是转写文本时传 corpus；没有就纯靠 topic 生成。
        rules：按这条视频语境挑的文案规则 id 数组（2026-11-27 拍板：规则无挂载
        门槛，选哪些是 AI 的事——你不挑就全库摘要菜单+短规则全文兜底）。
        """
        self.emit("step", {"step": "script", "state": "run"})
        try:
            from ai import knowledge as KB
            llm = self._llm("script")
            # ★ P0-3 工种手脚阶段（2026-11-30 拍板）：写稿前先跑小循环——
            #   写稿工自己查规则库挑规则（CEO 没传 rules 时由工种自选，规则
            #   选择权本来就是 AI 的事，现在下放到离活最近的工种）、写写作要点。
            #   失败回落：_run_prep 返回 None 就按旧路径走，生产不卡死。
            prep = self._run_prep(
                "script",
                task=(
                    "任务目录：%s\n"
                    "要写的视频主题：%s\n目标时长：约 %.0f 秒\n%s"
                    "你的活（写作前侦察，最多几轮就收工）：\n"
                    "1. peek_library(script_rules) 看一遍文案规则库，挑 2-4 条"
                    "适合这个主题的规则 id；库里没有合适的就明说「不挑」。\n"
                    "2. 交工作笔记，第一行必须是规则清单，格式：\n"
                    "   RULES: sr_xxx, sr_yyy   （不挑就写 RULES: none）\n"
                    "   后面写：主题理解一句话 + 3 条写作要点 + 缺什么材料。"
                ) % (self.project, topic, target_sec,
                     ("原始语料会随主任务给写稿模型，你不用复述。\n") if corpus else ""),
                note_file="script_prep.json")
            if prep and not rules:
                # 工种自选规则（CEO 没指定时）
                import re as _re
                m = _re.search(r"RULES\s*[:：]\s*(.+)",
                               (prep.get("note") or ""), _re.I)
                if m:
                    cand = [x.strip() for x in _re.split("[,，、;；]", m.group(1))
                            if x.strip().startswith("sr_")]
                    if cand:
                        rules = cand[:4]
                        self.emit("log", {"step": "script", "line":
                                   "写稿工自选规则 %d 条：%s" % (len(cand), "、".join(cand))})
            prompt = (
                f"写一条口播视频的完整口播稿。主题：{topic}\n"
                f"目标时长 {target_sec:.0f} 秒左右（按 4.4 字/秒算字数）。\n"
            )
            if prep:
                prompt += ("\n【工种侦察笔记】（写稿工自己的前置手脚产出，"
                           "阶段文件 script_prep.json）\n"
                           + (prep["note"] or "")[:900] + "\n")
            if corpus:
                prompt += f"以下是原始语料（转写/笔记），改写成正式口播稿，保留事实、去掉口语废话：\n{corpus}\n"
            # ★ 文案规则库接进来（2026-11-24 修孤岛；2026-11-27 弃挂载门槛）：
            #   规则选择权在 AI——总调度按语境挑（rules 参数）或 worker 拿全库
            #   菜单自行取用；用户只提需求，不再管开关。
            rules_block, rules_n = KB.script_rules_prompt(rules)
            if rules_block:
                prompt += rules_block
            else:
                prompt += ("\n（文案规则库是空的：这次按通用口播写法写。）\n")
            prompt += (
                "\n严格只输出 JSON（不要 markdown 代码块、不要解释）：\n"
                '{"title": "视频标题", "segments": [{"role": "hook|twist|context|'
                'feature|material|proof|season|cta", "purpose": "一句话：这一段交代什么/'
                '在片子里起什么作用", "text": "这一段口播文字"}]}\n'
                "\n★ segments 就是「文案分镜」（2026-11-27 他拍板，13:25 补强）：\n"
                "**段落 = 语义块，不是句子**。一个段落讲一个观点/一件事/一层意思，\n"
                "由多个句子组成，段内所有句子共同完成同一个表达任务；\n"
                "按语义+上下文分段：相邻内容同属一件事就必须合进同一段，\n"
                "**严禁把一个观点拆成相邻两段**。自检法：如果一段念出来只有一两句话、\n"
                "删掉段界前后读起来毫无断层感，就是切太碎了，合并它。\n"
                "**段数跟时长基本无关，只跟内容结构有关**（2026-11-27 13:39 他拍板）：\n"
                "一篇讲得清楚的口播通常就是 **4~7 段**——5 分钟的片是 4~7 段，\n"
                "10 分钟的片**还是 4~7 段**，变长的是每段（长视频一段可以讲 1~2 分钟），\n"
                "不是段数。想加段数=想多塞主题，先问内容是否真撑得起一个独立语义块；\n"
                "开头第一段必须是 hook。段内句子不限长（后面会按字数算每段预计时长，\n"
                "也会按音视频实打时间戳）。\n"
                "\n★★ 职责边界（2026-11-27 他拍板）：**你只出纯口播文案**。画面设计\n"
                "（屏幕大字/小标签/强调词/版式/配色/组件）不是这一步的事，由后面\n"
                "的分镜阶段按语义决定。所以：稿子 text 里和 JSON 里**都不许出现**\n"
                "「屏幕大字」「开场大字」「大标题」「画面」这类制作词汇——能直接念\n"
                "出来的话才叫口播稿，念不出来的标注一律不要。"
            )
            r = llm.chat([{"role": "user", "content": prompt}], json_mode=True)
            txt = (r.get("text") or "").strip()
            # 容错：模型偶尔会包 ```json ```，剥掉再解析
            txt = re.sub(r"^```(?:json)?\s*|\s*```$", "", txt, flags=re.S)
            doc = json.loads(txt)
            if not doc.get("segments"):
                raise ValueError("稿子里没有 segments")
            chars = sum(len(s.get("text", "")) for s in doc["segments"])
            est = chars / 4.4
            # ★ 文案分镜机械后处理（2026-11-27 他拍板）：每段 = 一个分镜，
            #   预计时长按字数机械算（4.4 字/秒），不靠模型自觉。
            for s in doc["segments"]:
                s["est_sec"] = round(len(s.get("text", "")) / 4.4, 1)
            path = os.path.join(self.project, "script.json")
            with open(path, "w", encoding="utf-8") as f:
                json.dump(doc, f, ensure_ascii=False, indent=1)
            # ★ 同时落一份**给人读的稿子**（2026-11-24 用户要求）：
            #   「口播脚本文案应该按照人类的阅读习惯，不应该采用代码的方式写」
            #   script.json 是给 arrange 吃的机读格式，带花括号和字段名，人看着费劲。
            #   所以另出一份 script.md：标题 + 每段小标题 + 正文段落，就是正常文稿的样子。
            try:
                with open(os.path.join(self.project, "script.md"), "w",
                          encoding="utf-8") as f:
                    f.write(script_markdown(doc, chars, est))
            except Exception:
                pass        # md 写失败不影响主流程，json 才是下游要的
            self.emit("step", {"step": "script", "state": "done",
                               "info": f"文案分镜 {len(doc['segments'])} 段 · {chars} 字 · 预估 {est:.0f}s"})
            # ★ 时间戳对齐（2026-11-27 他拍板）：有音频/视频的路线要多一步——
            #   结合音视频实打时间戳。写完稿立刻自动跑（素材不在就只记预估，
            #   素材后到可随时调 align_script 补打点）。
            try:
                from ai import align as AL
                ar = AL.align_script(self.project)
                if ar.get("ok") and ar.get("aligned"):
                    self.emit("step", {"step": "align", "state": "done",
                                       "info": "已按音视频给 %d 段打时间戳（%s）"
                                               % (ar["aligned"], ar.get("via", ""))})
            except Exception:
                pass        # 对齐失败不拦写稿：预估时长已够编排起步
            self._rec("script", "done",
                      outputs=[path, os.path.join(self.project, "script.md")],
                      note="%d段 %d字 预估%.0fs" % (len(doc["segments"]), chars, est))
            return {"ok": True, "path": path, "seg_n": len(doc["segments"]),
                    "chars": chars, "est_sec": round(est, 1),
                    "title": doc.get("title", ""),
                    "rules_selected": list(rules or []),
                    "rules_used": rules_n}
        except Exception as e:
            self.emit("step", {"step": "script", "state": "fail", "error": str(e)[:200]})
            self._rec("script", "fail", note=str(e)[:120])
            return {"ok": False, "error": f"写稿失败：{e!r}"[:300]}

    # ══════════════ 3. ingest ══════════════
    def ingest(self, source: str = None):
        """M2：原始素材 → 可剪辑的剪定版。

        剪定版来源（S11 起）：真人口播素材先跑 roughcut（plan→用户拍板→build）
        自动产出 cut_proxy.mp4——「人工准备素材」的时代结束。本工具只做
        「检查 + 补抠像/轨迹」，不再负责产剪定版。
        """
        self.emit("step", {"step": "ingest", "state": "run"})
        try:
            proj = self.project
            proxy = os.path.join(proj, "cut_proxy.mp4")
            if not os.path.exists(proxy):
                return {"ok": False, "error":
                        "项目里没有 cut_proxy.mp4 —— 剪定版要先用 design/cutlist 生成（人工准备素材这一步还没自动化）"}
            # 缺 matte 就补：抠像 profile 决定人像能不能进成片
            matte_ok = os.path.exists(os.path.join(proj, "matte.json"))
            if not matte_ok:
                rc, tail = _run([PY, "-m", "design.matte", proxy, "--project", proj])
                if rc != 0:
                    return {"ok": False, "error": f"抠像失败：{'; '.join(tail[-3:])}"}
                matte_ok = True
            track_ok = os.path.exists(os.path.join(proj, "track.json"))
            # 产出一个 alpha 预览（有 matte 才有意义）
            alpha_ok = os.path.exists(os.path.join(proj, "cut_alpha.webm"))
            d = {"ok": True, "matte_ok": matte_ok, "track_ok": track_ok,
                 "alpha_ok": alpha_ok}
            self.emit("step", {"step": "ingest", "state": "done", "info": json.dumps(d, ensure_ascii=False)})
            self._rec("ingest", "done",
                      outputs=[os.path.join(self.project, "cut_proxy.mp4")],
                      note="抠像%d 轨迹%d alpha%d" % (matte_ok, track_ok, alpha_ok))
            return d
        except Exception as e:
            self.emit("step", {"step": "ingest", "state": "fail", "error": str(e)[:200]})
            return {"ok": False, "error": f"摄取失败：{e!r}"[:300]}

    # ══════════════ 3.4 roughcut（S11 粗剪工，2026-12-01） ══════════════
    def roughcut(self, action: str = "plan", source: str = ""):
        """S11 粗剪工：真人口播素材 → 统一 JSON 时间线 → 剪定版。

        口径（他 23:05-23:16 三次修正）：剪辑真值=素材实际说的话（ASR），
        稿子只做参考；口令重拍（停顿→「321开始」→停顿→重读）由 worker
        从转写里识别；LLM 只打标签不写时间戳，切点由代码按停顿合成。

        action=plan  对齐+出取舍建议（roughcut_plan.json，status=pending）。
                     结果里 preview（保留段一览）/missing_script（稿子有素材
                     没有）/extra_content（即兴新增）/script_deviation（拍摄
                     大幅跑偏）都要人话转告用户，等他拍板——**不许自作主张
                     直接 build**（拍板卡点，编排确认两模式同款纪律）。
        action=build 用户拍板后执行：keeps → cut_proxy.mp4（剪定版）。
                     之后接 ingest → align_script（ASR 跑剪定版=文案真值）。
        source       素材路径（plan 必须给；build 不用）。"""
        self.emit("step", {"step": "roughcut", "state": "run"})
        try:
            from ai import roughcut_ai as RC
            if action == "build":
                r = RC.build(self.project)
                if r.get("ok"):
                    self._rec("roughcut", "done",
                              outputs=[r.get("proxy")],
                              note="剪定版 %.2fs（保留 %d 段，漂移 %+.3f）"
                                   % (r.get("total") or 0, r.get("keep_n") or 0,
                                      r.get("drift") or 0))
                    self.emit("step", {"step": "roughcut", "state": "done",
                                       "info": "剪定版已出 cut_proxy.mp4"})
                return r
            # plan（默认）
            if not source:
                return {"ok": False,
                        "error": "plan 需要素材路径 source（用户把素材丢进对话时"
                                 "会带路径；没有就问他要）"}
            lm = self._llm("arrange")      # 岗位复用：对齐判断型
            r = RC.plan(self.project, source, lm)
            if r.get("ok"):
                self._rec("roughcut", "done",
                          outputs=[r.get("plan")],
                          note="粗剪建议 %d 段 %.1fs→%.1fs（等拍板）"
                               % (r.get("keep_n") or 0, r.get("dur_before") or 0,
                                  r.get("dur_after") or 0))
                self.emit("step", {"step": "roughcut", "state": "done",
                                   "info": "粗剪建议已出（%d 段，等用户拍板）"
                                           % (r.get("keep_n") or 0)})
            else:
                self._rec("roughcut", "fail", note=str(r.get("error", ""))[:120])
                self.emit("step", {"step": "roughcut", "state": "fail",
                                   "error": str(r.get("error", ""))[:200]})
            return r
        except Exception as e:
            self.emit("step", {"step": "roughcut", "state": "fail",
                               "error": str(e)[:200]})
            return {"ok": False, "error": f"粗剪失败：{e!r}"[:300]}

    # ══════════════ 3.5 storyboard（分镜设计稿） ══════════════
    def storyboard(self):
        """P2 分镜确认制：script.json → 逐镜设计稿（大白话）→ 等用户拍板。
        生成是 AI 的活，拍板是用户的活——这里只负责生成，确认走前端看板。"""
        self.emit("step", {"step": "storyboard", "state": "run"})
        try:
            from ai import llm as L
            from ai import storyboard as SB
            try:
                lm = self._llm("storyboard")   # 2026-11-27 立岗：分镜是独立岗位，不再借文案模型
            except Exception:
                lm = self._llm("script")       # 老配置文件没有 storyboard 岗时兜底
            # ★ P0-3 工种手脚阶段（2026-11-30 拍板）：分镜前先跑小循环——
            #   分镜工读稿子逐段原文 + 查库，写画面构想笔记（storyboard_prep.json），
            #   generate() 检测到该文件会自动注入。失败回落：没有笔记照旧跑。
            try:
                _segs = (json.load(open(os.path.join(self.project, "script.json"),
                                        encoding="utf-8")).get("segments") or [])
                _lines = "\n".join("%d. %s" % (i + 1, (s.get("text") or "")[:80])
                                   for i, s in enumerate(_segs))
                self._run_prep(
                    "storyboard",
                    task=("任务目录：%s\n稿子逐段原文：\n%s\n\n"
                          "你的活（分镜前侦察）：\n"
                          "1. peek_library(parts) 看可渲染零件；peek_library(assets) "
                          "看写法规范资产；\n"
                          "2. 对重点段（开场钩子/核心实证/收尾）各想一个画面构想，"
                          "写明用什么镜头形态、什么零件 id 或自造什么；\n"
                          "3. 交工作笔记：逐条构想 + 全片统一视觉基调一句话。"
                          ) % (self.project, _lines[:4000]),
                    note_file="storyboard_prep.json")
            except Exception:
                pass
            r = SB.generate(self.project, lm)
            if r.get("ok"):
                self.emit("step", {"step": "storyboard", "state": "done",
                                   "info": "分镜 %d 镜 · 已推送「分镜」看板等用户确认"
                                           % r.get("shot_n", 0)})
                self._rec("storyboard", "done",
                          outputs=[os.path.join(self.project, "storyboard.json")],
                          note="%d镜 等用户确认" % r.get("shot_n", 0))
            else:
                self._rec("storyboard", "fail", note=str(r.get("error", ""))[:120])
                self.emit("step", {"step": "storyboard", "state": "fail",
                                   "error": str(r.get("error", ""))[:200]})
            return r
        except Exception as e:
            self.emit("step", {"step": "storyboard", "state": "fail",
                               "error": str(e)[:200]})
            return {"ok": False, "error": f"分镜稿失败：{e!r}"[:300]}

    # ══════════════ 3.6 align_script（文案分镜时间戳） ══════════════
    def align_script(self, force: bool = False):
        """文案分镜 × 音视频 → 每段 t_start/t_end（2026-11-27 他拍板）。

        写稿时自动跑过一次；用户后补了音频/视频（素材到位）时再调它补打点。
        纯文案路线没有真实时间轴，只保留预估——不是失败。"""
        self.emit("step", {"step": "align", "state": "run"})
        try:
            from ai import align as AL
            r = AL.align_script(self.project, force=bool(force))
            if r.get("ok"):
                self.emit("step", {"step": "align", "state": "done",
                                   "info": ("已给 %d 段打时间戳（%s · %s）"
                                            % (r.get("aligned", 0),
                                               r.get("method", ""),
                                               r.get("via", "")))
                                   if r.get("aligned")
                                   else "没有音视频，暂只有预估时长"})
            else:
                self.emit("step", {"step": "align", "state": "fail",
                                   "error": str(r.get("error", ""))[:200]})
            return r
        except Exception as e:
            self.emit("step", {"step": "align", "state": "fail",
                               "error": str(e)[:200]})
            return {"ok": False, "error": f"时间戳对齐失败：{e!r}"[:300]}

    # ══════════════ 3.8 fetch_media（联网找料） ══════════════
    def fetch_media(self, query: str, kind: str = "icon", pick: str = "",
                    save_name: str = "", page_url: str = "", selector: str = "",
                    color: str = ""):
        """联网找料（他 2026-11-27 拍板）：库里没有的真 logo/图片，全网找回来。
        产物落 <任务>/assets_web/，编排当图层直接引用。"""
        self.emit("step", {"step": "fetch_media", "state": "run"})
        try:
            from ai import fetch_media as FM
            dest = os.path.join(self.project, "assets_web")
            r = FM.fetch(query, kind, dest, save_name=save_name, pick=pick,
                         color=color)
            if r.get("ok") and (r.get("path") or r.get("via")):
                # 下载/截图成功
                url = "/t/%s/%s" % (os.path.basename(self.project.rstrip("/\\")),
                                    os.path.basename(r["path"]))
                r["url"] = url
                r["note"] = "已落盘任务素材区，编排可直接引用该图层"
                self.emit("step", {"step": "fetch_media", "state": "done",
                                   "info": "已取回 %s" % os.path.basename(r["path"])})
            elif r.get("ok") and r.get("icons"):
                r["note"] = "这是候选清单：挑语境最合的，把它的 id 传 pick 再调一次落盘"
            elif r.get("ok") and r.get("results"):
                r["note"] = "这是候选清单：挑最合的把 image URL 传 pick 再调一次落盘"
            else:
                self.emit("step", {"step": "fetch_media", "state": "fail",
                                   "error": str(r.get("error", ""))[:200]})
            return r
        except Exception as e:
            self.emit("step", {"step": "fetch_media", "state": "fail",
                               "error": str(e)[:200]})
            return {"ok": False, "error": f"联网找料失败：{e!r}"[:300]}

    # ══════════════ 3.9 select_bgm（音乐音效岗，2026-11-27 立岗） ══════════════
    def select_bgm(self):
        """曲库选 BGM + 测 BPM 节拍 → music.json。渲染自动混音（18% 垫人声），
        编排自动拿节拍做卡点锚。曲库空了会如实告知，不许瞎编。"""
        self.emit("step", {"step": "music", "state": "run"})
        try:
            from ai import music as MU
            llm = self._llm("music")
            r = MU.select_bgm(self.project, llm)
            if r.get("ok"):
                info = "%s（%s）" % (r["track"], r.get("mood") or "按稿选的")
                if r.get("bpm"):
                    info += " · BPM≈%s · %d 个节拍点" % (r["bpm"], r.get("n_beats") or 0)
                self.emit("step", {"step": "music", "state": "done", "info": info})
            else:
                self.emit("step", {"step": "music", "state": "fail",
                                   "error": str(r.get("error", ""))[:200]})
            return r
        except Exception as e:
            self.emit("step", {"step": "music", "state": "fail", "error": str(e)[:200]})
            return {"ok": False, "error": f"选配乐失败：{e!r}"[:300]}

    # ══════════════ 3.10 make_cover（封面图岗，2026-11-27 立岗） ══════════════
    def make_cover(self):
        """出抖音封面 1080×1440：成片抽帧打底 + LLM 封面三件套 + 大字版式截图。
        产物 cover/cover.png，发片面板直接用。"""
        self.emit("step", {"step": "cover", "state": "run"})
        try:
            from ai import cover as CV
            llm = self._llm("cover")
            r = CV.make_cover(self.project, llm)
            if r.get("ok"):
                self.emit("step", {"step": "cover", "state": "done",
                                   "info": "封面已出（%s）：主标题「%s」"
                                           % (r.get("base", ""),
                                              (r.get("copy") or {}).get("headline", ""))})
            else:
                self.emit("step", {"step": "cover", "state": "fail",
                                   "error": str(r.get("error", ""))[:200]})
            return r
        except Exception as e:
            self.emit("step", {"step": "cover", "state": "fail", "error": str(e)[:200]})
            return {"ok": False, "error": f"封面失败：{e!r}"[:300]}

    # ══════════════ 4. arrange ══════════════
    # 需求优先编排的类别菜单：只许规划渲染端真能实现的类别（2026-11-28 他拍板落地）
    NEED_KINDS = ["卡片", "对比卡", "数据组件", "图表", "步骤链", "终端窗", "界面模拟",
                  "真实截图演示",
                  "气泡", "标签墙", "时间线", "清单", "引用卡", "评分进度", "标题动效",
                  "背景动效", "转场"]

    def _gen_part_code(self, llm, need, seg_ctx=""):
        """为一条画面需求生成零件代码（apply_js），失败返回 None。
        成本闸：每个需求一次 LLM 调用；调用方负责总量上限。"""
        contract = (
            "apply_js 契约（渲染端每帧调用）：function apply(scene, seg, lt, t)\n"
            "  scene=本段场景容器DOM；seg=段数据(只读，含 text/headline/kicker/accent)；"
            "lt=段内秒(0起)；t=全片秒。\n"
            "  DOM 幂等自建（首次 create，之后按 lt 更新）；只读入参，不许改 scene 以外的节点；\n"
            "  禁 Date.now()/Math.random()/CSS animation（静态帧复用依赖确定性——"
            "动效进度一律由 lt 算出来）；动效总时长写进 hold（秒，静态帧判定按它放行动画区间）。\n"
            "  科技感手法可用：细网格/辉光描边/渐变进度/数字滚动/条形生长/逐条点亮/轻粒子，"
            "颜色从 seg.accent 取强调色，别写死花哨配色。"
        )
        prompt = (
            "为口播视频造一个画面组件。这句话是：" + json.dumps(seg_ctx, ensure_ascii=False) + "\n"
            "画面需求：" + json.dumps(need, ensure_ascii=False)[:1200] + "\n\n" + contract + "\n\n"
            "严格只输出 JSON（无代码块）："
            '{"name": "组件名", "desc": "一句话说明长什么样", "hold": 动效秒数, '
            '"apply_js": "完整 JS 函数源码字符串"}'
        )
        r = llm.chat([{"role": "user", "content": prompt}], json_mode=True)
        txt = re.sub(r"^```(?:json)?\s*|\s*```$", "", (r.get("text") or "").strip(), flags=re.S)
        spec = json.loads(txt)
        js = (spec.get("apply_js") or "").strip()
        if "apply" not in js or len(js) < 80:
            raise ValueError("apply_js 不合格")
        return {"name": (spec.get("name") or need.get("name") or "自造零件")[:40],
                "desc": (spec.get("desc") or need.get("desc") or "")[:200],
                "hold": max(1.0, min(6.0, float(spec.get("hold") or 2.0))),
                "apply_js": js}

    def _task_shots(self):
        """盘点任务里的真实图片素材（2026-11-28 他拍板：真实素材=动效底图）。
        扫 assets/（用户上传+对话贴图）和 assets_web/（联网取回），返回
        [{file, url, name}]，url 是 /t/<task>/... 形式（预览可用，渲染端会改写）。"""
        out = []
        tid = os.path.basename(self.project.rstrip("/\\")) if self.project else ""
        if not tid:
            return out
        exts = (".png", ".jpg", ".jpeg", ".webp", ".gif")
        for sub in ("assets", os.path.join("assets", "chat"), "assets_web"):
            d = os.path.join(self.project, sub)
            if not os.path.isdir(d):
                continue
            try:
                for fn in sorted(os.listdir(d)):
                    if fn.lower().endswith(exts):
                        rel = os.path.join(sub, fn).replace("\\", "/")
                        out.append({"file": rel,
                                    "url": f"/t/{tid}/{rel}",
                                    "name": os.path.splitext(fn)[0]})
            except Exception:
                continue
        return out

    def _arrange_needs_first(self, script, llm, KB, ok_ids, parts_block, policy, target_sec):
        """需求优先三段式编排（2026-11-28 他拍板逐字口径：
        「先按照视频本身需要的方向去做，做完以后再看库里有吗，有的就用库里的，没有的就从零开始造」）。
        A 需求规划（不看库）→ B 库匹配+从零造件 → C 装配。
        返回 cut doc（带 _new_ids 私有字段），失败 raise 由调用方回落旧路径。"""
        from ai import storyboard as SB
        from ai import experience as EXP
        sgs = script.get("segments") or []
        if not sgs:
            raise ValueError("script 没有 segments")

        # ── A. 画面需求规划（故意不注入库零件清单——库是供应商不是出发点）──
        base = {"mode": "plan_visual", "script": script,
                "note": "先做画面需求规划：按每句话的语义规划这句画面需要什么组件，"
                        "不迁就任何现成零件"}
        if all(("t_start" in s and "t_end" in s) for s in sgs):
            base["note"] += ("。稿子分段已打时间戳（t_start/t_end）是强锚点："
                             "每段 cut_in/cut_out 必须与之一致（±0.5s），总时长=最后一段 t_end")
        prompt = (f"{json.dumps(base, ensure_ascii=False)[:20000]}\n\n"
                  f"用户要求：{policy or '按默认规则排'}\n")
        # 真实素材清单（不是库——是本任务已有素材，属于「按视频需要规划」的信息）
        shots = self._task_shots()
        if shots:
            prompt += ("\n★ 本任务已有真实素材（软件截图等，文件名即内容线索）："
                       + "、".join(x["name"] for x in shots[:20]) + "\n"
                       "涉及这些真实软件/界面/图片的需求，用 kind=「真实截图演示」，"
                       "desc 写清用哪张截图+什么动效（模拟点击 / 放大缩小 / 逐字输入），"
                       "data 里带 motion（click|zoom|typing，选一个）；"
                       "click 模式给 clickAt:[x,y]（0~1 相对坐标，点哪个按钮就指到哪）；"
                       "typing 模式给 typeText（逐字输入的文本）。\n")
        try:
            sb_block = SB.confirmed_block(self.project)
            if sb_block:
                prompt += sb_block + "\n"
        except Exception:
            pass
        try:
            exp_block = EXP.digest()
            if exp_block:
                prompt += exp_block + "\n"
        except Exception:
            pass
        if target_sec:
            prompt += (f"\n★ 硬约束：时间轴总长必须是 {target_sec:.0f} 秒，"
                       f"cut_in/cut_out 全部落在 0~{target_sec:.0f} 内。\n")
        prompt += (
            "可用形态（form）：full=人像全屏 / pip=左下小窗 / left=人像在左(对话感) / right=人像在右(教学感)。"
            "hook/cta/卖点→full；背景陈述→pip；互动提问→left；教学步骤→right。不要连续 5 段同形态。\n"
            "需求类别菜单（只能从这里选 kind）：" + "、".join(self.NEED_KINDS) + "\n"
            "\n★ 画面饱满度规矩（他 2026-11-28 拍板：目标=画面做满、好看、科技感、酷炫）：\n"
            "  1. 每段 needs 至少 1 个「信息承载」需求（把这句话的内容画出来的组件）；"
            "hook/cta 段可以用标题动效类；\n"
            "  2. 语义映射：讲方法→步骤链；对比→对比卡；数字→数据组件/图表；"
            "工具/软件→终端窗/界面模拟；列举→标签墙/清单；观点金句→引用卡/气泡；\n"
            "  3. 相邻两段主需求类别不许相同；同一需求全片最多出现 3 次；\n"
            "  4. desc 写清楚组件长什么样、放画面哪里、进出动效怎么走（左扫入/上浮/逐条点亮…）；"
            "data 放组件要显示的具体内容（步骤名/数字/对比项…），不许写「待定」；\n"
            "  5. 每段 needs ≤ 2，全片去重后 ≤ 12。\n"
            "\n严格只输出 JSON（无代码块）：\n"
            '{"total": 总秒数, "chapters": [{"i":1,"title":"..","role":"..","t_in":0.0,"t_out":..}], '
            '"segments": [{"i":1,"cut_in":0.0,"cut_out":5.0,"role":"hook","shot":"talking",'
            '"form":"left","text":"..","headline":"..","kicker":"..","accent":"#主色",'
            '"needs":[{"slot":"main","kind":"步骤链","name":"三步流程链","desc":"..","data":{}}]}]}\n'
            "segments 的 cut_in/cut_out 必须首尾相接、单调递增、覆盖 0~total。\n"
        )
        self.emit("step", {"step": "arrange", "state": "run", "info": "需求规划中（不看库）"})
        r = llm.chat([{"role": "user", "content": prompt}], json_mode=True)
        txt = re.sub(r"^```(?:json)?\s*|\s*```$", "", (r.get("text") or "").strip(), flags=re.S)
        doc = json.loads(txt)
        if "segments" not in doc and isinstance(doc.get("cut"), dict):
            doc = doc["cut"]
        seg_list = doc.get("segments") or []
        if not seg_list:
            raise ValueError("需求规划没输出 segments")
        t = 0.0
        for i, s in enumerate(seg_list):
            ci, co = float(s.get("cut_in", -1)), float(s.get("cut_out", -1))
            if abs(ci - t) > 0.5 or co <= ci:
                raise ValueError(f"需求规划时间轴不连贯：第 {i+1} 段 cut_in={ci}")
            t = co
        doc.setdefault("total", t)

        # ── B1. 收集去重需求 ──
        uniq = {}
        for s in seg_list:
            for nd in (s.get("needs") or [])[:2]:
                if not isinstance(nd, dict) or not nd.get("kind"):
                    continue
                key = (str(nd.get("kind")).strip(), str(nd.get("name") or "").strip())
                if key not in uniq:
                    n = dict(nd)
                    n["_seg"] = {"headline": s.get("headline") or "",
                                 "text": (s.get("text") or "")[:120],
                                 "accent": s.get("accent") or ""}
                    uniq[key] = n
                if len(uniq) >= 12:
                    break
            if len(uniq) >= 12:
                break

        # ── B2. 库匹配（一次调用，宁 null 不硬凑）──
        # 「真实截图演示」不走库匹配：底图必须用任务真实素材，零件固定真实截图动效基座
        # （2026-11-28 他拍板：真实素材=底图，动效叠加——模拟点击/放大缩小/逐字输入）
        SHOT_PART = ""
        try:
            from workbench import trial_parts as TPX
            for _it in TPX.items():
                if "真实截图动效基座" in (_it.get("name") or "") and _it.get("status") != "dropped":
                    SHOT_PART = _it.get("id")
                    break
        except Exception:
            pass
        shot_ok = bool(SHOT_PART) and SHOT_PART in (ok_ids or ())
        self.emit("step", {"step": "arrange", "state": "run",
                           "info": f"需求 {len(uniq)} 条：先查零件库"})
        matched = {}
        if uniq and ok_ids:
            # 真实截图类：确定性分派（不走 LLM 匹配），动效参数从 need.data 取
            for (kind, name), n in list(uniq.items()):
                if kind == "真实截图演示" and shot_ok:
                    d = n.get("data") or {}
                    if isinstance(d, str):
                        try: d = json.loads(d)
                        except Exception: d = {}
                    n["_shot"] = {"img": d.get("img") or d.get("mediaUrl") or "",
                                  "motion": d.get("motion") or "zoom",
                                  "clickAt": d.get("clickAt"),
                                  "typeText": d.get("typeText") or "",
                                  "zoomTo": d.get("zoomTo")}
            ml = [{"sig": k[0] + "|" + k[1], "kind": k[0], "name": k[1],
                   "desc": (v.get("desc") or "")[:120]} for k, v in uniq.items()
                  if k[0] != "真实截图演示"]
            mp = ("下面是画面需求清单和零件库清单。对每个需求从库里挑语义最合适的零件（返回零件 id）；"
                  "库里确实没有语义合适的就返回 null——宁可 null 也不硬凑。\n"
                  "【需求清单】" + json.dumps(ml, ensure_ascii=False)[:6000] +
                  "\n【零件库】" + (parts_block or "（空）")[:8000])
            if shots and shot_ok:
                mp += ("\n【本任务真实素材（真实截图，配合真实截图动效基座零件用）】"
                       + json.dumps([{"name": x["name"], "url": x["url"]} for x in shots[:20]],
                                    ensure_ascii=False)[:3000] +
                       "\n如果某个需求的 desc 提到用真实截图/某张图，把该素材 url 填进返回的 img 字段"
                       "（part_id 仍返回 " + SHOT_PART + "）")
            mp += '\n严格只输出 JSON：{"match":[{"sig":"类别|名称","part_id":"零件id 或 null","img":"可选真实素材url","motion":"click|zoom|typing","clickAt":[0.62,0.5],"typeText":"可选"}]}'
            try:
                r2 = llm.chat([{"role": "user", "content": mp}], json_mode=True)
                t2 = re.sub(r"^```(?:json)?\s*|\s*```$", "", (r2.get("text") or "").strip(), flags=re.S)
                d2 = json.loads(t2)
                for m in (d2.get("match") or []):
                    pid = m.get("part_id")
                    if m.get("sig") == "真实截图演示|" + m.get("name", ""):
                        pass
                    if pid and pid in ok_ids:
                        if pid == SHOT_PART:
                            matched[m.get("sig")] = {
                                "part_id": pid, "img": m.get("img") or "",
                                "motion": m.get("motion") or "zoom",
                                "clickAt": m.get("clickAt"),
                                "typeText": m.get("typeText") or ""}
                        else:
                            matched[m.get("sig")] = pid
            except Exception:
                pass   # 匹配失败 = 全部走造件/兜底，不拦流程
        # 真实截图类确定性落位（LLM 匹配没给 img 就按 need.data 里的）
        if shot_ok:
            for (kind, name), n in uniq.items():
                sig = kind + "|" + name
                if kind == "真实截图演示" and sig not in matched:
                    sp = n.get("_shot") or {}
                    if sp.get("img"):
                        matched[sig] = {"part_id": SHOT_PART, **sp}

        # ── B3. 没匹配上的从零造（design_part，造完立即生效可渲染）──
        from workbench import trial_parts as TP
        new_ids, made, failed = [], 0, 0
        for (kind, name), n in uniq.items():
            pid = matched.get(kind + "|" + name)
            shot_params = None
            if isinstance(pid, dict):
                # 真实截图演示：pid 是参数包（img/motion/clickAt/typeText/zoomTo）
                shot_params = pid
                pid = pid.get("part_id")
            if not pid:
                if kind == "真实截图演示" and not shot_ok:
                    continue   # 基座零件不在库（未转正被弃），跳过不造——截图演示必须有图
                if made >= 10:      # 成本闸：单次编排最多现造 10 个
                    failed += 1
                    continue
                try:
                    spec = self._gen_part_code(llm, n, n.get("_seg") or "")
                    rr = TP.design(name=spec["name"], desc=spec["desc"],
                                   apply_js=spec["apply_js"], hold=spec["hold"],
                                   kind=kind, task=self.project or "")
                    if rr.get("ok"):
                        pid = rr.get("id")
                        new_ids.append(pid)
                        made += 1
                        self.emit("step", {"step": "evolve", "state": "done",
                                           "info": f"现造零件生效：{pid}（{kind}·{name}）"})
                    else:
                        failed += 1
                        self.emit("step", {"step": "evolve", "state": "fail",
                                           "info": (rr.get("error") or "造件失败")[:120]})
                except Exception as e:
                    failed += 1
                    self.emit("step", {"step": "evolve", "state": "fail",
                                       "info": ("造件异常：" + str(e))[:120]})
            if pid:
                for s in seg_list:
                    for nd in (s.get("needs") or []):
                        if (str(nd.get("kind")).strip(), str(nd.get("name") or "").strip()) == (kind, name):
                            s.setdefault("parts", []).append(pid)
                            if shot_params:
                                # 真实素材动效参数落到段上（渲染端 film.js 会改写 URL）
                                sp = shot_params
                                if sp.get("img"):
                                    s["mediaUrl"] = sp["img"]
                                s["shotMotion"] = sp.get("motion") or "zoom"
                                if sp.get("clickAt"):
                                    s["clickAt"] = sp["clickAt"]
                                if sp.get("typeText"):
                                    s["typeText"] = sp["typeText"]
                                if sp.get("zoomTo"):
                                    s["zoomTo"] = sp["zoomTo"]
        if new_ids:
            try:
                import store as _S
                _S.log_event("info", "arrange:needs",
                             f"需求优先编排：需求 {len(uniq)} 条，库匹配 "
                             f"{len([1 for v in uniq.values() if matched.get(v.get('kind','')+'|'+v.get('name',''))])} 条，"
                             f"现造 {len(new_ids)} 个，造件失败 {failed} 个")
            except Exception:
                pass

        # ── C. 装配：needs 已兑现成 parts，needs 字段清掉不留进 cut.json ──
        for s in seg_list:
            s.pop("needs", None)
        doc["_new_ids"] = new_ids
        return doc

    def _pagegen_path(self, PG, resolved, llm=None):
        """S7 实现工小循环（同款打回纪律：两次败回落通用版式，不卡生产）。
        llm=测试注入口（FakeLLM），生产走岗位模型。"""
        from ai import worker as WK
        tasks = [PG.build_task(self.project, resolved)]
        for attempt in (1, 2):
            _r = WK.run_job("pagegen", self, tasks[-1], project=self.project,
                            emit=self.emit, llm=llm)
            _doc = PG.note_to_manifest(_r.get("note"))
            if _doc is None:
                tasks.append(
                    "你上次收工没交出可解析的 shot_manifest JSON"
                    "（裸 JSON，无代码块无解释）。\n原因：%s\n"
                    "页面已用 page_write 落盘的仍有效；重新交完整 manifest。"
                    % (_r.get("error") or "笔记里没有 JSON"))
                continue
            _fin = PG.finish(self.project, _doc)
            if _fin.get("ok"):
                st = _fin["stats"]
                self.emit("step", {"step": "pagegen", "state": "done",
                                   "info": "实现页 %s 页（覆盖 %s）"
                                           % (st.get("页数"), st.get("覆盖"))})
                self._rec("pagegen", "done", outputs=[_fin.get("manifest_path")],
                          note="%s页 覆盖%s" % (st.get("页数"), st.get("覆盖")))
                return True
            if attempt == 2:
                try:
                    import store as _S
                    _S.log_event("warn", "pagegen",
                                 "实现工两次被机械闸打回，回落通用版式："
                                 + "；".join(_fin["errors"][:4]))
                except Exception:
                    pass
                self.emit("step", {"step": "pagegen", "state": "fail",
                                   "error": "实现工两次不过闸，回落通用版式"})
                return False
            tasks.append(
                "你上次交的页面/manifest 被机械闸打回（锚不上=装饰=否决）。"
                "错误清单：\n- %s\n%s\n修好所有错误：页面用 page_write 重写"
                "（同名覆盖），再重新交完整 manifest JSON。"
                % ("\n- ".join(_fin["errors"][:8]),
                   ("警告（不拦但要留意）：\n- "
                    + "\n- ".join(_fin["warnings"][:4]))
                   if _fin.get("warnings") else ""))
        return False

    def _choreo_path(self, WK, CH, tl, policy="", llm=None):
        """S5 编排层路径（2026-11-30 他确认原型"可行"后开工）。

        时间线在场（unified_timeline.json）的口播件走这里：编排工小循环
        （recipes_search/recipes_read 查配方库）交编排表 JSON → 铁规则闸
        校验 → 编译 choreography_resolved.json（词号/拍号→绝对秒）。
        表被闸打回 → 把错误喂回去重试一次；仍不过/解析不出 → 返回 None，
        调用方回落旧编排路径（A3 保险丝：决不让编排卡死）。"""
        tasks = [CH.build_task(self.project, tl, policy=policy)]
        for attempt in (1, 2):
            _r = WK.run_job("arrange", self, tasks[-1], project=self.project,
                            emit=self.emit, llm=llm)
            _doc = CH.note_to_doc(_r.get("note"))
            if _doc is None:
                tasks.append(
                    "你上次收工没交出可解析的编排表 JSON（必须是裸 JSON，"
                    "无代码块无解释）。\n原因：%s\n重新交完整编排表。"
                    % (_r.get("error") or "笔记里没有 JSON"))
                continue
            _fin = CH.finish(self.project, _doc)
            if _fin.get("ok"):
                st = _fin["stats"]
                _info = ("编排表 %s 镜 %s 动作 · 峰值 %s · %.1fs"
                         % (st.get("镜头数"), st.get("动作数"),
                            st.get("峰值数"), st.get("片长秒") or 0))
                if _fin.get("warnings"):
                    _info += " · ⚠ %d 条落点警告" % len(_fin["warnings"])
                self.emit("step", {"step": "arrange", "state": "done", "info": _info})
                self._rec("arrange", "done",
                          outputs=[os.path.join(self.project, CH.CHOREO_NAME),
                                   _fin.get("resolved_path")],
                          note="%s镜%s动作 峰值%s"
                               % (st.get("镜头数"), st.get("动作数"), st.get("峰值数")))
                return {"ok": True, "mode": "choreography",
                        "choreography": CH.CHOREO_NAME,
                        "resolved": _fin.get("resolved_path"),
                        "stats": st, "warnings": _fin.get("warnings") or [],
                        "seg_n": st.get("镜头数"), "total": st.get("片长秒"),
                        "issues": []}
            if attempt == 2:
                try:
                    import store as _S
                    _S.log_event("warn", "arrange:choreo",
                                 "编排表两次被闸打回，回落旧编排："
                                 + "；".join(_fin["errors"][:4]))
                except Exception:
                    pass
                return None
            tasks.append("你上次交的编排表被铁规则闸打回（违反铁规矩=装饰=否决）。"
                         "错误清单：\n- %s\n%s\n修好所有错误，重新交完整编排表 JSON。"
                         % ("\n- ".join(_fin["errors"][:8]),
                            ("警告（不拦但要留意）：\n- "
                             + "\n- ".join(_fin["warnings"][:4]))
                            if _fin.get("warnings") else ""))
        return None

    def arrange(self, policy: str = "", target_sec: float = None,
                orientation: str = ""):
        """M3：稿 + 素材 → cut.json。

        走 arrange 环节的 LLM。policy 是用户人话（如「每段短一点」「开头别用小窗」）。
        target_sec 是素材总长（剪定版代理就这么多，超出会渲出黑段）。
        orientation：画幅随用户（2026-11-26 拍板）——用户说竖版/竖屏记 portrait，
        横版/横屏记 landscape，没传保持现状（首排默认横版）。
        输出的 cut.json 必须过一遍基础校验（时间轴单调、无重叠），
        校验不过直接判失败 —— 让坏 JSON 进渲染比失败更糟。
        """
        self.emit("step", {"step": "arrange", "state": "run"})
        try:
            script = _read_json(os.path.join(self.project, "script.json"))
            cut = self._cut()
            if not script and not cut.get("segments"):
                return {"ok": False, "error": "没有稿也没有 cut.json，先 write_script 或 ingest"}
            llm = self._llm("arrange")
            # ★ S5 编排层换血（2026-11-30 他确认编排表原型"可行"）：
            #   任务目录有统一时间线（unified_timeline.json，声音层产物）→
            #   编排升级为「吃时间线+挑配方 → 交编排表」路径（时间用词号/拍号
            #   表达，动作必须答得出哪句话哪个字）。失败回落旧编排路径。
            try:
                from ai import choreography as CH
                from ai import worker as WK
                _tl = CH.load_timeline(self.project)
                if _tl is not None:
                    _res = self._choreo_path(WK, CH, _tl, policy=policy)
                    if _res is not None:
                        return _res
            except Exception:
                pass   # 编排路径任何意外都回落旧路径，不卡生产
            # ★ P0-3 工种手脚阶段（2026-11-30 拍板）：编排前先跑小循环——
            #   编排工直接读稿子原件（不是转述）、查零件库菜单、库不够就
            #   design_part 现场造试验件（造完即生效可渲染）。笔记落
            #   arrange_prep.json 并注入编排 prompt。失败回落旧路径。
            _prep_doc = None
            try:
                _seg_lines = "\n".join(
                    "%d. [%s] %s" % (i + 1, s.get("role", "?"),
                                     (s.get("text") or "")[:120])
                    for i, s in enumerate((script or {}).get("segments") or []))
                _prep_doc = self._run_prep(
                    "arrange",
                    task=(
                        "任务目录：%s\n"
                        "稿子原件（script.json 的逐段原文，这就是编排对象）：\n%s\n\n"
                        "你的活（编排前侦察）：\n"
                        "1. peek_library(parts) 看零件库和可渲染零件 id；\n"
                        "2. 对每段想画面：库里有合适零件就记它的 id；没有合适"
                        "的就写「自造」，画面确实值得提前做出来的（会反复出现/"
                        "全片基调性的）就 design_part 现场造（造完即生效），把 "
                        "part_id 记下来；库里没有但只是单段用的小画面不必造，"
                        "标「编排时自造代码」即可。\n"
                        "3. 交工作笔记：每段一行「段号: 画面构想 | 零件id/自造/"
                        "新造part_id」，最后一行列出本次新造的试验件。"
                    ) % (self.project, _seg_lines[:6000]),
                    note_file="arrange_prep.json")
            except Exception:
                _prep_doc = None
            # ★ 零件库 + 风格库接进来（2026-11-24 修孤岛，这一步是核心）：
            #   原来看起来有 12 个零件、2 套风格，但 arrange 的 prompt 只认
            #   写死的 full/pip/left/right 四个枚举，零件从来不参与，
            #   于是「反拆出来的组件」永远用不上。现在真的喂进去。
            from ai import knowledge as KB
            parts_block, ok_ids = KB.parts_prompt()
            style_block = KB.style_prompt()
            # 可用模板清单：基础模板（GitHub 那批）+ 学来的，全列给 AI。
            # 用户 11-25 10:04：「能被 AI 调用就行」—— 库里有 27 套，
            # AI 只认得当前挂载那一套的话，等于 26 套白装。
            menu_block = KB.styles_prompt()
            # ★ 需求优先编排（2026-11-28 他拍板逐字口径）：先按稿子语义规划画面需求，
            #   库有就挂、没有就 design_part 从零造——库是供应商不是出发点。
            #   流水线任何环节失败 → 回落旧单次编排（决不让编排卡死）。
            doc = None
            if script:
                try:
                    doc = self._arrange_needs_first(
                        script, llm, KB, ok_ids, parts_block, policy, target_sec)
                    extra_ids = list(doc.pop("_new_ids", []) or [])
                    if extra_ids:
                        ok_ids = list(ok_ids) + [i for i in extra_ids if i not in ok_ids]
                except Exception as e:
                    try:
                        import store as _S
                        _S.log_event("warn", "arrange:needs",
                                     "需求优先流水线失败，回落旧编排：" + str(e)[:160])
                    except Exception:
                        pass
                    doc = None
            # 有稿按稿排；没稿给现有 cut.json 让模型按 policy 改
            if script:
                base = {"mode": "from_script", "script": script,
                        "note": "根据稿子排时间轴，每段给 role/shot/form/parts"}
                # ★ 文案分镜时间戳（2026-11-27 他拍板）：有音视频打过点的稿子，
                #   每段 t_start/t_end 就是真实时间锚点——编排不许自行重新分配时长。
                sgs = script.get("segments") or []
                if sgs and all(("t_start" in s and "t_end" in s) for s in sgs):
                    base["note"] += ("。稿子分段已按音视频打好时间戳（t_start/t_end），"
                                     "是强锚点：每段 cut_in/cut_out 必须与之一致"
                                     "（误差 ±0.5s 内），总时长=最后一段 t_end，不许改")
            else:
                base = {"mode": "edit_cut", "cut": cut,
                        "note": "按用户要求改这份 cut.json，只输出改后的完整文件"}
            prompt = (
                f"{json.dumps(base, ensure_ascii=False)[:20000]}\n\n"
                f"用户要求：{policy or '按默认规则排'}\n"
            )
            # ★ P2 分镜确认制（2026-11-27）：用户逐镜拍板过的分镜稿 = 强约束。
            #   注入位置在 style/parts 之前——镜头骨架优先于风格倾向。
            try:
                from ai import storyboard as SB
                sb_block = SB.confirmed_block(self.project)
                if sb_block:
                    prompt += sb_block + "\n"
            except Exception:
                pass
            # ★ 经验账本简报（task #8）：好评零件优先 / 差评零件避开（倾向提示）。
            try:
                from ai import experience as EXP
                exp_block = EXP.digest()
                if exp_block:
                    prompt += exp_block + "\n"
            except Exception:
                pass
            # ★ 音乐卡点（2026-11-27 音乐岗）：music.json 有节拍就给卡点锚（±0.4s 贴拍）。
            try:
                from ai import music as MU
                hint = MU.beats_hint(self.project)
                if hint:
                    prompt += hint + "\n"
            except Exception:
                pass
            if style_block:
                prompt += style_block
            if menu_block:
                prompt += menu_block
            if parts_block:
                prompt += parts_block
            else:
                prompt += ("\n（零件库是空的：这次 parts 字段一律不填，"
                           "不要编 id。让用户先去「规则·库 → 零件库」加零件。）\n")
            # ★ 资产菜单（2026-11-29 修孤岛）：模板库 10 条 + huashu 26 篇方法论，
            #   此前 ai/ 层 grep 不到任何一处引用 —— 卡片只在 UI 上活着，生成时没人读。
            #   这里把库编成菜单让 AI 按语境挑，选中的 id 写进 seg.refs；
            #   pagegen 生成该镜 HTML 时按 refs 取详情注入（asset_index.inject）。
            #   注意：菜单是「可选参考」不是白名单 —— 库是供应商不是出发点，
            #   没有合适的就留空自己造（用户 2026-11-26 定的总口径）。
            try:
                from ai import asset_index as AIX
                menu = AIX.menu(stage="visual", max_n=24)
                if menu:
                    prompt += ("\n【可参考的写法与规范】（选填，按本镜语义挑，"
                               "每段最多 2 个，填在 refs 数组里；没有合适的就留空，别硬凑）\n"
                               + menu + "\n"
                               "  refs 只填上面列出的 id，形式如 [\"tpl:remotion-audiogram\"]。\n")
            except Exception:
                pass
            if _prep_doc and (_prep_doc.get("note") or "").strip():
                prompt += ("\n【编排侦察笔记】（编排工自己的前置手脚产出，阶段文件 "
                           "arrange_prep.json；里面的零件 id 若在下方零件清单里可直接引用，"
                           "新造试验件 id 已生效可渲染）\n"
                           + _prep_doc["note"][:1400] + "\n")
            if script:
                pass
            else:
                # edit 模式铁律：未提及的段一字不动，防止模型自作主张重排全片
                # （实测栽过：用户说「第4段改全屏」，模型把全片拉成 180s）
                prompt += (
                    "\n★ edit 模式铁律：用户没提到的段，其 role/shot/form/text/"
                    "headline/kicker/accent/cut_in/cut_out 必须**逐字原样保留**，"
                    "只改用户点名的部分。总时长、段数、时间结构都不许变。\n"
                )
            if target_sec:
                prompt += (
                    f"\n★ 硬约束：时间轴总长必须是 {target_sec:.0f} 秒（素材就这么多）。"
                    f"段数按每段 8~25 秒口播量自己定，cut_in/cut_out 全部落在 0~{target_sec:.0f} 内。\n"
                )
            prompt += (
                "可用形态（form）：\n"
                "  full  = 人像全屏（压迫感，开场/卖点/收尾）\n"
                "  pip   = 左下小窗（留画面给字，背景陈述）\n"
                "  left  = 人像在左（**对话感**，适合互动性高的片段：提问、反问、拉观众回应）\n"
                "  right = 人像在右（**教学感**，适合教学、操作步骤演示：讲方法、拆步骤、说要点）\n"
                "shot: talking=人像 / broll=特写 / wide=远景\n"
                "选形态按内容语义走，不要只看画面好不好看：\n"
                "  要和观众「对话」的段 → left；要教观众「怎么做」的段 → right；\n"
                "  开场/收尾/卖点 → full；纯背景陈述 → pip。\n"
                "每章第一段用 hook 或 context，收尾用 cta。不要连续 5 段同形态。\n"
                "\n★★ 零件选型硬规矩（2026-11-27 他拍板，画面不许退化成文字PPT）：\n"
                "  1. **每段至少 1 个信息承载零件**（卡片/对比/图表/终端窗/气泡/滑杆/"
                "标签墙这类把内容画出来的组件），背景类+标题类不算数——只有大字加背景"
                "的段就是不合格的 PPT 段；\n"
                "  2. **讲方法的段必须有演示**：说「三步」就挂步骤链、说「对比」就挂"
                "对比卡、说数字就挂数据组件、说工具/软件就挂终端窗或界面卡；\n"
                "  3. **同构禁令**：相邻两段的零件组合不许完全一样；同一零件全片最多"
                "出现 3 次（背景类零件除外）；\n"
                "  4. 零件是**画面主体**不是点缀：挂了就要让观众看清它承载的内容。\n\n"
                "严格只输出 JSON（无代码块）：\n"
                '{"total": 总秒数, "chapters": [{"i":1,"title":"..","role":"..","t_in":0.0,"t_out":..}], '
                '"segments": [{"i":1,"cut_in":0.0,"cut_out":5.0,"role":"hook","shot":"talking",'
                '"form":"left","parts":["mt_enter_up"],"text":"..","headline":"..","kicker":"..","accent":".."}]}\n'
                "segments 的 cut_in/cut_out 必须首尾相接、单调递增、覆盖 0~total。\n"
                "parts 只能填上面零件清单里的 id（1~4 个），没有合适的就填 []，不许自造。"
            )
            if doc is None:
                r = llm.chat([{"role": "user", "content": prompt}], json_mode=True)
                txt = (r.get("text") or "").strip()
                txt = re.sub(r"^```(?:json)?\s*|\s*```$", "", txt, flags=re.S)
                doc = json.loads(txt)
                # 模型偶尔把输入包装层一起回显（2026-11-26 实测 deepseek-v4-pro：
                # {"mode":..,"cut":{...},"note":..}，真结果在 cut 里）——剥一层再校验，
                # 不至于白判死进重试。
                if "segments" not in doc and isinstance(doc.get("cut"), dict):
                    doc = doc["cut"]
            segs = doc.get("segments") or []
            if not segs:
                raise ValueError("没有 segments")
            # edit 模式硬校验：用户没点名改的段，必须和旧版完全一致。
            # prompt 里的铁律模型守不住（实测两次都把时间轴重算了），
            # 所以在这里用代码兜底 —— 违规直接打回，让它重试。
            if not script and cut.get("segments"):
                # 比对前先按索引把旧段重编号（审计 P0-1）：edit 模式的
                # old_by_i 靠 i 对位，旧段号撞号/0 基会让「没改的段」误判成改了。
                for _idx, _s in enumerate(cut["segments"]):
                    _s["i"] = _idx + 1
                old_by_i = {s.get("i"): s for s in cut["segments"]}
                changed = []
                for s in segs:
                    o = old_by_i.get(s.get("i"))
                    if o and json.dumps(o, sort_keys=True, ensure_ascii=False) != \
                            json.dumps(s, sort_keys=True, ensure_ascii=False):
                        changed.append(s.get("i"))
                if changed:
                    raise ValueError(
                        f"你改了没被点名的段：{changed}。edit 模式只允许改用户要求的段，"
                        f"其他段必须原样保留。请重新输出，只改该改的。")
            # 基础校验：单调、相接
            t = 0.0
            for i, s in enumerate(segs):
                ci, co = float(s.get("cut_in", -1)), float(s.get("cut_out", -1))
                if abs(ci - t) > 0.01 or co <= ci:
                    raise ValueError(f"第 {i+1} 段时间轴不连贯：cut_in={ci}（期望 {t}）")
                t = co
            doc.setdefault("total", t)

            # ★ 零件校验（2026-11-24）：模型偶尔会编一个不存在的 id，
            #   或者选到「库里登记了但渲染端还画不出来」的零件。
            #   这两种都会让用户「选了没变化」，比不选更糟 —— 直接剔除并记账。
            bad_ids = []
            for s in segs:
                pl = s.get("parts") or []
                if not isinstance(pl, list):
                    pl = []
                kept = []
                for p in pl:
                    if p in ok_ids:
                        kept.append(p)
                    elif p not in bad_ids:
                        bad_ids.append(p)
                # 去重 + 上限 3 个：堆太多零件画面会变成杂技
                s["parts"] = [x for x in dict.fromkeys(kept)][:3]
                # 版式类零件必须和 form 对上，否则用户选了「左下小窗」但画面还是全屏，
                # 等于又变成骗人。以零件为准把 form 改过来。
                for p in s["parts"]:
                    f2 = (KB.part_form(p) or "")
                    if f2:
                        s["form"] = f2
                        break
            if bad_ids:
                try:
                    import store as _S
                    _S.log_event("warn", "arrange:parts",
                                 "模型给了不存在的零件 id，已剔除：" + "、".join(bad_ids[:6]),
                                 {"kept_ids": len(ok_ids)})
                except Exception:
                    pass   # 记账失败不许拖垮编排
            # ★ 视觉冲突检测（2026-11-27 P0救火）：编排模型看不见画面，
            #   同段挂两个字幕、字幕压标题这类基本错误必须代码拦——
            #   自动修复（剔除多余字幕件）+ 回显说明，不再等用户肉眼抓。
            from ai import visual_check as VC
            _fixes = VC.check_and_fix(doc)
            VC.inject_chapters(doc)          # 注入章节主题/时长（进度条零件要用）
            if _fixes:
                try:
                    import store as _S
                    _S.log_event("warn", "arrange:visual",
                                 "视觉冲突自动修复：" + "；".join(_fixes[:4]))
                except Exception:
                    pass
            # ★ 文字PPT闸（2026-11-27 他拍板：成片不能退化成背景+大字的幻灯片）。
            #   机械检测：去掉「段段都挂」的背景类零件后，一段一个承载内容的零件
            #   都没有 = PPT 段，直接打回重排（和 edit 模式铁律同一套兜底哲学：
            #   提示词模型守不住的，用代码守）。
            if parts_block and len(ok_ids) >= 8:
                from collections import Counter as _C
                _n = len(segs)
                _use = _C()
                for s in segs:
                    _use.update(set(s.get("parts") or []))
                _ubiq = {p for p, c in _use.items() if c > _n * 0.5}  # 段段都挂≈背景类
                _ppt = [i + 1 for i, s in enumerate(segs)
                        if not [p for p in (s.get("parts") or []) if p not in _ubiq]]
                _cnt2 = _C()
                for s in segs:
                    _cnt2.update({p for p in (s.get("parts") or []) if p not in _ubiq})
                _over = [p for p, c in _cnt2.items() if c > 3]
                if _ppt or _over:
                    raise ValueError(
                        "画面退化成文字PPT，这次编排不合格："
                        + (f"第 {_ppt} 段只有背景/标题类零件、没有任何信息承载组件"
                           "（卡片/对比/图表/终端窗/气泡/滑杆等），必须给这些段挂上"
                           "把内容画出来的零件；" if _ppt else "")
                        + (f"零件 {_over} 全片出现超过 3 次，画面单调，换别的或删掉；"
                           if _over else "")
                        + "每段至少 1 个信息承载零件。请重新输出完整 JSON。")
            path = os.path.join(self.project, "cut.json")
            # 写盘前按索引 1 基重编号（审计 P0-1）：不信任模型给的 i——
            # 模型漏号/重号会让 seg_00X.mp4 缓存撞名、改片建议套错段。
            for _idx, _s in enumerate(segs):
                _s["i"] = _idx + 1
            # 画幅随用户（2026-11-26 拍板）：横竖版记进 cut.json 顶层，
            # 评审/渲染/预览都按这个口径走；没传保持原值，首排默认横版。
            _ori = (orientation or "").strip().lower()
            if _ori in ("portrait", "竖版", "竖屏"):
                doc["orientation"] = "portrait"
            elif _ori in ("landscape", "横版", "横屏"):
                doc["orientation"] = "landscape"
            elif "orientation" not in doc:
                doc["orientation"] = "landscape"
            # 先备份旧的（只移不删的铁律）
            if os.path.exists(path):
                os.replace(path, path + ".bak")
            with open(path, "w", encoding="utf-8") as f:
                json.dump(doc, f, ensure_ascii=False, indent=1)
            # 2026-11-26 晚：剔除不再静默——done 事件直接带剔除信息，
            # 界面/总调度都能看到「想挂没挂上」，不再只进 runtime.log。
            _info = f"{len(segs)} 段 · {doc['total']:.1f}s"
            if bad_ids:
                _info += (f" · ⚠ 剔除无效零件 {len(bad_ids)} 个："
                          + "、".join(bad_ids[:4]) + ("等" if len(bad_ids) > 4 else "")
                          + "（库里是规格卡/不存在，渲染端画不出）")
            if _fixes:
                _info += f" · ⚠ 视觉冲突自动修复 {len(_fixes)} 处"
            # 资产引用（2026-11-29）：AI 从菜单里挑了几条参考。
            # 这条信息必须报出来 —— 库有没有被用上，看这个数，不看 UI 上摆了几张卡。
            refs_used = sorted({str(r) for s in segs for r in (s.get("refs") or []) if r})
            if refs_used:
                _info += f" · 引用参考 {len(refs_used)} 条"
            else:
                _info += " · 未引用库内参考（按语义自造）"
            self.emit("step", {"step": "arrange", "state": "done", "info": _info})
            n_parts = sum(len(s.get("parts") or []) for s in segs)
            self._rec("arrange", "done",
                      outputs=[os.path.join(self.project, "cut.json")],
                      note="%d段 %.0fs 零件%d 引用%d"
                           % (len(segs), doc["total"], n_parts, len(refs_used)))
            return {"ok": True, "seg_n": len(segs), "total": doc["total"],
                    "parts_used": n_parts, "parts_dropped": bad_ids,
                    "refs_used": refs_used,
                    "visual_fixes": _fixes,
                    "style": (KB.active_style() or {}).get("name") or "",
                    "issues": []}
        except Exception as e:
            self.emit("step", {"step": "arrange", "state": "fail", "error": str(e)[:200]})
            self._rec("arrange", "fail", note=str(e)[:120])
            return {"ok": False, "error": f"编排失败：{e!r}"[:300]}

    # ══════════════ 4b. decorate（粗剪之后：给已定的时间轴补内容）══════════════
    def decorate(self, policy: str = "", only_segs=None):
        """M3b：给已经剪好的 cut.json 补「说什么 + 怎么演」。

        为什么单独一支、不复用 arrange：
          arrange  管「排时间轴」—— 有稿，按稿决定每段用哪几秒素材；
          decorate 管「填内容」—— 时间轴已被真实语音停顿定死，只差字幕和版式。

        ★ 模型不许动时间轴，返回的 cut_in/cut_out 一律丢弃：
          粗剪的段边界是静音检测从**真实语音**里量出来的，口型和画面天然对齐。
          让模型重排等于把已经对齐的东西再猜一遍 —— arrange 的 edit 模式栽过
          （用户只说改第 4 段，模型把全片时间轴重算了一遍）。
          所以这里只收 role/shot/form/headline/kicker/accent/parts/text。
        """
        self.emit("step", {"step": "decorate", "state": "run"})
        try:
            proj = self._need_project("编排")
            cut = self._cut()
            segs = cut.get("segments") or []
            if not segs:
                return {"ok": False, "error": "cut.json 里没有段 —— 先粗剪出剪定版"}

            rows = _read_asr_rows(proj)
            if not rows:
                return {"ok": False,
                        "error": "没有转写结果（_asr/segments.json）—— 上屏文字要靠它"}

            drafts = _text_by_seg(rows, segs)
            n_speech = sum(1 for t in drafts if t)

            from ai import knowledge as KB
            parts_block, ok_ids = KB.parts_prompt()
            style_block = KB.style_prompt()
            menu_block = KB.styles_prompt()

            # only_segs：只把要改的段发给模型。
            # 为什么：整片 6 段 + 风格块 + 零件清单一起塞，模型会为了「哪个该改」
            # 反复推演 —— 实测思考 4.9 万字，正文被 max_tokens 挤成空。
            # 改字的活根本不需要它看见别的段。
            idx = list(range(len(segs)))
            if only_segs is not None:
                idx = [i for i in only_segs if isinstance(i, int) and 0 <= i < len(segs)]
                if not idx:
                    return {"ok": False, "error": "要改的段在 cut.json 里不存在"}
            lines = []
            for n in idx:
                s = segs[n]
                a, b = float(s.get("cut_in") or 0), float(s.get("cut_out") or 0)
                lines.append("%s | %.2f-%.2f | %.1fs | %s" % (
                    s.get("i", n), a, b, b - a, (drafts[n] or "（这段没检测到说话）")[:120]))

            prompt = (
                "你在给一条已经剪好的口播片做「上屏设计」。\n"
                "时间轴已经定死了：每段都是从真实语音停顿处切出来的，起止秒数不能改。\n"
                "你只做两件事：① 把每段转写文字整理成上屏字幕；② 定版式和大字。\n\n"
                "硬约束（违反任何一条这次就作废）：\n"
                "- 不许改时间：不许合并、拆分、增删段，一段都不许漏。\n"
                "- i 照抄清单里的 i，按原顺序返回。\n"
                "- text 只整理转写里的原话：去掉语气词和口误重复，"
                "不许新增转写里没有的事实、数字、承诺。\n"
                "- 连续 5 段不许用同一个 form。\n\n"
                "role：hook 开头抓人 / twist 反转 / context 背景 / feature 讲功能 / "
                "material 讲材质 / proof 举证 / season 场景 / cta 收尾\n"
                "shot：talking 人像 / broll 特写 / wide 远景\n"
                "form：full 全屏（开场/卖点/收尾）/ pip 左下小窗（留画面给字）/ "
                "left 人像在左（对话感）/ right 人像在右（教学感）\n\n"
                "段落清单（i | 起止秒 | 时长 | 转写草稿）：\n" + "\n".join(lines) + "\n"
            )
            if only_segs is not None:
                prompt += ("\n★ 本次只处理清单里的这 %d 段（就是全部清单），"
                           "不要新增别的段，不要返回清单外的 i。\n" % len(idx))
            if policy:
                prompt += "\n用户额外要求：" + policy + "\n"
            if style_block:
                prompt += style_block
            if menu_block:
                prompt += menu_block
            if parts_block:
                prompt += parts_block
            else:
                prompt += "\n（零件库是空的：parts 一律填 []，不要编 id。）\n"
            prompt += (
                "\n严格只输出 JSON（不要代码块、不要解释）：\n"
                '{"segments":[{"i":1,"role":"hook","shot":"talking","form":"full",'
                '"text":"这一段上屏字幕","headline":"这屏大字","kicker":"小标签",'
                '"accent":"强调词","parts":[]}]}\n'
                "parts 只能填上面零件清单里的 id（0~3 个），没有合适的就 []。"
            )

            llm = self._llm("arrange")
            r = llm.chat([{"role": "user", "content": prompt}], json_mode=True)
            txt = (r.get("text") or "").strip()
            txt = re.sub(r"^```(?:json)?\s*|\s*```$", "", txt, flags=re.S)
            # 正文空/半截时，答案通常在思维链末尾 —— 捞一次比整条重跑便宜得多
            if not txt or txt.count("{") == 0:
                txt = _salvage_json(r.get("reasoning") or "")
                if txt:
                    self.emit("step", {"step": "decorate", "state": "salvage",
                                       "note": "正文是空的，从思维链里捞回了 JSON"})
            if not txt:
                raise ValueError(
                    "模型只输出思考、没输出正文（思考 %d 字）—— max_tokens 被推理吃满了"
                    % len(r.get("reasoning") or ""))
            try:
                doc = json.loads(txt)
            except Exception:
                doc = json.loads(_salvage_json(txt) or "{}")
            out = doc.get("segments") or []
            if not out:
                raise ValueError("模型没有返回 segments")

            # 模型经常擅自把 i 从 1 重编。先按 i 对，对不上按顺序兜底 ——
            # 与其整条失败让人白等几分钟转写，不如按顺序认下来。
            pos_by_i = {}
            for n, s in enumerate(segs):
                pos_by_i[str(s.get("i"))] = n
            plan = []
            for pos, o in enumerate(out):
                n = pos_by_i.get(str(o.get("i")))
                if n is None or n not in idx:
                    # 模型常按 1..k 重编 i：按顺序落到本次清单上，别落到整片前几段
                    n = idx[pos] if pos < len(idx) else None
                if n is not None:
                    plan.append((n, o))

            # ★ 时间轴与源区间一律沿用原值：模型返回的时间字段连读都不读。
            filled = 0
            n_parts = 0
            bad_ids = []
            touched = set()
            for n, o in plan:
                s = segs[n]
                for k in ("role", "shot", "form", "headline", "kicker", "accent"):
                    v = (o.get(k) or "")
                    if isinstance(v, str) and v.strip():
                        s[k] = v.strip()
                t = (o.get("text") or "").strip()
                if t:
                    s["text"] = t
                    filled += 1
                pl = o.get("parts") or []
                if not isinstance(pl, list):
                    pl = []
                kept = []
                for p in pl:
                    if p in ok_ids:
                        kept.append(p)
                    elif p not in bad_ids:
                        bad_ids.append(p)
                s["parts"] = [x for x in dict.fromkeys(kept)][:3]
                n_parts += len(s["parts"])
                # 版式类零件必须和 form 对上，否则用户选了「左下小窗」画面还是全屏
                for p in s["parts"]:
                    f2 = (KB.part_form(p) or "")
                    if f2:
                        s["form"] = f2
                        break
                s["text"] = s.get("text") or drafts[n]
                if not s.get("headline"):
                    hh, ss = _headline_sub(s["text"])
                    s["headline"] = hh
                    if hh and not s.get("sub"):
                        s["sub"] = ss
                touched.add(n)

            # 没被返回的段：至少把转写文字落进去，别让它在成片里变成无声无字的一段。
            # only_segs 模式（照单改）例外：那是有意识地只动几段，
            # 顺手把别的段也「补全」等于越过他圈的边界。
            if only_segs is None:
                for n, s in enumerate(segs):
                    if n not in touched and drafts[n]:
                        s["text"] = drafts[n]
                        filled += 1

            path = os.path.join(proj, "cut.json")
            if os.path.exists(path):
                shutil.move(path, path + ".bak_" + time.strftime("%Y%m%d_%H%M%S"))
            with open(path, "w", encoding="utf-8") as f:
                json.dump(cut, f, ensure_ascii=False, indent=1)

            res = {"ok": True, "seg_n": len(segs), "decorated": len(touched),
                   "filled": filled, "speech_seg": n_speech,
                   "parts_used": n_parts, "parts_dropped": bad_ids,
                   "style": (KB.active_style() or {}).get("name") or ""}
            self.emit("step", {"step": "decorate", "state": "done",
                               "info": f"{len(segs)} 段，{filled} 段有字幕"})
            return res
        except Exception as e:
            self.emit("step", {"step": "decorate", "state": "fail", "error": str(e)[:200]})
            return {"ok": False, "error": f"编排失败：{e!r}"[:300]}

    # ══════════════ 4c. fill_text_only（模型不可用时的兜底）══════════════
    def fill_text_only(self):
        """不调模型，把转写文字落进 cut.json，并给一套最稳的交替版式。

        什么时候用：渠道没 key / 超时 / 返回坏 JSON。这时候如果直接放弃，
        用户拿到的是一份 text 全空的 cut.json —— 渲出来是没字幕的哑片，
        一键成片等于白跑。所以退一步：文字照转写填，版式按交替规则给。

        ★ 必须如实标注 default_layout=True：这是兜底，不是 AI 编排，
          不能让它看起来像模型认真排过的结果。
        """
        try:
            proj = self._need_project("填字幕")
            cut = self._cut()
            segs = cut.get("segments") or []
            rows = _read_asr_rows(proj)
            if not segs or not rows:
                return {"ok": False, "error": "没有段或没有转写，兜底也无从下手"}
            drafts = _text_by_seg(rows, segs)
            forms = ["full", "pip", "left", "right"]
            n = len(segs)
            for i, s in enumerate(segs):
                if drafts[i]:
                    s["text"] = drafts[i]
                    # 大字只取前 12 字，副行留空：实测副行是暗色小字，
                    # 压在人像上根本看不清，与其糊一屏不如交给底部字幕条。
                    s["headline"] = drafts[i][:12]
                    s["sub"] = ""
                if not s.get("role"):
                    s["role"] = "hook" if i == 0 else ("cta" if i == n - 1 else "context")
                if not s.get("shot"):
                    s["shot"] = "talking"
                if not s.get("form"):
                    # 首尾全屏（压迫感），中间 小窗→左→右 轮换，避免连续同形态
                    s["form"] = forms[0] if i in (0, n - 1) else forms[1 + (i - 1) % 3]
                s.setdefault("parts", [])
            path = os.path.join(proj, "cut.json")
            if os.path.exists(path):
                shutil.move(path, path + ".bak_" + time.strftime("%Y%m%d_%H%M%S"))
            with open(path, "w", encoding="utf-8") as f:
                json.dump(cut, f, ensure_ascii=False, indent=1)
            filled = sum(1 for s in segs if s.get("text"))
            self.emit("step", {"step": "decorate", "state": "done",
                               "info": f"兜底：{len(segs)} 段，{filled} 段有字幕（默认版式）"})
            return {"ok": True, "seg_n": len(segs), "filled": filled,
                    "default_layout": True}
        except Exception as e:
            return {"ok": False, "error": f"兜底失败：{e!r}"[:300]}

    # ══════════════ 4.5 make_voiceover（形态③配音，2026-11-26 补断点）══════════════
    # 为什么要补：Brain 原本 11 个工具里没有配音，对话全流程走到 render 会
    # 被「这一期没有音轨，先点生成配音再渲染」卡死——用户没处点（他在对话里）。
    # 现在总调度自己能调，从初稿到成片的对话链路才真正闭合。
    def make_voiceover(self, voice: str = "", speed: float = 1.0):
        """形态③配音：按 cut.json 分段逐段合成 → 按真实语速回写时间轴。

        先配音再定时间轴（ai/voiceover.py 的铁律）：配音时长是物理事实，
        编排时间轴必须跟着它走，否则字幕和声音永远对不上。
        依赖 cut.json 已存在（先 arrange）。产物 voice/voiceover.mp3。
        收费动作（火山 TTS 按字数计费），只该在用户要成片时调。
        """
        self.emit("step", {"step": "voiceover", "state": "run"})
        try:
            cut = self._cut()
            segs = cut.get("segments") or []
            if not segs:
                return {"ok": False, "error": "cut.json 里没有段落，先 arrange"}
            from ai import voiceover as VO
            r = VO.build(self.project, segs, voice=voice, speed=speed,
                         emit=lambda k, d=None: self.emit(k, d))
            total = r.get("total") or 0
            self.emit("step", {"step": "voiceover", "state": "done",
                               "info": "配音 %.1fs / %d 段" % (total, len(segs))})
            return dict({"ok": True, "segments": len(segs)}, **r)
        except Exception as e:
            self.emit("step", {"step": "voiceover", "state": "fail",
                               "error": str(e)[:200]})
            return {"ok": False, "error": str(e)[:300]}

    # ══════════════ 16. review_shots ══════════════
    def review_shots(self, max_rounds: int = 2):
        """分镜级评审-修复循环：逐段渲染→VLM 评审→自动修复→复渲。

        用户工作流定调的"逐镜头下发-回收-调整"细粒度闭环。
        保守自动修复（文字重排/白屏兜底），其余转建议；改了 cut.json
        会先备份到 _review/ 并重渲整片。
        """
        from ai.shot_review import run as sr_run
        self.emit("step", {"step": "review_shots", "state": "run",
                           "info": "分镜级评审开始"})
        rep = sr_run(self.project, max_rounds=max_rounds)
        self.emit("step", {"step": "review_shots",
                           "state": "done" if rep["pass_n"] == rep["seg_n"] else "warn",
                           "info": "分镜达标 %d/%d" % (rep["pass_n"], rep["seg_n"])})
        return rep

    # ══════════════ 5. render ══════════════
    def render(self, t0: float = None, t1: float = None):
        """M4：渲染。t0/t1 给了就只渲区间（增量改稿用，改一段只重渲一段）。

        ★ 音轨不再靠「视频存不存在」猜（2026-11-23 修）：
          以前只调 design.render 不传 --voice，于是用户明明上传了音频，
          渲染照样出无声片 —— 音频躺在 assets/ 里没人用。
          现在统一走 ai/track.resolve()，和界面看到的判断是同一套。
        """
        self.emit("step", {"step": "render", "state": "run"})
        try:
            # ★ S7 实现工路径（2026-11-30 立岗）：编排编译表在场 → 派实现工
            #   逐镜出页 + manifest（顺带桥接最小 cut.json，合成器认它）。
            #   manifest 新鲜直接用；不新鲜重跑小循环（打回重试一次）；
            #   两次都败回落通用版式（render.py 检测不到 manifest 自动走旧路）。
            #   注意必须排在 _segs() 检查前——编排模式原本没有 cut.json。
            from ai import pagegen as PG
            _resolved = PG.load_resolved(self.project)
            if _resolved is not None and not PG.manifest_fresh(self.project):
                self.emit("step", {"step": "pagegen", "state": "run"})
                self._pagegen_path(PG, _resolved)
        except Exception:
            pass   # 实现工任何意外都回落通用版式，不卡渲染
        try:
            if not self._segs():
                return {"ok": False, "error": "cut.json 是空的，先 arrange"}

            from ai import track as TR
            voice_path, voice_why, kind = TR.resolve(self.project)
            if kind != "person" and not voice_path:
                # 形态③ 还没配音：直接说清楚缺哪一步，别硬渲出一条无声片
                return {"ok": False,
                        "error": f"这一期没有音轨：{voice_why}。"
                                 "先点「生成配音」再渲染。"}
            if voice_why:
                self.emit("log", {"step": "render", "line": "音轨 → " + voice_why})

            cmd = [PY, "-m", "design.render", "--project", self.project]
            if t0 is not None:
                cmd += ["--t0", str(t0)]
            if t1 is not None:
                cmd += ["--t1", str(t1)]
            if voice_path and kind != "person":
                cmd += ["--voice", voice_path]
            # 音乐岗（2026-11-27）：music.json 有选好的曲子就自动垫进去
            # （render 端压到 18% 混在人声下，--bgm 链路 2026-11-23 就通了）
            try:
                from ai import music as MU
                m = MU.load(self.project)
                if m and m.get("path") and os.path.isfile(m["path"]):
                    cmd += ["--bgm", m["path"]]
                    self.emit("log", {"step": "render",
                                      "line": "BGM → %s%s" % (m["track"],
                                              ("（BPM≈%s）" % m["bpm"]) if m.get("bpm") else "")})
            except Exception:
                pass
            self.emit("progress", {"step": "render", "done": 0, "total": None})
            rc, tail = _run(cmd, timeout=7200, on_line=self._emit_render_line)
            if rc != 0:
                self.emit("step", {"step": "render", "state": "fail",
                                   "error": "; ".join(tail[-3:])[:200]})
                return {"ok": False, "error": f"渲染失败（exit {rc}）：{'; '.join(tail[-3:])}"[:300]}
            # 找产物：render.py 默认产物名 film_0_<total>.mp4，扫最新的
            mp4s = []
            for f in os.listdir(self.project):
                if f.startswith("film_") and f.endswith(".mp4"):
                    p = os.path.join(self.project, f)
                    mp4s.append((os.path.getmtime(p), p))
            if not mp4s:
                return {"ok": False, "error": "渲染退出码 0 但找不到产物 film_*.mp4"}
            path = sorted(mp4s)[-1][1]
            # 成片副本随用户（2026-11-26 拍板）：films_dir 设了就复制一份
            # 过去（<films_dir>/<任务名>/），原片仍留在任务目录防断链。
            try:
                from workbench import store as _S
                films = _S.dir_setting("films_dir")
                if films:
                    dest_dir = os.path.join(films, os.path.basename(self.project))
                    os.makedirs(dest_dir, exist_ok=True)
                    shutil.copy2(path, os.path.join(dest_dir, os.path.basename(path)))
            except Exception:
                pass                      # 副本失败不影响出片
            self.emit("step", {"step": "render", "state": "done",
                               "info": os.path.basename(path)})
            self._rec("render", "done", outputs=[path],
                      note="成片 %s" % os.path.basename(path))
            # 成片门禁（2026-11-29 接入）：跑 _ref/huashu-art-motion/film_gate.py
            # 量「翻页式 PPT 感」。这个脚本在盘上躺了半个月、ai/ 层零引用，
            # 第一次跑就量出 91% 的帧静止、58% 时长被页眉页码框着。
            # 只报告不拦交付 —— 拦不拦是策略层的事，不是门禁层的事。
            gate_info = None
            if t0 is None and t1 is None:
                try:
                    from ai import gate as GATE
                    g = GATE.film_gate(path)
                    if g.get("ok"):
                        gate_info = {k: g.get(k) for k in
                                     ("verdict", "light", "summary", "why", "look")}
                        self.emit("log", {"step": "render",
                                          "line": "成片门禁 → " + GATE.film_gate_text(g)})
                    else:
                        self.emit("log", {"step": "render",
                                          "line": "成片门禁没跑成：" + str(g.get("error"))[:100]})
                except Exception as e:
                    self.emit("log", {"step": "render",
                                      "line": "成片门禁跳过：%s" % str(e)[:80]})
                # S9 VLM 终检（方案 VLM 位置③）：抽帧 vs 编排承诺核对。
                # 只报告不拦交付——拦不拦是策略层的事。编排模式才跑
                # （终检依据=编排表承诺；旧版式没有承诺可对）。
                if (cut.get("_source") == "choreography"):
                    try:
                        fr = GATE.final_check(path, self.project)
                        if fr.get("ok"):
                            gate_info = gate_info or {}
                            gate_info["final_check"] = {
                                "verdict": fr.get("verdict"),
                                "issues": (fr.get("issues") or [])[:3]}
                            self.emit("log", {"step": "render",
                                              "line": "VLM 终检 → %s%s" % (
                                                  fr.get("verdict"),
                                                  ("；" + "；".join((fr.get("issues") or [])[:2]))
                                                  if fr.get("issues") else "")})
                        else:
                            self.emit("log", {"step": "render",
                                              "line": "VLM 终检未跑：" + fr.get("error", "")[:100]})
                    except Exception as e:
                        self.emit("log", {"step": "render",
                                          "line": "VLM 终检跳过：%s" % str(e)[:80]})
            return {"ok": True, "path": path,
                    "url": "/media/" + os.path.basename(path),
                    "name": os.path.basename(path),
                    "gate": gate_info}
        except Exception as e:
            self.emit("step", {"step": "render", "state": "fail", "error": str(e)[:200]})
            self._rec("render", "fail", note=str(e)[:120])
            return {"ok": False, "error": f"渲染异常：{e!r}"[:300]}

    # ══════════════ 6. check_cut ══════════════
    def check_cut(self, target_sec: float = None, expect_seg_n: int = None):
        """M5 自检（S9 换血 2026-12-01）：判据分级重构。

        ★ 主判据 = 声画对位率（方案 8.16 B 项）：编排模式（cut.json
          _source=choreography）下机械测「画面真的在承诺的时刻换了没」。
          <75% 或 SFX 系统性漂移 = 重排级失败。
        ★ 否决项（机械底线，保留）：空段/超长段/形态单调/时长段数偏差。
        ★ 报告项（永不作为设计目标——2026-11-29 频闪事故宪法）：人像占比、
          fast_ratio 类旧指标只报告不进判据。
        非编排模式没有 resolved → 主判据如实标注不适用，不冒充。"""
        cut = self._cut()
        segs = self._segs()
        total = float(cut.get("total") or 0)
        fails = []
        is_choreo = cut.get("_source") == "choreography"

        # ── 主判据：声画对位率（编排模式专属）──
        align = None
        if is_choreo:
            from ai import alignment as ALG
            mp4 = self._latest_film()
            if mp4:
                align = ALG.measure(self.project, mp4)
                if align.get("ok"):
                    if not align["pass"]:
                        why = []
                        if align["rate"] < ALG.ALIGN_PASS:
                            why.append("对位率 %.0f%% < %.0f%%" % (
                                align["rate"] * 100, ALG.ALIGN_PASS * 100))
                        if align.get("drift"):
                            why.append("SFX 系统性漂移")
                        fails.append("声画对位不达标（%s）——按承诺时刻重排"
                                     % "；".join(why))
                    self.emit("log", {"step": "check",
                                      "line": ALG.text(align)})
                else:
                    self.emit("log", {"step": "check",
                                      "line": "声画对位率未测：" + align.get("reason", "")})
            else:
                self.emit("log", {"step": "check",
                                  "line": "声画对位率未测：还没渲出成片"})
        else:
            self.emit("log", {"step": "check",
                              "line": "非编排模式（无编译表）：声画对位率主判据不适用，"
                                      "走机械否决项"})

        # ── 否决项 ──
        if not segs:
            return {"ok": True, "pass": 0, "fails": ["cut.json 是空的"],
                    "total": 0, "align": align}

        # 1 时长
        if target_sec:
            dev = abs(total - target_sec) / target_sec
            if dev >= CHECK_TARGET_DUR_TOL:
                fails.append(f"时长 {total:.0f}s，目标 {target_sec:.0f}s，偏差 {dev:.0%}")
        # 2 段数
        if expect_seg_n:
            dev = abs(len(segs) - expect_seg_n) / expect_seg_n
            if dev >= CHECK_SEG_N_TOL:
                fails.append(f"段数 {len(segs)}，预估 {expect_seg_n}，偏差 {dev:.0%}")
        # 3 空段/超长段
        bad = [s.get("i") for s in segs
               if float(s.get("cut_out", 0)) - float(s.get("cut_in", 0)) <= 0.05
               or float(s.get("cut_out", 0)) - float(s.get("cut_in", 0)) > CHECK_SEG_MAX_S]
        if bad:
            fails.append(f"空段或超长段（> {CHECK_SEG_MAX_S:.0f}s）：段 {bad[:8]}")
        # 4 形态单调
        run, worst = 1, 1
        for a, b in zip(segs, segs[1:]):
            run = run + 1 if a.get("form") == b.get("form") else 1
            worst = max(worst, run)
        if worst > CHECK_MONO_RUN:
            fails.append(f"连续 {worst} 段同一形态，画面单调")
        # 5 人像段占比（审计 P1-3 改口径）——
        #   原来按 form=="full" 数「全屏段」当人像，可全屏形态渲染出来也是人像，
        #   全片真人却报「0% 不达标」（假失败）；无人像任务更是永远卡 4/5。
        #   改成数「有人像的段」：shot==talking 就是人像段；无人像任务（track
        #   不是 person）整项跳过。阈值 25%~45% 对口播片常偏窄（真人片常 100%
        #   全屏），降级为提示不计入 fails —— 自检不为审美口径拦成片。
        #   降级为提示不计入 fails —— 自检不为审美口径拦成片。
        # S9 分级：人像占比=报告项（永不作设计目标）；判据计数改为
        # 「机械否决项数 + 主判据」——编排模式 n_items=5（对位率+4 否决），
        # 非编排 4（4 否决）。
        ratio = None
        from ai import track as TR
        _v, _w, kind = TR.resolve(self.project)
        if kind == "person":
            talk_n = sum(1 for s in segs if s.get("shot") == "talking")
            ratio = talk_n / len(segs)
            if not (CHECK_PORTRAIT_LO <= ratio <= CHECK_PORTRAIT_HI):
                self.emit("log", {"step": "check",
                                  "line": f"人像段占比 {ratio:.0%}（报告项，参考区间 "
                                          f"25%~45%，不计入失败——指标只否决不设计）"})
        n_items = 5 if is_choreo else 4

        n_pass = n_items - len(fails)
        result = {"ok": True, "pass": n_pass, "fails": fails,
                  "items": n_items,
                  "total": total, "seg_n": len(segs),
                  "portrait": round(ratio, 2) if ratio is not None else None,
                  "align": ({"rate": align["rate"], "pass": align["pass"],
                             "drift": align.get("drift"),
                             "n_hit": align.get("n_hit"),
                             "n_expect": align.get("n_expect")}
                            if align and align.get("ok") else align),
                  "mode": "choreography" if is_choreo else "legacy"}
        # 经验账本（task #8）：自检结果入账。同一任务多次 check ≈ 返工，
        # 库健康看板用它算「一次通过率」近似。
        # P0-1（2026-11-30）：verdict 改 good/bad 二值（旧 warn 不进计数聚合），
        # 返工判定交给 subject_rep（同任务第二次 check = harmful+1）。
        try:
            from ai import experience as EXP
            EXP.log("check", task=os.path.basename(self.project.rstrip("/\\")),
                    subject="check_cut",
                    verdict="good" if not fails else "bad",
                    note="自检 %d/%d%s" % (n_pass, n_items,
                                          ("；" + "; ".join(fails[:2])) if fails else ""))
        except Exception:
            pass
        self.emit("step", {"step": "check", "state": "done" if not fails else "warn",
                           "info": f"自检 {n_pass}/{n_items}", "fails": fails})
        self._rec("check", "done" if not fails else "warn",
                  outputs=[os.path.join(self.project, "cut.json")],
                  note="自检 %d/%d" % (n_pass, n_items))
        # 失败出口（2026-12-01 他拍板改口径）：剪映草稿导出已砍除——
        # 导出是保真度降级（文字变默认字体/组件重压缩/还要手动抠像），
        # 失败时正确动作=如实报告失败项，请用户指方向，对话重调重渲。
        if fails:
            result["next"] = "report_and_ask"
        return result

    # ══════════════ 7. preview ══════════════
    def preview(self, url: str = None):
        """登记一个预览地址，让前端播。本身无副作用。"""
        self._preview_url = url
        self.emit("preview", {"url": url})
        return {"ok": True, "url": url}

    def ask_material(self, items=None, reason: str = ""):
        """素材缺口上报（2026-11-28 他拍板）：把补材清单格式化成用户看得懂的
        行动清单，emit say 直接进对话流。调用前提=自给手段已穷尽（见 schema）。"""
        items = items or []
        if not items:
            return {"ok": False, "error": "items 为空，至少列一条"}
        WAY = {
            "path": "把软件地址/路径发我（我用无头浏览器自动截，不用你动手）",
            "paste": "你截几张图，Ctrl+V 直接粘贴进对话栏（截图和文件都能粘）",
        }
        lines = ["这几样画面必须用真实软件界面/真实数据，我模拟和联网截都做不到，需要你补："]
        for i, it in enumerate(items, 1):
            w = WAY.get(it.get("way"), it.get("way", ""))
            lines.append("%d. %s — %s\n   怎么给：%s%s" % (
                i, it.get("software", "?"), it.get("screen", ""),
                w, ("\n   规格：" + it["spec"]) if it.get("spec") else ""))
        if reason:
            lines.append("用在哪：" + reason)
        lines.append("给齐后在对话里说一声，我接着跑；暂时不给也行——对应段落先按模拟画面出占位，最后统一替换。")
        self.emit("say", {"text": "\n".join(lines)})
        return {"ok": True, "count": len(items), "asked": items}

    # ══════════════ 进化层两个口（规矩见 workbench/evolve.py 开头）══════════════
    def propose_rule(self, target: str, name: str, desc: str, rule_file: str,
                     niche: str = ""):
        """提交一条规律 → 只进待确认池，**不动正式库**。

        为什么只进池子：自动入库 = 模型自己改自己的评分标准，
        跑偏了没人拦。用户定的规矩是「先谈，确认后入库」。
        """
        from workbench import evolve as EV
        r = EV.propose({"target": target, "name": name, "desc": desc,
                        "rule_file": rule_file, "niche": niche,
                        "source": "总调度（对话提议）"})
        self.emit("step", {"step": "evolve", "state": "done" if r.get("ok") else "fail",
                           "info": ("进待确认池：" + name) if r.get("ok")
                                   else (r.get("error") or "")[:80]})
        return r

    def confirm_rule(self, rule_id: str, decision: str = "update"):
        """用户点头后入库（自动拍快照）。

        ★ 只有在用户明确表态后才许调。模型自己调 = 绕过确认，属于越权。
        """
        from workbench import evolve as EV
        r = EV.confirm(rule_id, decision)
        self.emit("step", {"step": "evolve", "state": "done" if r.get("ok") else "fail",
                           "info": r.get("msg") or r.get("error") or ""})
        return r

    # ══════════════ 试验零件通道（2026-11-26 他拍板：先用后入库）══════════════
    # 旧逻辑「造件→入库→拿id→挂载」废弃：用户没法看代码决定入不入库，
    # 只有看到成片效果才有资格拍板。现在造完直接渲染，人工审核成片后转正/丢弃。
    def design_part(self, name: str, desc: str, apply_js: str,
                    hold: float = 2.0, kind: str = "效果"):
        """造一个试验件：立即生效可渲染，不经过入库审批。

        apply_js 契约（渲染端每帧调用）：apply(scene, seg, lt, t)
          scene=本段场景容器DOM；seg=段数据(只读)；lt=段内秒(0起)；t=全片秒。
          DOM 幂等自建（首次 create，之后 update）；只读入参，
          禁 Date.now()/Math.random()/CSS animation（静态帧复用依赖确定性）。
          动效时长写 hold（静态帧判定按它放行动画区间）。
        """
        from workbench import trial_parts as TP
        r = TP.design(name=name, desc=desc, apply_js=apply_js, hold=hold,
                      kind=kind, task=self.project or "")
        self.emit("step", {"step": "evolve",
                           "state": "done" if r.get("ok") else "fail",
                           "info": ("试验件生效：" + str(r.get("id"))) if r.get("ok")
                                   else (r.get("error") or "")[:100]})
        return r

    def promote_part(self, part_id: str, note: str = ""):
        """试验件转正入库。★ 只有用户看过成片、明确说效果好/入库才能调。"""
        from workbench import trial_parts as TP
        shot = os.path.basename(self.project) if self.project else ""
        r = TP.promote(part_id, note, shot=shot or "对话操作")
        # 经验账本（P0-1 ACE 计数器）：工具路径转正 = helpful+1
        # （UI 成片确认卡路径由 server 写账，两条路互不重复）
        if r.get("ok"):
            try:
                from ai import experience as EXP
                EXP.log("part_promote", task=shot, subject=part_id, verdict="good",
                        part_ids=[part_id], note=note or "工具路径转正")
            except Exception:
                pass
            from ai import curator as CU
            if shot:
                CU.run_async(shot)     # Curator 岗：成片确认后自动提炼补记
        self.emit("step", {"step": "evolve",
                           "state": "done" if r.get("ok") else "fail",
                           "info": r.get("msg") or r.get("error") or ""})
        return r

    def drop_part(self, part_id: str, reason: str = ""):
        """丢弃试验件（效果不好）。"""
        from workbench import trial_parts as TP
        shot = os.path.basename(self.project) if self.project else ""
        r = TP.drop(part_id, reason, shot=shot or "对话操作")
        # 经验账本（P0-1）：工具路径弃用 = harmful+1
        if r.get("ok"):
            try:
                from ai import experience as EXP
                EXP.log("part_drop", task=shot, subject=part_id, verdict="bad",
                        part_ids=[part_id], note=reason or "工具路径弃用")
            except Exception:
                pass
            from ai import curator as CU
            if shot:
                CU.run_async(shot)         # Curator 岗：差评也是教材
        self.emit("step", {"step": "evolve",
                           "state": "done" if r.get("ok") else "fail",
                           "info": r.get("msg") or r.get("error") or ""})
        return r

    def fuse_rule(self, cluster_id: str, source_id: str, instruction: str = ""):
        """把一条待融合规则并进目标风格簇（2026-11-27 他拍板：文案规则库
        只存融合簇，不存单视频拆解件；多条融合、好的替换差、增量演进）。

        cluster_id  目标簇规则 id（sr_xxx），传 "new" 则按 source 语义新建一簇；
        source_id   待融合条目 id（蒸馏产物默认 fused:pending）。
        instruction 用户附加要求（如「把 13 号的品控段加强」），可选。
        """
        self.emit("step", {"step": "fuse_rule", "state": "run"})
        try:
            from workbench import store as S
            lib = S.get_script_lib()
            items = {x["id"]: x for x in lib["items"]}
            if cluster_id != "new" and cluster_id not in items:
                return {"ok": False, "error": f"目标簇不存在：{cluster_id}（现有簇："
                        + "、".join(x["id"] + "=" + x["name"] for x in lib["items"]
                                    if x.get("fused")) + ")"}
            if source_id not in items:
                return {"ok": False, "error": f"待融合条目不存在：{source_id}"}
            src = items[source_id]
            src_text = (src.get("rule_file") or "").strip()
            if not src_text:
                return {"ok": False, "error": "待融合条目没有正文"}

            if cluster_id == "new":
                cluster = None
                target_name = "新风格簇"
            else:
                cluster = items[cluster_id]
                target_name = cluster["name"]

            llm = self._llm("script")
            prompt = (
                "你在维护一个口播文案「风格簇规则库」。库的形态：每条规则是一簇的融合"
                "（多条对标视频蒸馏聚合，不是一条视频一份），持续投喂新拆解时做增量融合。\n\n"
                f"【目标簇：{target_name}】\n"
                + (cluster["rule_file"] if cluster else "（空——这是新簇的第一条成员）")
                + f"\n\n【待融合的新拆解：{src.get('name')}】\n{src_text}\n\n"
                + (f"【用户附加要求】{instruction}\n" if instruction else "")
                + "融合纪律：\n"
                "1. 好的替换差：新拆解里比簇里更具体/更可执行的做法，替换簇里泛化的旧表述；\n"
                "2. 增量合并：簇里没有的新机制/新句式/新禁做项，并入对应章节；\n"
                "3. 去伪精度：单条视频实测的占比/秒数是风格特征不是硬标准，并入时软化为定性描述；\n"
                "4. 冲突裁决：两种写法都对但互斥时，保留更通用的，把另一种写成变体；\n"
                "5. 保持簇的既有章节结构（段落骨架/时长分配/句子习惯/绝对不做/句式模板），"
                "不要推倒重来；输出合并后的**簇全文**（markdown），不要输出解释。\n"
                "6. 成员清单：在开头 > 来源块补上新成员名。")
            out = (llm.chat([{"role": "user", "content": prompt}]) or "").strip()
            if len(out) < 200:
                return {"ok": False, "error": f"融合产出太短（{len(out)} 字），放弃写入"}
            # 剥掉可能的 ``` 包裹
            if out.startswith("```"):
                out = out.split("\n", 1)[1].rsplit("```", 1)[0].strip()

            new_mem = (cluster.get("members") if cluster else []) + [source_id]
            if cluster:
                cluster["rule_file"] = out
                cluster["members"] = new_mem
                cluster["source"] = (cluster.get("source") or "") + \
                    f" | +{src.get('name')}@20261127"
                cluster["fused"] = True
            else:
                import hashlib
                new_id = "sr_" + hashlib.md5(
                    (src.get("name") + str(len(out))).encode()).hexdigest()[:8]
                cluster = {
                    "id": new_id, "name": f"风格簇·{src.get('name','新簇')[:14]}",
                    "desc": (src.get("desc") or "")[:80],
                    "rule_file": out, "source": f"新建簇，首条成员 {src.get('name')}",
                    "mounted": False, "fused": True, "members": new_mem,
                }
                lib["items"].append(cluster)
                cluster_id = new_id
            # 源条目消费掉（归档，只移不删）
            import json as _json
            lib["items"] = [x for x in lib["items"] if x["id"] != source_id]
            from workbench import store as _S
            _arch = os.path.join(os.path.dirname(os.path.abspath(
                __import__("workbench.store", fromlist=["x"]).__file__)),
                "data", "script_lib_archived.json")
            arch = {"archived_at": "", "items": []}
            if os.path.exists(_arch):
                try:
                    arch = _json.load(open(_arch, encoding="utf-8"))
                except Exception:
                    pass
            src["archived_reason"] = f"已并入 {cluster_id} @2026-11-27"
            arch["items"].append(src)
            arch["archived_at"] = "2026-11-27"
            _json.dump(arch, open(_arch, "w", encoding="utf-8"),
                       ensure_ascii=False, indent=1)
            S.save_script_lib(lib)
            self.emit("step", {"step": "fuse_rule", "state": "done",
                               "info": f"{src.get('name')} → {cluster['name']}"})
            return {"ok": True, "cluster_id": cluster_id,
                    "cluster_name": cluster["name"], "members": len(new_mem),
                    "chars": len(out), "msg": f"已并进「{cluster['name']}」，"
                    f"簇现有 {len(new_mem)} 名成员，源条目已归档"}
        except Exception as e:
            self.emit("step", {"step": "fuse_rule", "state": "fail", "info": str(e)})
            return {"ok": False, "error": str(e)}

    # ══════════════ 9d. edit_part（零件对话编辑，2026-11-27 他拍板「很重要」）══════════════
    # 他原话逻辑：零件看着还行但有小错误 → 对话里说一声，总调度派人改码再渲染，
    # 直到没问题。改码走 render 岗（glm-5.4 最强码模），语法校验不过自动带报错重试。
    def edit_part(self, part_id: str, instruction: str):
        """按用户的修改指令改一个已有零件的 apply 代码。

        改完自动重出该零件的动效缩略图，用户去零件库看 GIF 判断改没改对；
        本片要看到实际效果再重新渲染。坏代码绝不落盘（trial_parts.edit 会回滚）。
        """
        from workbench import trial_parts as TP
        from ai import knowledge as _KB
        # 取现状（试验件注册表优先，正式库兜底）
        cur = next((x for x in TP.items() if x["id"] == part_id), None)
        if not cur:
            try:
                _S = _KB._store()
                cur = next((x for x in (_S.get_parts().get("items") or [])
                            if x.get("id") == part_id), None)
            except Exception:
                cur = None
        if not cur:
            return {"ok": False, "error": f"没有这个零件：{part_id}"}
        code = (cur.get("code") or "").strip()
        if not code or code.startswith("{"):
            return {"ok": False,
                    "error": f"{part_id} 没有可执行代码（规格卡）——想要它的效果先调 convert_spec 转成真零件"}

        prompt = (
            "修改下面这个动效零件的 JS 代码。用户的修改指令是硬要求，逐条落实。\n\n"
            f"零件名：{cur.get('name')}\n"
            f"用途：{cur.get('desc')}\n"
            f"用户修改指令：{instruction}\n\n"
            f"当前代码：\n{code[:6000]}\n\n"
            "代码契约（必须严格遵守）：\n"
            "- 只输出修改后的**完整** JS 函数，签名 apply(scene, seg, lt, t)，"
            "不要解释、不要 markdown 代码块、不要输出 diff。\n"
            "  scene=本段场景容器 DOM（节点幂等自建：没有就 createElement 挂上、有就更新样式；"
            "根节点必须 scene.querySelector 在场景内查找，禁止全局 getElementById）；\n"
            "  seg=段数据（只读，可用 text/headline/bubbles/form/role/palette 等）；\n"
            "  lt=段内秒（0 起）；t=全片秒。\n"
            "- 确定性铁律：禁 Date.now()/Math.random()/CSS animation（离线渲染按 __seek(t) "
            "逐帧驱动，随机性会毁掉静态帧复用）；动效一律用 lt 相对时间算进度。\n"
            "- 只改用户指令点到的部分，没提到的行为保持原样——这是修零件不是重造。"
        )
        llm = self._llm("render")
        llm.cfg["thinking"] = {"type": "disabled"}
        llm.cfg["max_tokens"] = 8192
        ok, err, js = False, "", ""
        for attempt in (1, 2):
            _p = prompt if attempt == 1 else (
                prompt + f"\n\n上次输出过不了 node 语法校验，报错：\n{err[:400]}\n"
                         "修正后重新输出完整函数（只输出函数本身）。")
            r = llm.chat([{"role": "user", "content": _p}])
            js = re.sub(r"^```(?:javascript|js)?\s*|\s*```$",
                        "", (r.get("text") or "").strip(), flags=re.S).strip()
            ok, err = TP._syntax_check(js)
            if ok:
                break
        if not ok:
            self.emit("step", {"step": "evolve", "state": "fail",
                               "info": f"零件改码失败：{part_id}"})
            return {"ok": False, "error": f"改后的代码过不了语法校验：{(err or '')[:200]}"}

        rr = TP.edit(part_id, js, note=instruction, task=self.project or "")
        if not rr.get("ok"):
            self.emit("step", {"step": "evolve", "state": "fail",
                               "info": (rr.get("error") or "")[:100]})
            return rr
        # 单件重出缩略图（不 --force 全量，几秒完事）
        thumb = ""
        try:
            tr = subprocess.run(
                ["node", os.path.join(ROOT, "engine", "gen_part_thumbs.js"),
                 "--id=" + part_id],
                capture_output=True, text=True, timeout=180,
                cwd=ROOT)
            thumb = "done" if tr.returncode == 0 else "thumb_fail"
        except Exception:
            thumb = "thumb_fail"
        rr["thumb"] = thumb
        rr["instruction"] = instruction
        self.emit("step", {"step": "evolve", "state": "done",
                           "info": f"零件已改：{part_id}（看零件库 GIF 确认，本片生效要重渲）"})
        return rr

    # ══════════════ 9c. convert_spec（规格卡按需转真零件，2026-11-26 他拍板）══════════════
    # 他拍板原话逻辑：不要没法渲染的东西；总调度发现想要的语义只挂在规格卡上
    # → 现场按规格造 → 造完立即生效可渲染 → 看成片：好用 promote_part 转正，
    # 不好 drop_part 弃用。按需转，不批量转。
    def convert_spec(self, spec_id: str, hold: float = 2.0):
        """把库里的规格卡（pt_*：只有参数说明、没有可执行代码）现场转成试验件。

        生成走 reverse 环节的 LLM（反拆=视觉组件，语义对口，本来就该会画）。
        语法校验不过自动带报错重试一次，还不行就如实报错——坏代码绝不落盘。
        """
        from ai import knowledge as _KB   # 它在模块导入时已把 workbench 挂进 sys.path
        _S = _KB._store()
        items = _S.get_parts().get("items") or []
        spec = next((x for x in items if x.get("id") == spec_id), None)
        if not spec:
            return {"ok": False, "error": f"库里没有规格卡 {spec_id}"}
        code = (spec.get("code") or "").strip()
        if code and not code.startswith("{"):
            return {"ok": False,
                    "error": f"{spec_id} 的 code 已是可执行代码不是规格卡，别重复转换"}

        prompt = (
            "把下面这个「组件规格卡」写成一段可执行的 JS 动效代码。\n\n"
            f"组件名：{spec.get('name')}\n"
            f"用途：{spec.get('desc')}\n"
            f"规格（params=可调参数及默认值，how=实现思路——参考即可，不必逐条照搬）：\n"
            f"{code[:3000]}\n\n"
            "代码契约（必须严格遵守）：\n"
            "- 只输出一个 JS 函数，签名 apply(scene, seg, lt, t)，不要解释、不要 markdown 代码块。\n"
            "  scene=本段场景容器 DOM（节点幂等自建：没有就 createElement 挂上、有就更新样式）；\n"
            "  seg=段数据（只读，可用 text/headline/bubbles/form/role 等——文案只取段数据，不编内容）；\n"
            "  lt=段内秒（0 起）；t=全片秒。\n"
            "- 确定性铁律：禁 Date.now()/Math.random()/CSS animation（离线渲染按 __seek(t) 逐帧驱动，"
            "随机性会毁掉静态帧复用）；入场动效一律用 lt 相对时间算进度。\n"
            f"- 动效时长约 {hold} 秒；颜色默认值取规格里的 accentColor 类参数，没有就用中性色。\n"
        )
        llm = self._llm("reverse")
        # 思考型模型造码必须关思考（2026-11-27 批量转换实测）：deepseek-v4.1-flash
        # 的 budget_tokens 被渠道无视，reasoning 烧满 max_tokens 正文为空；
        # type:"disabled" 才有效。组件函数不需要长考。
        llm.cfg["thinking"] = {"type": "disabled"}
        llm.cfg["max_tokens"] = 8192
        from workbench import trial_parts as TP
        ok, err, js = False, "", ""
        for attempt in (1, 2):
            _p = prompt if attempt == 1 else (
                prompt + f"\n\n上次输出过不了 node 语法校验，报错：\n{err[:400]}\n"
                         "修正后重新输出完整函数（只输出函数本身）。")
            r = llm.chat([{"role": "user", "content": _p}])
            js = re.sub(r"^```(?:javascript|js)?\s*|\s*```$", "",
                        (r.get("text") or "").strip(), flags=re.S).strip()
            ok, err = TP._syntax_check(js)
            if ok:
                break
        if not ok:
            return {"ok": False, "error": f"生成的代码过不了语法校验：{(err or '')[:200]}"}

        rr = TP.design(
            name=str(spec.get("name") or spec_id)[-40:],
            desc=(spec.get("desc") or "") + f"（来源：规格卡 {spec_id} 按需转换）",
            apply_js=js, hold=hold,
            kind={"layout": "版式"}.get(spec.get("kind"), spec.get("kind") or "效果"),
            task=self.project or "", source="规格卡按需转换")
        if rr.get("ok"):
            rr["spec_id"] = spec_id
            self.emit("step", {"step": "evolve", "state": "done",
                               "info": f"规格卡已转试验件：{rr.get('id')}（看成片后 promote/drop）"})
        else:
            self.emit("step", {"step": "evolve", "state": "fail",
                               "info": (rr.get("error") or "")[:100]})
        return rr

    # ══════════════ 10. distill_ref / reverse_ref（拆对标，必须能被总调度调用）
    # 2026-11-24 用户原话：「蒸馏反拆必须进工具集，必须让总调度监测到」
    # 之前这两个能力只有界面按钮能触发，总调度在 SYSTEM 里被明令「不走你的工具集」，
    # 于是它看得见库里有几条规则，却没法自己拆一条 —— 这是最典型的孤岛。
    # 现在统一走 workbench/feed_ref.py（和界面按钮同一条实现，不另写一份）。
    def distill_ref(self, link: str = "", local: str = "", track: str = ""):
        """对标文案蒸馏：一条对标视频 → 写作规则（产出落 _ref/<时间戳>_distill）。"""
        return self._feed_ref("copy", link, local, track)

    def reverse_ref(self, link: str = "", local: str = "", track: str = ""):
        """对标视频反拆：一条对标视频 → 可视组件（产出落 _ref/<时间戳>_reverse）。"""
        return self._feed_ref("visual", link, local, track)

    # ══════════════ 13. organize_library（归拢库，分类不预设）
    # 2026-11-26 用户拍板：不预设分类/模块，分类是动态的，由 AI 总调度归拢。
    # 库的分类体系 = tags[]（开放标签）+ 命名簇，全部由 Agent 现场定义与演化；
    # UI 页签从数据聚合动态生成。每次写操作自动备份 + 流水（可回退）。
    def organize_library(self, action: str, ids="", tags="", old="", new="",
                         name="", members="", keep="", kind="part", desc=""):
        """库归拢总入口。action:
          list_tags  看当前标签体系与簇（归拢前先看，归拢后复查）
          tag/untag  给零件/风格打标去标（ids 多个用逗号隔开）
          rename_tag 标签改名（old→new，全库同步）
          cluster    建命名簇（name + members 逗号隔开；action 参数借用 kind 传 create/update/dissolve）
          merge      合并重复条目（keep=保留的主条目 id）
        """
        from workbench import organize as OR
        ids_l = [x.strip() for x in (ids or "").split(",") if x.strip()]
        tags_l = [x.strip() for x in (tags or "").split(",") if x.strip()]
        mem_l = [x.strip() for x in (members or "").split(",") if x.strip()]
        if action == "list_tags":
            r = OR.list_tags()
        elif action in ("tag", "untag"):
            if not ids_l or not tags_l:
                return {"ok": False, "error": "tag/untag 需要 ids 和 tags（逗号分隔）"}
            r = OR.tag(ids_l, tags_l, kind) if action == "tag" else OR.untag(ids_l, tags_l, kind)
        elif action == "rename_tag":
            if not old or not new:
                return {"ok": False, "error": "rename_tag 需要 old 和 new"}
            r = OR.rename_tag(old, new)
        elif action == "cluster":
            if not name:
                return {"ok": False, "error": "cluster 需要 name"}
            r = OR.cluster(name, mem_l, kind or "create", desc)
        elif action == "merge":
            if not ids_l or not keep:
                return {"ok": False, "error": "merge 需要 ids（要合并的）和 keep（保留的）"}
            r = OR.merge(ids_l, keep, kind)
        else:
            return {"ok": False, "error": "未知 action: %s" % action}
        self.emit("step", {"step": "organize", "state": "done" if r.get("ok") else "fail",
                           "info": "归拢 %s" % action})
        return r

    # ══════════════ 14. manage_library（库管理组：保存入库/挂载/组装风格）
    # 2026-11-26 步骤3：把只有界面按钮能做的库管理动作开放给总调度。
    # 和界面按钮同一条实现（feed_ref.save_* / store.toggle_*），不另写一份。
    def manage_library(self, action: str, kind: str = "", file: str = "",
                       workdir: str = "", name: str = "", desc: str = "",
                       rid: str = "", on: bool = False, parts: str = ""):
        """action:
          list      看库现状（规则+风格，带挂载状态）——挂载/组装前先看
          save_ref  拆对标产物入库：kind=copy|visual；file 或 workdir 二选一。
                    ★ 必须用户看过产物、点头命名之后才许调（不替用户做主）
          mount     挂载/卸载：kind=rule（写稿吃 script_lib 挂载规则）|style（渲染吃挂载版式）；rid + on
          set_parts 组装风格：rid=风格id，parts=零件id逗号分隔（整体替换）
        """
        import glob as _glob
        from workbench import store as S
        if action == "list":
            rules = S.get_script_lib().get("items") or []
            styles = S.get_styles().get("items") or []
            # 读侧取证（2026-11-26 落库即 commit）：库文件最近一次入库记录
            from workbench.gitlog import last_commit
            git = {os.path.basename(p): last_commit(p)
                   for p in (S.SCRIPT_FILE, S.STYLE_FILE, S.PART_FILE)}
            r = {"ok": True, "git": git,
                 "rules": [{"id": x.get("id"), "title": (x.get("title") or x.get("name") or "")[:40],
                            "mounted": bool(x.get("mounted"))} for x in rules],
                 "styles": [{"id": x.get("id"), "name": x.get("name") or "",
                             "mounted": bool(x.get("mounted")),
                             "parts_n": len(x.get("parts") or [])} for x in styles]}
        elif action == "save_ref":
            import workbench.feed_ref as FR
            if not name:
                return {"ok": False, "error": "save_ref 需要 name（用户定的风格名）"}
            if kind == "copy":
                md = file or os.path.join(workdir, "copy_rule.md")
                r = FR.save_copy_style(md, name, desc or "总调度蒸馏入库")
            elif kind == "visual":
                md = file
                if not md and workdir:
                    cand = sorted(_glob.glob(os.path.join(workdir, "library", "*.md")))
                    md = cand[0] if cand else ""
                if not md or not os.path.exists(md):
                    return {"ok": False, "error": "找不到反拆产物 md（给 file 或 workdir）"}
                frames = _glob.glob(os.path.join(workdir, "frames", "*")) if workdir else []
                forms = sorted(_glob.glob(os.path.join(workdir, "library", "form_*.json")))
                r = FR.save_visual_style(md, name, desc or "总调度反拆入库",
                                         author="总调度", frames=frames,
                                         form_file=(forms[0] if forms else ""))
            else:
                return {"ok": False, "error": "save_ref 的 kind 是 copy|visual"}
            # 落库即 commit（2026-11-26 拍板）：白名单只加本次产物 + 三个库文件
            if r.get("ok"):
                from workbench.gitlog import autocommit
                from workbench.store import DATA as _D
                paths = [r.get("rule") or r.get("code")]
                paths += [os.path.join(_D, x) for x in
                          ("script_lib.json", "parts.json", "styles.json")]
                for f in (r.get("forms") or []):        # form_*.json（相对路径）
                    paths.append(f if os.path.isabs(f)
                                 else os.path.join(os.path.dirname(r.get("code") or ""), f))
                if r.get("code"):                        # frames_<slug>/ 整目录
                    fdir = os.path.join(os.path.dirname(r["code"]),
                                        "frames_" + os.path.splitext(
                                            os.path.basename(r["code"]))[0][5:])
                    if os.path.isdir(fdir):
                        paths.append(fdir)
                gc = autocommit(paths, "save_ref:" + kind, name)
                r["git"] = gc
                if not gc.get("ok"):
                    self.emit("step", {"step": "library", "state": "warn",
                                       "info": "git 落库失败（主流程不受影响）: %s"
                                               % gc.get("error")})
        elif action == "mount":
            if not rid:
                return {"ok": False, "error": "mount 需要 rid"}
            if kind == "rule":
                S.toggle_script_mount(rid, bool(on))
            elif kind == "style":
                S.toggle_style_mount(rid, bool(on))
            else:
                return {"ok": False, "error": "mount 的 kind 是 rule|style"}
            r = {"ok": True, "mounted": rid, "on": bool(on)}
            # 挂载开关也是库数据（2026-11-26 落库即 commit）
            if kind == "rule":
                _gc_paths = [S.SCRIPT_FILE]
            else:
                _gc_paths = [S.STYLE_FILE]
            from workbench.gitlog import autocommit as _ac
            gc = _ac(_gc_paths, "mount:%s" % kind, rid)
            r["git"] = gc
        elif action == "set_parts":
            if not rid:
                return {"ok": False, "error": "set_parts 需要 rid（风格id）"}
            pl = [x.strip() for x in (parts or "").split(",") if x.strip()]
            # 写前备份（2026-11-26 冒烟教训：整体替换覆盖了原清单且无备份，找不回来）
            from workbench.organize import _backup, _log
            bk = _backup("styles.json")
            S.upsert_style(rid, {"parts": pl})
            _log({"op": "set_parts", "style": rid, "parts": pl, "backup": bk})
            r = {"ok": True, "style": rid, "parts_n": len(pl), "backup": bk}
        else:
            return {"ok": False, "error": "未知 action: %s" % action}
        self.emit("step", {"step": "library", "state": "done" if r.get("ok") else "fail",
                           "info": "库管理 %s" % action})
        return r

    def _cards_from_ref_result(self, r: dict, mode: str, res: dict) -> dict:
        """S12（2026-12-01）：拆解产物 → trial 配方卡。画面轨吃反拆 JSON+证据帧，
        文案轨吃蒸馏稿（LLM 说明体重写）。任何失败都如实返回不抛——产卡是
        进料的加强，不能因为卡挂了把已经等到的拆解产物一起丢掉。"""
        try:
            from ai import reverse_cards as RCV
            wd = r.get("workdir") or ""
            video = r.get("video") or ""
            if mode == "copy":
                cf = r.get("copy_file") or ""
                if not cf or not os.path.isfile(cf):
                    return {"error": "copy_rule.md 没落盘，文案卡没出处"}
                text = open(cf, encoding="utf-8", errors="replace").read()
                lm = self._llm("reverse")        # 岗位复用：反拆/改写判断型
                rr = RCV.card_from_copy(text, source_video=video, lm=lm)
                return ({"cards": [rr], "rejected": []} if rr.get("ok")
                        else {"error": rr.get("error", "?"), "rejected": []})
            # visual
            import glob as _g
            jsons = sorted(_g.glob(os.path.join(wd, "library", "code_*.json")))
            if not jsons:
                return {"error": "反拆 JSON 没落盘"}
            data = json.load(open(jsons[-1], encoding="utf-8"))
            slug = re.sub(r"^code_|\.json$", "",
                          os.path.basename(jsons[-1]), flags=re.I)
            frames_dir = os.path.join(os.path.dirname(jsons[-1]), "frames_" + slug)
            v = res.get("visual") or {}
            rr = RCV.cards_from_visual(
                data, source_video=video, frames_dir=frames_dir,
                shot_meta=v.get("shot_meta"))
            return rr
        except Exception as e:
            return {"error": "产卡失败：%r" % str(e)[:160], "rejected": []}

    def _feed_ref(self, mode: str, link: str, local: str, track: str):
        step = "distill" if mode == "copy" else "reverse"
        label = "文案蒸馏" if mode == "copy" else "视觉反拆"
        if not (link or local):
            return {"ok": False, "error": f"{label}要一条对标：给 link（抖音分享链接）或 local（本地视频路径）"}
        self.emit("step", {"step": step, "state": "run"})
        try:
            from workbench import feed_ref as F
            wd = os.path.join(self.project, "_ref",
                              time.strftime("%Y%m%d_%H%M%S") + "_" + step)
            r = F.run(video=local or None, link=link or None, mode=mode,
                      track=track or "知识分享", workdir=wd,
                      onstep=lambda m, d=None: self.emit("log", {"text": m}))
            if not r.get("ok"):
                self.emit("step", {"step": step, "state": "fail",
                                   "error": (r.get("error") or "")[:200]})
                _ev("warn", "ai:" + step, f"{label}没跑完：{(r.get('error') or '')[:120]}",
                    {"workdir": wd})
                return {"ok": False, "error": r.get("error") or f"{label}没跑完",
                        "workdir": wd, "steps": r.get("steps") or []}
            res = r.get("result") or {}
            out = {"ok": True, "workdir": r.get("workdir"), "mode": mode}
            # ── S12 对标吸收进料口（2026-12-01，方案 8.5/#15）：拆解产物
            #    自动产 trial 配方卡入配方库——生产只读配方库不读拆解件，
            #    拦截点在转正（成片确认卡）。产卡失败不拖垮反拆，如实报告。──
            out["cards"] = self._cards_from_ref_result(r, mode, res)
            if mode == "copy":
                c = res.get("copy") or {}
                txt = c.get("rule") or c.get("text") or ""
                out.update({"rule_chars": len(txt), "rule_preview": txt[:600],
                            "note": "规则还没入库。用户起名字点保存才进文案规则库/风格库。"})
                info = f"规则 {len(txt)} 字"
            else:
                v = res.get("visual") or {}
                out.update({"components": v.get("components", 0),
                            "shots": v.get("shots", 0),
                            "note": "组件还没入库。用户起名字点保存才进风格库。"})
                info = f"{v.get('components', 0)} 个组件"
                if v.get("shots"):
                    info += f" / {v['shots']} 镜资产清单"
            cards = out.get("cards") or {}
            if cards.get("error"):
                info += "；配方卡没出成（%s）" % cards["error"][:60]
            elif cards.get("cards"):
                info += "；trial 配方卡 %d 张已入配方库" % len(cards["cards"])
            self.emit("step", {"step": step, "state": "done", "info": info})
            # ★ 记一笔运行时事件：总调度下一轮会在「最近发生了什么」里看到，
            #   用户问「刚才拆的那条呢」它能答，不用猜。
            _ev("info", "ai:" + step, f"{label}完成：{info}",
                {"workdir": os.path.basename(wd or "")})
            return out
        except Exception as e:
            self.emit("step", {"step": step, "state": "fail", "error": str(e)[:200]})
            _ev("error", "ai:" + step, repr(e)[:200], {})
            return {"ok": False, "error": f"{label}失败：{e!r}"[:300]}


# ── 工具的 JSON Schema（喂给 dispatch 的 tool calling）──
# 描述写给模型看，要求它选对工具、给对参数。
_ROLE_CN = {"hook": "开场钩子", "twist": "反转", "context": "铺垫", "feature": "要点",
            "material": "素材", "proof": "佐证", "season": "过渡", "cta": "收尾"}


def script_markdown(doc, chars=None, est=None):
    """把 script.json 转成**人读的文稿**。

    用户原话（2026-11-24）：「口播脚本文案应该按照人类的阅读习惯，
    不应该采用代码的方式写，应该是按照写作的方式写」。
    2026-11-27 再拍板：写稿只出纯口播文案，**制作标注（段落职责/屏幕大字/
    小标签）一律不进 md** —— 那是分镜阶段的事，混进稿子里就是「文字PPT」的源头。
    所以这里只有：标题 + 统计行 + 正文段落，就是一篇能直接念的文章。
    """
    segs = doc.get("segments") or []
    if chars is None:
        chars = sum(len(s.get("text") or "") for s in segs)
    if est is None:
        est = chars / 4.4
    out = [f"# {doc.get('title') or '口播稿'}", "",
           f"{len(segs)} 段 · 约 {chars} 字 · 念下来约 {est:.0f} 秒", ""]
    for s in segs:
        t = (s.get("text") or "").strip()
        if t:
            out.append(t)
            out.append("")
    return "\n".join(out)


SCHEMAS = [
    {
        "type": "function",
        "function": {
            "name": "read_project",
            "description": "查看项目当前状态：段数、时长、形态分布、已有产物（代理/抠像/成片）。改稿或排错前先调这个。",
            "parameters": {"type": "object", "properties": {}},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "peek_library",
            "description": "只读查库菜单：kind=parts 零件库（返回真能渲染的零件 id+说明）/ styles 模板清单 / script_rules 文案规则库 / assets 写法与规范资产。编排/写稿/分镜时先看一眼再决定用库还是自造——库是供应商不是出发点。",
            "parameters": {
                "type": "object",
                "properties": {
                    "kind": {"type": "string", "enum": ["parts", "styles", "script_rules", "assets"],
                             "description": "查哪个库"},
                },
                "required": ["kind"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "recipes_search",
            "description": "配方库语义检索（向量+关键词混合）：搜动效/版式/转场/文案/口播配方卡。编排时按每镜语义搜卡，相中用卡名、来源标「库卡」；没有贴卡就自造（标 trial）。库是供应商不是出发点。",
            "parameters": {
                "type": "object",
                "properties": {
                    "query": {"type": "string", "description": "语义查询，如「对比砸条」「格子墙成果」「开场钩子」"},
                    "category": {"type": "string", "description": "可选类别过滤：motion/layout/transition/script/narration/sound/camera/template"},
                    "top_k": {"type": "integer", "description": "返回条数，默认 5"},
                },
                "required": ["query"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "recipes_read",
            "description": "读配方卡全文（含意图/参数表/已知坑/参考实现）。相中卡后读全文拿参数口径，别凭一句话就引用。",
            "parameters": {
                "type": "object",
                "properties": {
                    "card_id": {"type": "string", "description": "卡名或文件路径"},
                },
                "required": ["card_id"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "recipe_trial",
            "description": ("配方卡 trial 状态机（S12 对标吸收闭环）。反拆/蒸馏产出的"
                            "trial 卡自动入配方库，生产可检索选用；成片确认卡里用户拍板后"
                            "你来执行：action=promote 转正（用户点头才调，rename 可顺带改名）、"
                            "action=drop 弃用（成片效果不好）；action=list 看 trial 卡清单。"
                            "转正/弃用自动记经验账。"),
            "parameters": {
                "type": "object",
                "properties": {
                    "action": {"type": "string", "enum": ["list", "promote", "drop"],
                               "description": "list=看清单（默认）；promote=转正；drop=弃用"},
                    "name": {"type": "string", "description": "卡名（promote/drop 必给）"},
                    "rename": {"type": "string", "description": "转正时顺带改名（可选，英文小写连字符）"},
                    "note": {"type": "string", "description": "缘由一句话（进经验账）"},
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "curator_run",
            "description": ("Curator 岗手动跑一轮（P2，2026-12-02）。promote/drop 后已"
                            "自动跑——本工具只在你想补跑/复盘历史任务时用：读任务痕迹"
                            "（经验账+编排归因）→ 提炼配方卡补记/产 trial 卡，只追加不重写。"),
            "parameters": {
                "type": "object",
                "properties": {
                    "task": {"type": "string", "description": "任务 id（如 task_20261125_154747）"},
                },
                "required": ["task"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "page_write",
            "description": "实现工写逐镜动效页：自包含 HTML（内联 CSS/JS），必须实现 window.__seek(T)（T=全片绝对秒）+ 置 window.__READY__。只准写 pages/ 下的单层 .html。",
            "parameters": {
                "type": "object",
                "properties": {
                    "filename": {"type": "string", "description": "页面文件名，如 shot_01.html"},
                    "html": {"type": "string", "description": "完整 HTML 内容"},
                },
                "required": ["filename", "html"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "write_script",
            "description": "写口播稿。给主题（和可选语料、目标秒数），产出 script.json。规则无挂载门槛：你按这条视频的语境从规则库挑相关的 id 传 rules（库里没有合适的就不传，会拿到全库摘要菜单自行取用）。",
            "parameters": {
                "type": "object",
                "properties": {
                    "topic": {"type": "string", "description": "视频主题/要求，人话"},
                    "corpus": {"type": "string", "description": "原始语料（转写/笔记），可选"},
                    "target_sec": {"type": "number", "description": "目标时长秒数，默认 480"},
                    "rules": {"type": "array", "items": {"type": "string"},
                              "description": "按这条视频语境从文案规则库挑的规则 id（如 sr_130f4cc1）；不挑=全库菜单兜底"},
                },
                "required": ["topic"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "align_script",
            "description": ("给文案分镜打时间戳：结合任务里的音视频素材（实拍口播/用户音频）"
                            "把 script.json 每段对到真实时间轴（t_start/t_end）。写稿时会自动跑；"
                            "用户后补了音频/视频素材、或换了素材时再调它（force=true 强制重算）。"
                            "纯文案路线没有音视频，只保留预估时长——不是失败。"),
            "parameters": {
                "type": "object",
                "properties": {
                    "force": {"type": "boolean",
                              "description": "已有时间戳时是否强制重算（素材换了/重传了就传 true）"},
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "storyboard",
            "description": ("出分镜设计稿：把 script.json 拆成逐镜设计（文案短句/画面布局/"
                            "配色/动效，全是用户看得懂的大白话），落到任务工作区的「分镜」"
                            "看板等用户逐镜拍板。写稿之后、编排之前调它。用户在界面确认后，"
                            "已确认分镜会作为强约束进编排。用户说「出分镜/分镜稿/先给我看分镜」时调。"),
            "parameters": {"type": "object", "properties": {}},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "select_bgm",
            "description": ("音乐音效岗：从曲库（dycutter/bgm/）按稿子情绪选一首 BGM，"
                            "并测 BPM/节拍落 music.json。渲染时自动混音垫在人声下，"
                            "编排自动拿节拍做卡点。用户说「配乐/加音乐/选个BGM/卡点」时调；"
                            "曲库为空会提示先丢几首 mp3 进 bgm 目录。"),
            "parameters": {"type": "object", "properties": {}},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "make_cover",
            "description": ("封面图岗：出抖音封面 1080×1440（cover/cover.png）。"
                            "有成片就抽帧当底图，没有就用分镜配色渐变兜底；封面文案"
                            "（主标题≤10字/副标题/角标）由封面岗出。用户说「出封面/封面图/封面」时调。"),
            "parameters": {"type": "object", "properties": {}},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "fetch_media",
            "description": ("联网找料（全网检索，不是库内）：真实品牌图标（豆包/企微/Codex/"
                            "WorkBuddy 等几乎所有品牌）、网络图片。三级降级：图标源下载 → "
                            "截图页面 → 抠白底转透明，产物落任务 assets_web/ 目录可直接编排引用。"
                            "第一次调用不带 pick 返回候选清单，选语境最合的把它的 id/url 传 pick "
                            "再调一次落盘。用户要在视频里放某个真实 logo/图片而库里没有时调。"),
            "parameters": {
                "type": "object",
                "properties": {
                    "query": {"type": "string", "description": "找什么，如「doubao logo」「blue arrow icon」。用品牌英文名/英文描述，中文命中率低"},
                    "kind": {"type": "string", "enum": ["icon", "image"],
                             "description": "icon=品牌/通用图标（首选）；image=网络照片/B-roll"},
                    "pick": {"type": "string",
                             "description": "第一轮返回的候选里选中的图标 id（如 thesvg:doubao）或图片 URL；不传=只出候选清单"},
                    "save_name": {"type": "string", "description": "落盘文件名（不含扩展名）"},
                    "page_url": {"type": "string", "description": "可选：下载没戏时截图这个页面（如品牌官网）"},
                    "selector": {"type": "string", "description": "可选：截图时只截这个 CSS 元素（logo 的 img 标签）"},
                    "color": {"type": "string", "description": "可选：图标改色，如 white 或 #rrggbb"},
                },
                "required": ["query", "kind"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "ingest",
            "description": "检查素材就绪度并补齐抠像。项目需要有 cut_proxy.mp4（S11 起由 roughcut 工具自动产出，不再是人工准备）。",
            "parameters": {"type": "object", "properties": {}},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "roughcut",
            "description": ("S11 粗剪工：真人口播素材的取舍决策。素材丢进任务对话后调它。"
                            "action=plan：ASR×稿子参考×口令/停顿信号 → 取舍建议（保留段一览/"
                            "漏拍/即兴新增/跑偏警报），结果必须人话转告用户并等他拍板，"
                            "不许自作主张直接 build；action=build：用户点头后出剪定版 "
                            "cut_proxy.mp4，然后接 ingest。任务目录没有 script.json 时"
                            "plan 会如实拒——先写稿后拍片的流程顺序。"),
            "parameters": {
                "type": "object",
                "properties": {
                    "action": {"type": "string", "enum": ["plan", "build"],
                               "description": "plan=出取舍建议等拍板（默认）；build=拍板后出剪定版"},
                    "source": {"type": "string",
                               "description": "素材路径（plan 必须给；build 不用）"},
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "arrange",
            "description": "把稿子排成 cut.json（每段的形态/角色/时间），或按用户要求改现有 cut.json。policy 参数用用户的原话。target_sec 是素材总长，从素材就绪时就是定值，每次必须传。orientation 是画幅（landscape 横版/portrait 竖版），用户没说横竖就先问他，答案传这里。",
            "parameters": {
                "type": "object",
                "properties": {
                    "policy": {"type": "string", "description": "编排要求，用户原话，如「开头别用小窗」"},
                    "target_sec": {"type": "number", "description": "素材总长（秒）。剪定版代理有多少秒就传多少"},
                    "orientation": {"type": "string", "enum": ["landscape", "portrait"],
                                    "description": "画幅。用户说了横/竖版必传；没说过先问他，别猜"},
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "make_voiceover",
            "description": ("给「只有文案、没有真人素材/音轨」的任务生成整条 AI 配音："
                            "按 cut.json 分段逐段合成，并按真实语速回写时间轴。"
                            "必须在 arrange 之后、render 之前调；"
                            "素材里已有真人音轨或用户上传了音频时**不要调**。"
                            "这是收费动作（TTS 按字数计费），用户没提配音也没要成片时先问。"),
            "parameters": {
                "type": "object",
                "properties": {
                    "voice": {"type": "string", "description": "音色名，可选（不传用配置默认）"},
                    "speed": {"type": "number", "description": "语速 0.5-2.0，默认 1.0"},
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "render",
            "description": "渲染成片。全片渲染不给参数；改了某几段后可给 t0/t1 只渲区间（快得多）。",
            "parameters": {
                "type": "object",
                "properties": {
                    "t0": {"type": "number", "description": "起始秒，增量渲染用"},
                    "t1": {"type": "number", "description": "结束秒，增量渲染用"},
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "check_cut",
            "description": "五项自检（时长/段数/空段/形态单调/人像占比）。渲染完必调。target_sec 是用户要的时长。",
            "parameters": {
                "type": "object",
                "properties": {
                    "target_sec": {"type": "number"},
                    "expect_seg_n": {"type": "integer"},
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "review_shots",
            "description": ("分镜级评审-修复循环：逐段渲染→视觉模型逐段评审→自动修复"
                            "（文字重排/白屏兜底）→复渲，直到达标或转建议。"
                            "自检过了之后、交给用户之前调它——这是画质冲刺关。"
                            "耗时几分钟（每段渲染+视觉评审）。"),
            "parameters": {
                "type": "object",
                "properties": {
                    "max_rounds": {"type": "integer",
                                   "description": "每段最多评审-修复轮数，默认 2"},
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "preview",
            "description": "通知前端播放成片。url 用 render 返回的 url。",
            "parameters": {
                "type": "object",
            "properties": {"url": {"type": "string"}},
                "required": ["url"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "propose_rule",
            "description": ("从复盘数据/反拆结果里发现一条可复用的规律时用这个提交。"
                            "注意：它只进「待确认池」，**不会**改正式规则库 —— "
                            "用户点头后才有 propose 之外的第二步。提交后必须把 conflicts "
                            "（如果非空）原样摆给用户，让他决定覆盖/并存/丢弃。"),
            "parameters": {
                "type": "object",
                "properties": {
                    "target": {"type": "string",
                               "enum": ["script_lib", "parts", "styles", "knowledge",
                                        "templates", "ai_config"],
                               "description": "改哪类资产：script_lib 文案规则 / parts 零件 / styles 风格 / knowledge 记忆语料 / templates 模板 / ai_config 模型配置"},
                    "name": {"type": "string", "description": "规律短名，能一眼看懂"},
                    "desc": {"type": "string", "description": "这条规律是什么、为什么成立（有证据就写证据）"},
                    "rule_file": {"type": "string", "description": "具体怎么改：写清参数/句式/做法，别写空话"},
                    "niche": {"type": "string", "description": "适合赛道，如 知识分享/软件分享/经验分享"},
                },
                "required": ["target", "name", "desc", "rule_file"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "confirm_rule",
            "description": ("把待确认池里的一条规律正式入库（会自动先拍快照）。"
                            "**只有用户明确说了「入库/同意/覆盖/并存」才能调** —— "
                            "用户没表态就自己调 = 绕过确认，绝对禁止。"
                            "有冲突时 decision 必须按用户选的那个填。"),
            "parameters": {
                "type": "object",
                "properties": {
                    "id": {"type": "string", "description": "待确认项的 id（ev_ 开头）"},
                    "decision": {"type": "string", "enum": ["update", "coexist", "drop"],
                                 "description": "update 覆盖旧条 / coexist 并存（旧条打标）/ drop 丢弃"},
                },
                "required": ["id", "decision"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "design_part",
            "description": ("造一个新的视觉组件（试验件）。什么时候用：零件库里没有语义合适的、"
                            "现有零件不足以表达某段画面时——你规划了新组件就造它，**造完立即生效**，"
                            "不需要任何审批，下一次编排就能在 parts 里引用它，渲染直接出画面。"
                            "apply_js 必须是一个 JS 函数，签名 apply(scene, seg, lt, t)："
                            "scene=本段场景容器DOM（节点幂等自建：没有就 createElement 挂上，有就更新样式）；"
                            "seg=段数据(只读，可取 text/headline/bubbles/form/role…)；lt=段内秒(0起)；t=全片秒。"
                            "铁律：只读入参，禁 Date.now()/Math.random()/CSS animation"
                            "（离线渲染按 __seek(t) 逐帧驱动，随机性会毁掉静态帧复用）；"
                            "动效时长写 hold（静态帧判定按它放行动画区间）。"
                            "成片出来后由用户人工审核：效果好用户点头 → 你再调 promote_part；不好 → drop_part。"
                            "**不要**把只有名字没有代码的组件塞进风格或编排——那会被渲染端剔除。"),
            "parameters": {
                "type": "object",
                "properties": {
                    "name": {"type": "string", "description": "组件短名（会变成 trial_ 开头的 id）"},
                    "desc": {"type": "string", "description": "它画什么、适合什么语义场景（入库时也会用）"},
                    "apply_js": {"type": "string",
                                 "description": "完整 JS 函数源码字符串，签名 apply(scene, seg, lt, t)"},
                    "hold": {"type": "number", "description": "动效时长秒（0.6~6，默认 2）"},
                    "kind": {"type": "string", "description": "类别：效果/版式/配色/图表/动效 等"},
                },
                "required": ["name", "desc", "apply_js"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "edit_part",
            "description": ("对话编辑已有零件（2026-11-27 拍板）：用户说某个零件有小错误/要微调"
                            "（「XX 零件的字太小」「进度条颜色不对」）时调它。走 render 岗码模按指令改"
                            " apply 代码，语法校验过才落盘（坏码自动回滚），改完自动重出该零件的动效 GIF。"
                            "改完告诉用户去零件库看动效；要看本片实际效果再重新渲染。"
                            "注意：造全新零件用 design_part，改现有零件才用这个。"),
            "parameters": {
                "type": "object",
                "properties": {
                    "part_id": {"type": "string", "description": "零件 id（trial_* 或正式库 id）"},
                    "instruction": {"type": "string",
                                    "description": "用户的修改指令原话（要具体、可执行）"},
                },
                "required": ["part_id", "instruction"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "fuse_rule",
            "description": ("文案规则增量融合（2026-11-27 拍板）：把一条待融合规则"
                            "（name 带「待融合·」前缀或 fused=pending 的条目）并进目标风格簇——"
                            "好的替换差、增量合并、去伪精度，源条目归档。"
                            "蒸馏/投喂产物**必须**并簇才算入库（不并簇的散规则写稿不消费）。"
                            "目标簇传 \"new\" 表示按源语义新建一簇（库里没有近似簇时才用）。"
                            "并簇前把动作和目标簇名说给用户听。"),
            "parameters": {
                "type": "object",
                "properties": {
                    "cluster_id": {"type": "string",
                                    "description": "目标风格簇 id（sr_xxx），或 \"new\" 新建一簇"},
                    "source_id": {"type": "string",
                                  "description": "待融合规则条目 id（sr_xxx）"},
                    "instruction": {"type": "string",
                                    "description": "用户附加要求，可选（如「把品控段加强」）"},
                },
                "required": ["cluster_id", "source_id"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "promote_part",
            "description": ("把一个试验件转正入库（拍快照后写进正式零件库）。"
                            "**只有用户看过成片、明确说效果好/入库/转正才能调**——"
                            "用户没表态就调 = 越权。"),
            "parameters": {
                "type": "object",
                "properties": {
                    "part_id": {"type": "string", "description": "试验件 id（trial_ 开头）"},
                    "note": {"type": "string", "description": "用户点头时说的话，留档"},
                },
                "required": ["part_id"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "drop_part",
            "description": "丢弃一个试验件（成片效果不好时用，注册表留档可追溯）。",
            "parameters": {
                "type": "object",
                "properties": {
                    "part_id": {"type": "string", "description": "试验件 id"},
                    "reason": {"type": "string", "description": "为什么丢"},
                },
                "required": ["part_id"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "convert_spec",
            "description": ("把库里的规格卡（pt_* 开头：只有参数说明、没有可执行代码的条目）"
                            "现场转成一个可渲染的试验件。什么时候用：编排回报「剔除无效零件」、"
                            "或你想要某段效果但清单里没有对应 id、而库里恰好有语义匹配的规格卡时——"
                            "传规格卡 id，系统按规格生成代码、立即生效可渲染，下一次编排就能引用。"
                            "**按需转，不批量转**。成片出来后用户审核：好 → promote_part，不好 → drop_part。"),
            "parameters": {
                "type": "object",
                "properties": {
                    "spec_id": {"type": "string", "description": "规格卡 id（pt_ 开头）"},
                    "hold": {"type": "number", "description": "动效时长秒（默认 2）"},
                },
                "required": ["spec_id"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "distill_ref",
            "description": ("拆一条对标视频的**文案**：下载 → 转写 → 归纳写作规则，产出等用户命名。"
                            "用户说「拆这个对标」「学一下这条怎么写的」「蒸馏文案」时调它。"
                            "**耗时 1-3 分钟**，跑之前先跟用户说一句要开始了。"
                            "跑完产物只在工作目录，没入库 —— 要让用户自己起名字保存。"),
            "parameters": {
                "type": "object",
                "properties": {
                    "link": {"type": "string", "description": "抖音分享链接，整段分享文案也行"},
                    "local": {"type": "string", "description": "本地视频绝对路径（有文件时用这个，不用 link）"},
                    "track": {"type": "string", "description": "赛道，默认知识分享；用户说了就填"},
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "reverse_ref",
            "description": ("拆一条对标视频的**画面**：抽帧 + 逐镜拆动效/版式，产出组件等用户命名。"
                            "用户说「反拆」「拆画面」「看这条的动效怎么做的」时调它。"
                            "**耗时 1-3 分钟**。跑完没入库，要让用户自己起名字保存。"),
            "parameters": {
                "type": "object",
                "properties": {
                    "link": {"type": "string", "description": "抖音分享链接，整段分享文案也行"},
                    "local": {"type": "string", "description": "本地视频绝对路径"},
                    "track": {"type": "string", "description": "赛道，默认知识分享"},
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "organize_library",
            "description": ("归拢库（分类不预设，由你现场定义）。投喂/反拆/蒸馏跑完后，"
                            "主动用 list_tags 看现状，再决定怎么打标、建簇、合并重复。"
                            "分类体系是开放标签 tags[]，你建「冷开场钩子」这种簇完全合法，"
                            "UI 会跟着你的归拢自动长出新分组。写操作自动备份+流水，可回退。"),
            "parameters": {
                "type": "object",
                "properties": {
                    "action": {"type": "string",
                               "description": "list_tags | tag | untag | rename_tag | cluster | merge"},
                    "ids": {"type": "string", "description": "零件/风格 id，多个逗号隔开"},
                    "tags": {"type": "string", "description": "标签名，多个逗号隔开（tag/untag 用）"},
                    "old": {"type": "string", "description": "rename_tag：旧标签名"},
                    "new": {"type": "string", "description": "rename_tag：新标签名"},
                    "name": {"type": "string", "description": "cluster：簇名"},
                    "members": {"type": "string", "description": "cluster：成员 id，逗号隔开"},
                    "keep": {"type": "string", "description": "merge：保留的主条目 id"},
                    "kind": {"type": "string",
                             "description": "part|style（tag/untag/merge）；cluster 时传 create|update|dissolve"},
                    "desc": {"type": "string", "description": "cluster：一句话说明这个簇什么时候用"},
                },
                "required": ["action"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "manage_library",
            "description": ("库管理：把拆对标的产物正式入库、挂载/卸载规则和风格、组装风格零件清单。"
                            "save_ref **必须用户看过产物并点头命名之后才许调**——不替用户做主。"
                            "挂载是写稿/渲染的真开关：写稿吃挂载的规则，渲染吃挂载的风格版式。"),
            "parameters": {
                "type": "object",
                "properties": {
                    "action": {"type": "string",
                               "description": "list | save_ref | mount | set_parts"},
                    "kind": {"type": "string",
                             "description": "save_ref: copy|visual；mount: rule|style"},
                    "file": {"type": "string", "description": "save_ref：产物 md 路径（不传就靠 workdir 推导）"},
                    "workdir": {"type": "string", "description": "save_ref：拆对标那次返回的 workdir，可自动推导产物"},
                    "name": {"type": "string", "description": "save_ref：用户定的风格名"},
                    "desc": {"type": "string", "description": "save_ref：一句话说明"},
                    "rid": {"type": "string", "description": "mount/set_parts：规则或风格 id"},
                    "on": {"type": "boolean", "description": "mount：true 挂 false 卸"},
                    "parts": {"type": "string", "description": "set_parts：零件 id 逗号分隔（整体替换）"},
                },
                "required": ["action"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "ask_material",
            "description": ("素材缺口上报（2026-11-28 他拍板）：某段画面必须用**真实软件界面/真实数据**，"
                            "而①代码模拟（库零件/design_part）和②fetch_media 网页截图都做不到时"
                            "（典型：要登录态/授权、本地应用特定状态、平台实时数据），用这个把"
                            "补材清单一次性列给用户——每条写清软件名、要哪个界面什么状态、"
                            "给软件地址/路径（AI 自动截）还是粘贴截图、截图规格。"
                            "**铁律：先把能自给的穷尽完才许调它**，把自己能解决的事包装成"
                            "素材缺口=违规（2026-11-26 实发事故）。时机：写稿/分镜阶段就盘点报齐，"
                            "别等渲染前才发现。"),
            "parameters": {
                "type": "object",
                "properties": {
                    "items": {
                        "type": "array",
                        "items": {"type": "object", "properties": {
                            "software": {"type": "string", "description": "软件/网站名"},
                            "screen": {"type": "string", "description": "要哪个界面、什么状态（如「已登录的直播数据面板」）"},
                            "way": {"type": "string", "enum": ["path", "paste"],
                                    "description": "path=给软件地址/路径（AI 用无头浏览器自动截）；paste=用户截几张直接粘贴进对话栏"},
                            "spec": {"type": "string", "description": "可选：全屏还是特写、几张、分辨率等要求"},
                        }, "required": ["software", "screen", "way"]},
                    },
                    "reason": {"type": "string", "description": "这些素材用在哪（对应稿子哪几段/哪句话）"},
                },
                "required": ["items"],
            },
        },
    },
]


# ── CLI 自测 ──
if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser(description="工具层自测")
    ap.add_argument("--project", default=os.path.join(ROOT, "_t", "longtest"))
    ap.add_argument("tool", nargs="?", default="read_project")
    a = ap.parse_args()
    t = Tools(a.project, emit=lambda k, d=None: print(f"  [{k}] {d}"))
    print(json.dumps(getattr(t, a.tool)(), ensure_ascii=False, indent=1))
