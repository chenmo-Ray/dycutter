# -*- coding: utf-8 -*-
"""S10 剪映草稿导出（2026-12-01，方案 9.3 原#10+#12 → S10）。

失败出口的实装：check_cut 失败 / 用户想接着剪 → 落一份剪映草稿，
人工在剪映里微调、自己点导出（「用户判断好坏」的角色边界——
不用 pyJianYingDraft 的 JianyingController 自动导出：它只支持剪映 6 以下
且要求本机装剪映，草稿生成不依赖这些）。

两用引擎（S11 auto-editor 粗剪链消费同一引擎，本批只建引擎+回归）：
  export_film      成片模式：成片 mp4 整条上视频轨（已混音含人声+BGM+SFX，
                   不拆轨）；字幕轨默认不加（成片已烧字幕，加了重复），
                   with_srt=True 时从 unified_timeline.json 句级真值生成。
  export_roughcut  粗剪模式：保留段逐段落视频轨（不连续，删掉的静音段
                   两边直接对拼）+ 字幕轨（ASR 句级，剪映里删错句要看着字幕）。

草稿落点三级兜底（2026-12-01 提案他批）：不依赖剪映在不在场，导出永远能出件——
  1. settings `jianying_draft_dir` 有值 → 用它；
  2. 探测剪映默认草稿目录（Windows %LOCALAPPDATA%/JianyingPro/...）；
  3. 任务目录 `_jianying/`（素材路径是绝对路径，整个文件夹拷进剪映
     草稿目录照样能开）。兜底到 3 时结果里 how=fallback 提示手动拷。
  他机器剪映 10.8：README 实测草稿生成功能新版可用；写出的明文
  draft_content.json 剪映打开时自行转换。

纪律：
  - trange 全部用 trange_seconds 从真值换算（成片时长=素材探测值，
    保留段=调用方给的段表），绝不手估秒数；
  - 本模块零 LLM 依赖，纯机械转换；
  - pyJianYingDraft 是唯一第三方依赖，import 失败给可读错误。
"""
import os
import json

# ── 依赖 ──

def _pjyd():
    try:
        import pyJianYingDraft as P
        return P
    except ImportError as e:
        raise RuntimeError(
            "pyJianYingDraft 未安装（pip install pyJianYingDraft）：%r" % e)


# ── 草稿落点 ──

def _default_draft_path():
    if os.name != "nt":
        return None
    la = os.environ.get("LOCALAPPDATA") or ""
    if not la:
        return None
    return os.path.join(la, "JianyingPro", "User Data", "Projects",
                        "com.lveditor.draft")


def probe_jianying_draft_dir():
    """探测剪映默认草稿目录。找到返回绝对路径，找不到返回 None。

    剪映 Windows 版默认草稿根：%LOCALAPPDATA%/JianyingPro/User Data/
    Projects/com.lveditor.draft。它可能是个符号链接（用户在剪映里
    改过草稿位置）——链接通了就用链接；断了（目标不存在）返回 None，
    断链详情走 broken_symlink_hint() 给用户行动指引。"""
    p = _default_draft_path()
    if not p:
        return None
    try:
        if os.path.isdir(p):
            return p
    except OSError:
        pass
    return None


def broken_symlink_hint():
    """默认草稿路径是断链符号链接时返回人类可读指引，否则 None。

    实测案例（2026-12-01 本机）：com.lveditor.draft → D:\\Caches\\
    JianyingPro_drafts，目标已被清掉。os.path.isdir 对断链返回 False，
    os.readlink 还能读出目标——如实报告，不瞎猜别的位置。"""
    p = _default_draft_path()
    if not p:
        return None
    try:
        target = os.readlink(p)
    except (OSError, ValueError):
        return None
    if target.startswith("\\\\?\\"):        # Windows 扩展前缀，展示时清掉
        target = target[4:]
    if os.path.isdir(p):
        return None                      # 链是通的，不算断链
    return ("剪映默认草稿目录是断链符号链接：%s → %s（目标不存在）。"
            "两个修法任选：① 在剪映 全局设置→草稿位置 重建草稿目录；"
            "② 在工作台设置里把 jianying_draft_dir 配成剪映当前实际使用的"
            "草稿位置。本次草稿先落了任务目录 _jianying/。" % (p, target))


def resolve_draft_dir(task_dir=None, draft_dir=None):
    """落点解析（显式 > settings > 探测 > 兜底），返回 (draft_dir, how)。

    how ∈ explicit/settings/probe/fallback。
    显式参数给测试与调用方确定性（不随机器状态漂）；
    settings 键读 workbench.store（ai 层懒 import 的既有先例：
    distill/feed/reverse 同款）。"""
    if draft_dir:
        os.makedirs(draft_dir, exist_ok=True)
        return draft_dir, "explicit"
    # 1) 用户显式配置
    try:
        from workbench import store as S
        v = (S.get_settings().get("jianying_draft_dir") or "").strip()
        if v and os.path.isdir(v):
            return v, "settings"
    except Exception:
        pass
    # 2) 自动探测剪映草稿目录
    p = probe_jianying_draft_dir()
    if p:
        return p, "probe"
    # 3) 任务目录兜底（草稿文件夹拷进剪映照样能开）
    d = os.path.join(task_dir or os.getcwd(), "_jianying")
    os.makedirs(d, exist_ok=True)
    return d, "fallback"


# ── SRT（句级真值 → 剪映字幕轨）──

def _fmt_srt_ts(sec):
    """秒 → SRT 时间戳 00:00:01,500。"""
    sec = max(0.0, float(sec))
    ms = int(round(sec * 1000))
    h, r = divmod(ms, 3600000)
    m, r = divmod(r, 60000)
    s, ms = divmod(r, 1000)
    return "%02d:%02d:%02d,%03d" % (h, m, s, ms)


def sentences_to_srt(sentences, path):
    """unified_timeline.json 的 sentences（text/t0/t1）→ SRT 文件。"""
    lines = []
    n = 0
    for s in sentences or []:
        text = (s.get("text") or "").strip()
        if not text:
            continue
        n += 1
        lines.append("%d" % n)
        lines.append("%s --> %s" % (_fmt_srt_ts(s.get("t0") or 0),
                                    _fmt_srt_ts(s.get("t1") or 0)))
        lines.append(text)
        lines.append("")
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines))
    return n


# ── 镜窗附注（剪映里对镜改东西的查表）──

def _readme_content(task_dir, film, dur_s, seg_n=1, muted=False,
                    tracks=None, sfx_n=0, voice=None, bgm=False):
    """草稿旁说明书：结构是什么 + 每条轨能改什么 + 镜窗查表。"""
    lines = ["# 剪映草稿附注", "",
             "成片：%s ｜ 时长 %.2fs ｜ 生成于落剪（dycutter）"
             % (os.path.basename(film), dur_s), ""]
    lines += ["## 结构与能改什么", ""]
    if seg_n > 1:
        lines += ["- **成片(按镜)**：全片按镜窗切了 %d 段，每段独立——"
                  "可整段删除/换序/加变速/调色；段边界=镜边界，动了段"
                  "后面的段会自动跟着挪。" % seg_n]
    else:
        lines += ["- **成片(按镜)**：任务目录没有镜窗真值，整片一段。"]
    lines += ["- 画面里的文字/动画是逐帧渲染**烙进像素**的（HTML→视频），"
              "在本轨上改不了字和层内动画；要改内容回对话里说，重渲更快。",
              "- **原声**轨：口播原声（%s），可调音量/整体变速。"
              % (os.path.basename(voice) if voice else "未找到素材文件")]
    if bgm:
        lines += ["- **BGM**轨：独立音乐（%s）。若发现原声里已混入 BGM，"
                  "把这条拉到 0 即可。" % "meta.bgm"]
    if sfx_n:
        lines += ["- **音效**轨：%d 个音效点，位置=动作落点鼓拍、"
                  "音量=编排表 dB。可拖动/删改。" % sfx_n]
    if muted:
        lines += ["- 视频轨已消音：所有声音走上面三条轨，互不牵连。"]
    lines += ["- 字幕已烧进画面，故意没加字幕轨（加了也对不上画面）。", ""]
    rows = []
    # 编排真值优先：choreography_resolved.json（编译后，含绝对秒）
    rp = os.path.join(task_dir, "choreography_resolved.json")
    try:
        res = json.load(open(rp, encoding="utf-8"))
        for sh in res.get("shots") or []:
            rows.append((sh.get("idx"), sh.get("t_in"), sh.get("t_out"),
                         (sh.get("line") or sh.get("text") or "")[:40],
                         (sh.get("motion") or sh.get("effect") or "")[:40]))
    except Exception:
        # 非编排任务退回 cut.json（段级）
        try:
            cut = json.load(open(os.path.join(task_dir, "cut.json"),
                                 encoding="utf-8"))
            for s in cut.get("segments") or []:
                rows.append((s.get("i"), s.get("cut_in"), s.get("cut_out"),
                             (s.get("text") or s.get("headline") or "")[:40],
                             s.get("form", "")))
        except Exception:
            pass
    if rows:
        lines += ["## 镜窗查表", "",
                  "| 镜 | 起秒 | 止秒 | 文案 | 动效/形态 |",
                  "|---|---|---|---|---|"]
        for r in rows:
            lines.append("| %s | %s | %s | %s | %s |" % tuple(
                "" if v is None else v for v in r))
    lines += ["", "改完在剪映里直接导出即可；要不要回灌成片由你定。"]
    return "\n".join(lines)


# ── 主入口 ──

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))  # dycutter/

def _resolve_media(name, task_dir):
    """真值里的素材名 → 绝对路径。依次找：任务目录 / 任务 assets/ /
    任务上级（测试任务族习惯把音源放 _t/）/ 软件根 / bgm/。找不到 None。"""
    if not name:
        return None
    name = str(name).strip().lstrip("/\\")
    cands = [os.path.join(task_dir, name),
             os.path.join(task_dir, "assets", name),
             os.path.join(os.path.dirname(task_dir.rstrip("/\\")), name),
             os.path.join(ROOT, name),
             os.path.join(ROOT, "bgm", name)]
    for c in cands:
        if os.path.isfile(c):
            return c
    return None


def _shot_windows(task_dir, dur_s):
    """镜窗真值 → 铺满全片的切段表 [(t_in, t_out)]。

    口径：编排 resolved 优先，非编排退 cut.json 段；首段吸到 0、
    末段夹到成片时长（镜窗按音轨时间轴算，成片渲染可能差半帧），
    空窗丢弃。段数 <2 不如整条（切了没有可编辑收益），返回空表走兜底。"""
    wins = []
    try:
        res = json.load(open(os.path.join(task_dir,
                                          "choreography_resolved.json"),
                             encoding="utf-8"))
        for sh in res.get("shots") or []:
            wins.append((float(sh.get("t_in") or 0),
                         float(sh.get("t_out") or 0)))
    except Exception:
        try:
            cut = json.load(open(os.path.join(task_dir, "cut.json"),
                                 encoding="utf-8"))
            for s in cut.get("segments") or []:
                wins.append((float(s.get("cut_in") or 0),
                             float(s.get("cut_out") or 0)))
        except Exception:
            return []
    if not wins:
        return []
    wins.sort()
    out = []
    for a, b in wins:
        a = max(0.0, min(a, dur_s))
        b = max(0.0, min(b, dur_s))
        if b - a > 0.05:
            if out and a < out[-1][1] - 0.02:
                a = out[-1][1]          # 重叠窗吸到前窗尾，保持不叠
            if out and a - out[-1][1] > 0.001 and out[-1][1] < dur_s:
                out.append((out[-1][1], a))   # 镜窗间留缝 → 缝补成一段
            out.append((a, b))
    if out and out[-1][1] < dur_s - 0.02:
        out.append((out[-1][1], dur_s))      # 尾巴补齐
    if out and out[0][0] > 0.02:
        out[0] = (0.0, out[0][1])            # 片头缝吸进首镜（不造微段垃圾）
    return out if len(out) >= 2 else []


def _add_audio_tracks(script, P, task_dir, dur_s):
    """声音拆三轨（S10.1 口径，成片/分层两模式共用）：
    「原声」= unified_timeline meta.audio 真值全长；
    「BGM」= meta.bgm 全长（若原声文件本身已混入 BGM，把这条拉 0）；
    「音效」= cut.json sfx_events 逐事件挂 sfx/<type>.wav，
      t_hit 时刻 + db→线性音量（与 mux_audio 同口径 10^(db/20)）。
    返回 dict（voice/bgm/sfx_n/tracks）供结果与 readme。"""
    meta = ((_load_timeline(task_dir) or {}).get("meta")) or {}
    tracks = []
    voice = _resolve_media(meta.get("audio"), task_dir)
    if voice:
        try:
            vm = P.AudioMaterial(voice)
            vd = min(vm.duration / P.SEC, dur_s)
            script.append_track(P.TrackSpec(P.TrackType.audio, "原声"))
            script.add_segment(
                P.AudioSegment(voice,
                               target_timerange=P.trange_seconds(0, duration=vd)),
                "原声")
            tracks.append("原声")
        except Exception:
            voice = None
    bgm = _resolve_media(meta.get("bgm"), task_dir)
    if bgm:
        try:
            bm = P.AudioMaterial(bgm)
            bd = min(bm.duration / P.SEC, dur_s)
            script.append_track(P.TrackSpec(P.TrackType.audio, "BGM"))
            script.add_segment(
                P.AudioSegment(bgm,
                               target_timerange=P.trange_seconds(0, duration=bd)),
                "BGM")
            tracks.append("BGM")
        except Exception:
            bgm = None
    sfx_n = 0
    try:
        cut = json.load(open(os.path.join(task_dir, "cut.json"),
                             encoding="utf-8"))
        events = cut.get("sfx_events") or []
    except Exception:
        events = []
    valid_ev = []
    for ev in events:
        wav = os.path.join(ROOT, "sfx", "%s.wav" % ev.get("type", ""))
        if os.path.isfile(wav):
            valid_ev.append((wav, ev))
    if valid_ev:
        script.append_track(P.TrackSpec(P.TrackType.audio, "音效"))
        for wav, ev in valid_ev:
            try:
                sm = P.AudioMaterial(wav)
                sd = sm.duration / P.SEC
                t_hit = float(ev.get("t") or ev.get("t_hit") or 0)
                vol = 10 ** (float(ev.get("db") or -6) / 20.0)
                script.add_segment(
                    P.AudioSegment(wav,
                                   target_timerange=P.trange_seconds(
                                       min(t_hit, dur_s), duration=sd),
                                   volume=vol),
                    "音效")
                sfx_n += 1
            except Exception:
                continue
    return {"voice": voice, "bgm": bool(bgm), "sfx_n": sfx_n,
            "tracks": tracks}


def _render_layer_passes(task_dir):
    """调 design/render.py --layers 出分层视频（subprocess——ai 层不 import
    设计层，既有口径）。返回 render_layer_passes 的 dict。"""
    import subprocess
    import sys
    cmd = [sys.executable, os.path.join(ROOT, "design", "render.py"),
           "--project", os.path.abspath(task_dir), "--layers"]
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=3600)
    except subprocess.TimeoutExpired:
        return {"ok": False, "error": "分层渲染超时（>1h），先看渲染日志"}
    out = (p.stdout or "").strip().splitlines()
    js = out[-1] if out else ""
    try:
        r = json.loads(js)
    except Exception:
        return {"ok": False, "error":
                "分层渲染失败：%s" % ((p.stderr or p.stdout or "")[-300:])}
    return r


def _export_film_layered(task_dir, film, draft_name, draft_dir):
    """分层模式（S10.5，他 19:42 诉求：图层分开、组件可单独调整）。

    轨道结构（文字不渲——走剪映真文本轨，改字/字体/大小/位置全开）：
      「背景」= _layers_bg.mp4 整条（页面自带底色，不透明垫底）
      「组件(绿幕)」= _layers_main_green.mp4 整条——剪映不认 alpha 视频，
        组件层渲到色度抠像标准绿 #00B140 上，色度抠像一次出透明悬浮层
      「文案」= choreography_resolved 每镜一条真文本段（镜窗真值）
      声音三轨沿用 S10.1（_add_audio_tracks 共用）
    每层视频整条一条段（层内按镜切段没意义：镜窗切段在成片轨才有
    删镜收益，分层轨是层级的整体替换/变速/位移）。"""
    P = _pjyd()
    dd, how = resolve_draft_dir(task_dir, draft_dir)
    lr = _render_layer_passes(task_dir)
    if not lr.get("ok"):
        return {"ok": False, "error": lr.get("error") or "分层渲染失败"}

    # ★ 时间轴真值=分层素材探测时长（cut total），不是成片 mp4——
    #   分层导出根本不用成片当素材，film 参数只是入口守卫。
    lmat = P.VideoMaterial(lr["bg"])
    dur_s = lmat.duration / P.SEC
    w, h = int(lmat.width or 1920), int(lmat.height or 1080)
    script = P.DraftFolder(dd).create_draft(
        draft_name, w, h, fps=30, allow_replace=True)
    script.append_track(P.TrackSpec(P.TrackType.video, "背景"))
    script.add_segment(
        P.VideoSegment(lr["bg"], P.trange_seconds(0, duration=dur_s),
                       volume=0.0), "背景")
    script.append_track(P.TrackSpec(P.TrackType.video, "组件(绿幕)"))
    # 抠像参数直接写进草稿（他 22:19 反馈：还要手动设置抠像=摩擦）——
    # 打开草稿组件层已经是抠好的透明，不是一块绿。intensity 30：合成绿
    # 是精确 #00B140，留余量吸收 mp4 压缩带来的边缘色噪。
    _main_seg = P.VideoSegment(lr["main"], P.trange_seconds(0, duration=dur_s),
                               volume=0.0)
    _main_seg.add_chroma("#00B140FF", intensity=30)
    script.add_segment(_main_seg, "组件(绿幕)")

    # 文案真轨：每镜一条（镜窗真值），剪映里改字/样式全开
    text_n = 0
    try:
        res = json.load(open(os.path.join(task_dir,
                                          "choreography_resolved.json"),
                             encoding="utf-8"))
    except Exception:
        res = {}
    shot_rows = []
    for sh in res.get("shots") or []:
        txt = (sh.get("text") or sh.get("line") or "").strip()
        if not txt:
            continue
        a = max(0.0, min(float(sh.get("t_in") or 0), dur_s))
        b = max(0.0, min(float(sh.get("t_out") or 0), dur_s))
        if b - a < 0.05:
            continue
        shot_rows.append((a, b, txt))
    if shot_rows:
        script.append_track(P.TrackSpec(P.TrackType.text, "文案"))
        for a, b, txt in shot_rows:
            script.add_segment(
                P.TextSegment(
                    txt, P.trange_seconds(a, duration=b - a),
                    style=P.TextStyle(size=8, bold=True, align=1),
                    clip_settings=P.ClipSettings(transform_y=-0.35)),
                "文案")
            text_n += 1

    audio = _add_audio_tracks(script, P, task_dir, dur_s)
    script.save()

    readme = os.path.join(dd, draft_name, "_jianying_readme.md")
    with open(readme, "w", encoding="utf-8") as f:
        f.write(_readme_layered(task_dir, film, dur_s, lr,
                                shot_rows, audio))

    r = _result(task_dir, dd, draft_name, how,
                dur_s, 0, False, seg_n=1, muted=True,
                tracks=audio["tracks"], sfx_n=audio["sfx_n"])
    r["mode"] = "film_layered"
    r["layered"] = True
    r["layers"] = ["背景", "组件(绿幕)", "文案"] + audio["tracks"]
    r["text_n"] = text_n
    r["cached_render"] = bool(lr.get("cached"))
    r["note"] = ("组件轨已内置色度抠像（打开即透明悬浮，不用手动抠），"
                 "抠像参数强度 30 可在剪映里继续调。"
                 "文字是真文本轨，改字/字体/大小/位置直接编辑。")
    return r


def _readme_layered(task_dir, film, dur_s, lr, shot_rows, audio):
    lines = ["# 剪映分层草稿（S10.5）", "",
             "源成片：%s ｜ 时长 %.2fs ｜ 生成于落剪（dycutter）"
             % (os.path.basename(film), dur_s), "",
             "## 结构与能改什么", "",
             "- **背景**（垫底轨）：底色+背景装饰层，可整轨换/调色/变速。",
             "- **组件(绿幕)**：内容组件整层渲在绿底 #00B140 上。",
             "  选中片段 → 「抠像」→ 色度抠像 → 取绿色 → 组件层透明悬浮，",
             "  之后可挪位置/缩放/成段加减速/换序。",
             "- **文案**：真文本轨（每镜一条，时间=镜窗真值）。改字、字体、",
             "  大小、位置、逐字动画直接编辑——原片文字没有渲进画面。",
             "- **声音三轨**：原声/BGM/音效，沿用可编辑工程口径。",
             "- 层内拆不开的部分（组件层内部的多个元素、层内动画节奏）",
             "  仍是该层视频的像素；要单独调某个组件，回对话里说，重渲更快。",
             ""]
    if shot_rows:
        lines += ["## 文案轨对照表", "", "| 起秒 | 止秒 | 文案 |", "|---|---|---|"]
        for a, b, txt in shot_rows:
            lines.append("| %.2f | %.2f | %s |" % (a, b, txt[:40]))
    lines += ["", "改完在剪映里直接导出即可；要不要回灌成片由你定。"]
    return "\n".join(lines)


def export_film(task_dir, film=None, draft_name=None, with_srt=False,
                draft_dir=None, layered=False):
    """成片模式导出（S10.1 改版 2026-12-01：从「单轨死片」改「可编辑工程」；
    S10.5 加分层模式 layered=True——图层分开、文字走真文本轨）。

    结构（他 15:21 口头需求：能调位置大小、成段加减速——已烧进像素的
    层内动画拆不开，但段级和声音层能全给）：
      主轨「成片(按镜)」= 按镜窗真值切段（同坐标无缝），每段独立可
        删除/换序/变速/调色；声音全部抽走（volume=0），动画面不带动声音。
      「原声」轨 = unified_timeline meta.audio 真值全长。
      「BGM」轨 = meta.bgm 全长（若原声文件本身已混入 BGM，把这条拉 0）。
      「音效」轨 = cut.json sfx_events 逐事件挂 sfx/<type>.wav，
        t_hit 时刻 + db→线性音量（与 mux_audio 同口径 10^(db/20)）。
      原声文件找不到时视频轨保留原声（不静音），结果里如实标注。
    layered=True 走分层模式（见 _export_film_layered）。
    film 缺省取任务目录最新非 proxy mp4；字幕轨默认不加（成片已烧字）。"""
    P = _pjyd()
    film = film or _latest_film(task_dir)
    if not film or not os.path.exists(film):
        return {"ok": False, "error": "任务目录没有成片 mp4，先渲染再导"}
    if layered:
        return _export_film_layered(task_dir, film,
                                    _clean_draft_name(draft_name or
                                                      os.path.basename(
                                                          task_dir.rstrip("/\\"))),
                                    draft_dir)
    draft_dir, how = resolve_draft_dir(task_dir, draft_dir)
    draft_name = _clean_draft_name(draft_name or
                                   os.path.basename(task_dir.rstrip("/\\")))

    mat = P.VideoMaterial(film)               # 探测真值：宽高/时长(µs)
    dur_s = mat.duration / P.SEC
    w, h = int(mat.width or 1920), int(mat.height or 1080)

    script = P.DraftFolder(draft_dir).create_draft(
        draft_name, w, h, fps=30, allow_replace=True)
    script.append_track(P.TrackSpec(P.TrackType.video, "成片(按镜)"))

    wins = _shot_windows(task_dir, dur_s)
    if wins:
        for a, b in wins:
            d = b - a
            script.add_segment(
                P.VideoSegment(film,
                               target_timerange=P.trange_seconds(a, duration=d),
                               source_timerange=P.trange_seconds(a, duration=d),
                               volume=0.0),
                "成片(按镜)")
        seg_n = len(wins)
        muted = True
    else:
        script.add_segment(
            P.VideoSegment(film, P.trange_seconds(0, duration=dur_s)),
            "成片(按镜)")
        seg_n, muted = 1, False

    # ── 声音拆轨（S10.5 抽出共用：成片/分层两模式同一段代码）──
    audio = _add_audio_tracks(script, P, task_dir, dur_s)
    tracks_added = audio["tracks"]
    voice, bgm, sfx_n = audio["voice"], audio["bgm"], audio["sfx_n"]

    srt_n = 0
    tl = _load_timeline(task_dir)
    if with_srt and tl:
        srt_path = os.path.join(draft_dir, draft_name, "_subs.srt")
        srt_n = sentences_to_srt(tl.get("sentences"), srt_path)
        if srt_n:
            script.import_srt(srt_path, "字幕",
                              text_style=P.TextStyle(size=5, align=1),
                              clip_settings=P.ClipSettings(
                                  transform_y=-0.8))
    script.save()                              # 写 draft_content.json

    readme = os.path.join(draft_dir, draft_name, "_jianying_readme.md")
    with open(readme, "w", encoding="utf-8") as f:
        f.write(_readme_content(task_dir, film, dur_s,
                                seg_n=seg_n, muted=muted,
                                tracks=tracks_added, sfx_n=sfx_n,
                                voice=voice, bgm=bool(bgm)))

    return _result(task_dir, draft_dir, draft_name, how, dur_s,
                   srt_n, with_srt, seg_n=seg_n, muted=muted,
                   tracks=tracks_added, sfx_n=sfx_n)


def export_roughcut(task_dir, src_video, segments, sentences=None,
                    draft_name=None, draft_dir=None):
    """粗剪模式导出（S11 auto-editor 链消费）。

    segments = [{"src_in": 秒, "src_out": 秒}, ...] 保留段（源素材坐标），
    依次首尾对拼上轨；sentences = unified_timeline 句级真值（可选，
    有就出字幕轨——粗剪没有烧字幕，剪映里删错句要看着字幕）。"""
    P = _pjyd()
    if not src_video or not os.path.exists(src_video):
        return {"ok": False, "error": "源素材不存在：%s" % src_video}
    segs = [s for s in (segments or [])
            if float(s.get("src_out", 0)) - float(s.get("src_in", 0)) > 0.05]
    if not segs:
        return {"ok": False, "error": "保留段为空，先跑 auto-editor 再导"}
    draft_dir, how = resolve_draft_dir(task_dir, draft_dir)
    draft_name = _clean_draft_name(draft_name or
                                   os.path.basename(task_dir.rstrip("/\\")))

    mat = P.VideoMaterial(src_video)
    src_dur_s = mat.duration / P.SEC
    w, h = int(mat.width or 1920), int(mat.height or 1080)
    # 段坐标必须落在源素材时长内（auto-editor 时间戳是秒，越界=剪到尾巴外）
    for s in segs:
        if float(s["src_out"]) > src_dur_s + 0.2:
            return {"ok": False, "error":
                    "保留段 %.2f-%.2f 越过素材尾 %.2fs"
                    % (s["src_in"], s["src_out"], src_dur_s)}

    script = P.DraftFolder(draft_dir).create_draft(
        draft_name, w, h, fps=30, allow_replace=True)
    script.append_track(P.TrackSpec(P.TrackType.video, "粗剪"))
    t_cursor = 0.0
    for s in segs:
        d = float(s["src_out"]) - float(s["src_in"])
        script.add_segment(
            P.VideoSegment(
                src_video,
                P.trange_seconds(t_cursor, duration=d),
                source_timerange=P.trange_seconds(float(s["src_in"]),
                                                  duration=d)),
            "粗剪")
        t_cursor += d

    srt_n = 0
    if sentences:
        srt_path = os.path.join(draft_dir, draft_name, "_subs.srt")
        srt_n = sentences_to_srt(sentences, srt_path)
        if srt_n:
            script.import_srt(srt_path, "字幕",
                              text_style=P.TextStyle(size=5, align=1),
                              clip_settings=P.ClipSettings(transform_y=-0.8))
    script.save()

    readme = os.path.join(draft_dir, draft_name, "_jianying_readme.md")
    with open(readme, "w", encoding="utf-8") as f:
        f.write("# 剪映粗剪草稿\n\n源素材：%s ｜ 保留 %d 段 ｜ "
                "成片坐标 %.2fs（原 %d 段静音/错句已剔除）\n\n"
                "错句修剪：字幕轨和画面是按句对齐的，在剪映里整段删除即可。\n"
                % (os.path.basename(src_video), len(segs), t_cursor,
                   len(segs)))
    return _result(task_dir, draft_dir, draft_name, how, t_cursor,
                   srt_n, bool(sentences), roughcut=True, seg_n=len(segs))


# ── 内部 ──

def _latest_film(task_dir):
    import glob as _g
    cands = [p for p in _g.glob(os.path.join(task_dir, "*.mp4"))
             if not os.path.basename(p).startswith("cut_proxy")]
    return max(cands, key=os.path.getmtime) if cands else None


def _load_timeline(task_dir):
    try:
        return json.load(open(os.path.join(task_dir, "unified_timeline.json"),
                              encoding="utf-8"))
    except Exception:
        return None


def _clean_draft_name(name):
    """草稿名=剪映草稿根下的文件夹名，收掉路径分隔符与非法字符。"""
    bad = '\\/:*?"<>|'
    out = "".join(c for c in str(name) if c not in bad).strip()
    return out[:60] or "落剪草稿"


def _result(task_dir, draft_dir, draft_name, how, dur_s, srt_n, with_srt,
            roughcut=False, seg_n=None, muted=False, tracks=None, sfx_n=0):
    dp = os.path.join(draft_dir, draft_name)
    r = {"ok": True, "mode": "roughcut" if roughcut else "film",
         "draft_dir": dp, "draft_name": draft_name, "where": how,
         "duration_sec": round(dur_s, 3), "with_srt": with_srt,
         "srt_n": srt_n, "seg_n": seg_n, "tracks": tracks or [],
         "sfx_n": sfx_n, "muted": muted}
    if seg_n is not None:
        r["seg_n"] = seg_n
    if how == "fallback":
        hint = broken_symlink_hint()
        r["note"] = ("剪映草稿目录未探测到，草稿已落任务目录 _jianying/"
                     "，整个文件夹拷进剪映草稿目录（素材是绝对路径）即可打开")
        if hint:
            r["note"] += "。" + hint
            r["broken_hint"] = hint
    return r
