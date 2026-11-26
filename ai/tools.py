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
        s["i"] = i + 1      # 1 基（审计 P0-1）：与精剪台/渲染段缓存 seg_00X 对齐，0 基会错位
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

    def has_project(self) -> bool:
        return bool(self.project) and os.path.isdir(self.project)

    def _need_project(self, what: str) -> str:
        """工具入口统一前置检查。没任务就抛人话，别让下游 join(None) 崩。"""
        if not self.has_project():
            raise RuntimeError(
                f"现在没有当前任务，没法{what}。先建一个任务"
                f"（对话里说「做一条关于××的片子」，或点左上角新建）。")
        return self.project

    # ── 内部 ──
    def _cut(self):
        return _read_json(os.path.join(self.project, "cut.json")) or {}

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
    def write_script(self, topic: str, corpus: str = "", target_sec: float = 480):
        """写口播稿。产出去哪：

        script.json 放进项目目录，字段和 cut.json 的 segment 对齐
        （role/shot/text/headline/kicker/accent），arrange 直接吃。
        语料是转写文本时传 corpus；没有就纯靠 topic 生成。
        """
        self.emit("step", {"step": "script", "state": "run"})
        try:
            from ai import knowledge as KB
            llm = self._llm("script")
            prompt = (
                f"写一条口播视频的完整口播稿。主题：{topic}\n"
                f"目标时长 {target_sec:.0f} 秒左右（按 4.4 字/秒算字数）。\n"
            )
            if corpus:
                prompt += f"以下是原始语料（转写/笔记），改写成正式口播稿，保留事实、去掉口语废话：\n{corpus}\n"
            # ★ 文案规则库接进来（2026-11-24 修孤岛）：
            #   以前这里只吃 topic + corpus，用户蒸馏出来、挂了载的规则一条不读，
            #   所以「入库」对成片毫无影响。现在挂了载的规则必须进提示词。
            rules_block = KB.script_rules_prompt()
            if rules_block:
                prompt += rules_block
            else:
                prompt += ("\n（文案规则库里没有启用中的规则：这次按通用口播写法写，"
                           "写完可以提示用户去「规则·库」逐条挂载。）\n")
            prompt += (
                "\n严格只输出 JSON（不要 markdown 代码块、不要解释）：\n"
                '{"title": "视频标题", "segments": [{"role": "hook|twist|context|'
                'feature|material|proof|season|cta", "text": "这一段口播文字", '
                '"headline": "这屏大字", "kicker": "小标签", "accent": "强调词"}]}\n'
                "每段 8~25 秒的口播量。开头必须是 hook。"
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
                               "info": f"出稿 {len(doc['segments'])} 段 · {chars} 字 · 预估 {est:.0f}s"})
            return {"ok": True, "path": path, "seg_n": len(doc["segments"]),
                    "chars": chars, "est_sec": round(est, 1),
                    "title": doc.get("title", ""),
                    "rules_used": len(KB.script_rules())}
        except Exception as e:
            self.emit("step", {"step": "script", "state": "fail", "error": str(e)[:200]})
            return {"ok": False, "error": f"写稿失败：{e!r}"[:300]}

    # ══════════════ 3. ingest ══════════════
    def ingest(self, source: str = None):
        """M2：原始素材 → 可剪辑的剪定版。

        有 source 时跑全链：cutlist（要 cuts 文件）不在 AI 手里，
        AI 阶段的 ingest 只做「检查 + 补抠像/裁切」，素材进项目仍走人工准备。
        这是有意的边界：避免 AI 对源视频做不可逆动作。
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
            return d
        except Exception as e:
            self.emit("step", {"step": "ingest", "state": "fail", "error": str(e)[:200]})
            return {"ok": False, "error": f"摄取失败：{e!r}"[:300]}

    # ══════════════ 4. arrange ══════════════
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
            # 有稿按稿排；没稿给现有 cut.json 让模型按 policy 改
            if script:
                base = {"mode": "from_script", "script": script,
                        "note": "根据稿子排时间轴，每段给 role/shot/form/parts"}
            else:
                base = {"mode": "edit_cut", "cut": cut,
                        "note": "按用户要求改这份 cut.json，只输出改后的完整文件"}
            prompt = (
                f"{json.dumps(base, ensure_ascii=False)[:20000]}\n\n"
                f"用户要求：{policy or '按默认规则排'}\n"
            )
            if style_block:
                prompt += style_block
            if menu_block:
                prompt += menu_block
            if parts_block:
                prompt += parts_block
            else:
                prompt += ("\n（零件库是空的：这次 parts 字段一律不填，"
                           "不要编 id。让用户先去「规则·库 → 零件库」加零件。）\n")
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
                "每章第一段用 hook 或 context，收尾用 cta。不要连续 5 段同形态。\n\n"
                "严格只输出 JSON（无代码块）：\n"
                '{"total": 总秒数, "chapters": [{"i":1,"title":"..","role":"..","t_in":0.0,"t_out":..}], '
                '"segments": [{"i":1,"cut_in":0.0,"cut_out":5.0,"role":"hook","shot":"talking",'
                '"form":"left","parts":["mt_enter_up"],"text":"..","headline":"..","kicker":"..","accent":".."}]}\n'
                "segments 的 cut_in/cut_out 必须首尾相接、单调递增、覆盖 0~total。\n"
                "parts 只能填上面零件清单里的 id（1~3 个），没有合适的就填 []，不许自造。"
            )
            r = llm.chat([{"role": "user", "content": prompt}], json_mode=True)
            txt = (r.get("text") or "").strip()
            txt = re.sub(r"^```(?:json)?\s*|\s*```$", "", txt, flags=re.S)
            doc = json.loads(txt)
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
            self.emit("step", {"step": "arrange", "state": "done",
                               "info": f"{len(segs)} 段 · {doc['total']:.1f}s"})
            n_parts = sum(len(s.get("parts") or []) for s in segs)
            return {"ok": True, "seg_n": len(segs), "total": doc["total"],
                    "parts_used": n_parts, "parts_dropped": bad_ids,
                    "style": (KB.active_style() or {}).get("name") or "",
                    "issues": []}
        except Exception as e:
            self.emit("step", {"step": "arrange", "state": "fail", "error": str(e)[:200]})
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
            self.emit("step", {"step": "render", "state": "done",
                               "info": os.path.basename(path)})
            return {"ok": True, "path": path,
                    "url": "/media/" + os.path.basename(path),
                    "name": os.path.basename(path)}
        except Exception as e:
            self.emit("step", {"step": "render", "state": "fail", "error": str(e)[:200]})
            return {"ok": False, "error": f"渲染异常：{e!r}"[:300]}

    # ══════════════ 6. check_cut ══════════════
    def check_cut(self, target_sec: float = None, expect_seg_n: int = None):
        """M5：五项自检。返回 pass/fails，brain 根据它决定交付还是重排。"""
        cut = self._cut()
        segs = self._segs()
        total = float(cut.get("total") or 0)
        fails = []

        if not segs:
            return {"ok": True, "pass": 0, "fails": ["cut.json 是空的"], "total": 0}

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
        n_items = 5
        ratio = None
        from ai import track as TR
        _v, _w, kind = TR.resolve(self.project)
        if kind == "person":
            talk_n = sum(1 for s in segs if s.get("shot") == "talking")
            ratio = talk_n / len(segs)
            if not (CHECK_PORTRAIT_LO <= ratio <= CHECK_PORTRAIT_HI):
                fails_hint = (f"人像段占比 {ratio:.0%}，参考区间 25%~45%"
                              f"（口播片常接近 100%，仅提示不计入失败）")
                self.emit("log", {"step": "check", "line": fails_hint})
        else:
            n_items = 4

        n_pass = n_items - len(fails)
        result = {"ok": True, "pass": n_pass, "fails": fails,
                  "items": n_items,
                  "total": total, "seg_n": len(segs),
                  "portrait": round(ratio, 2) if ratio is not None else None}
        self.emit("step", {"step": "check", "state": "done" if not fails else "warn",
                           "info": f"自检 {n_pass}/{n_items}", "fails": fails})
        return result

    # ══════════════ 7. preview ══════════════
    def preview(self, url: str = None):
        """登记一个预览地址，让前端播。本身无副作用。"""
        self._preview_url = url
        self.emit("preview", {"url": url})
        return {"ok": True, "url": url}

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
            if mode == "copy":
                c = res.get("copy") or {}
                txt = c.get("rule") or c.get("text") or ""
                out.update({"rule_chars": len(txt), "rule_preview": txt[:600],
                            "note": "规则还没入库。用户起名字点保存才进文案规则库/风格库。"})
                info = f"规则 {len(txt)} 字"
            else:
                v = res.get("visual") or {}
                out.update({"components": v.get("components", 0),
                            "note": "组件还没入库。用户起名字点保存才进风格库。"})
                info = f"{v.get('components', 0)} 个组件"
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
    所以这里只放三样东西：标题、每段的小标题、正文段落。
    **不出现花括号、字段名、缩进** —— 那是给 arrange 吃的机读格式，不是给人看的。
    """
    segs = doc.get("segments") or []
    if chars is None:
        chars = sum(len(s.get("text") or "") for s in segs)
    if est is None:
        est = chars / 4.4
    out = [f"# {doc.get('title') or '口播稿'}", "",
           f"{len(segs)} 段 · 约 {chars} 字 · 念下来约 {est:.0f} 秒", ""]
    for i, s in enumerate(segs, 1):
        role = _ROLE_CN.get(s.get("role") or "", s.get("role") or "")
        head = (s.get("headline") or "").strip()
        tag = f"第 {i} 段" + (f" · {role}" if role else "") + \
              (f" · 屏幕大字：{head}" if head else "")
        out.append(f"## {tag}")
        out.append("")
        out.append((s.get("text") or "").strip())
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
            "name": "write_script",
            "description": "写口播稿。给主题（和可选语料、目标秒数），产出 script.json。",
            "parameters": {
                "type": "object",
                "properties": {
                    "topic": {"type": "string", "description": "视频主题/要求，人话"},
                    "corpus": {"type": "string", "description": "原始语料（转写/笔记），可选"},
                    "target_sec": {"type": "number", "description": "目标时长秒数，默认 480"},
                },
                "required": ["topic"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "ingest",
            "description": "检查素材就绪度并补齐抠像。项目需要有 cut_proxy.mp4（人工用 cutlist 生成）。",
            "parameters": {"type": "object", "properties": {}},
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
