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


def resolve_draft_dir(task_dir=None):
    """三级兜底，返回 (draft_dir, how)。how ∈ settings/probe/fallback。

    settings 键读 workbench.store（ai 层懒 import 的既有先例：
    distill/feed/reverse 同款）。"""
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

def _readme_content(task_dir, film, dur_s):
    """从编排真值出一份镜号/文案/动效一览，落草稿旁 _jianying_readme.md。"""
    lines = ["# 剪映草稿附注", "",
             "成片：%s ｜ 时长 %.2fs ｜ 生成于落剪（dycutter）" % (
                 os.path.basename(film), dur_s), ""]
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
        lines += ["| 镜 | 起秒 | 止秒 | 文案 | 动效/形态 |",
                  "|---|---|---|---|---|"]
        for r in rows:
            lines.append("| %s | %s | %s | %s | %s |" % tuple(
                "" if v is None else v for v in r))
    else:
        lines.append("（任务目录没有编排/剪辑真值，无镜表）")
    lines += ["", "改完在剪映里直接导出即可；要不要回灌成片由你定。"]
    return "\n".join(lines)


# ── 主入口 ──

def export_film(task_dir, film=None, draft_name=None, with_srt=False):
    """成片模式导出。返回 dict（ok/draft_dir/draft_name/how/...）。

    film 缺省取任务目录最新非 proxy mp4；字幕轨默认不加（成片已烧字）。"""
    P = _pjyd()
    film = film or _latest_film(task_dir)
    if not film or not os.path.exists(film):
        return {"ok": False, "error": "任务目录没有成片 mp4，先渲染再导"}
    draft_dir, how = resolve_draft_dir(task_dir)
    draft_name = _clean_draft_name(draft_name or
                                   os.path.basename(task_dir.rstrip("/\\")))

    mat = P.VideoMaterial(film)               # 探测真值：宽高/时长(µs)
    dur_s = mat.duration / P.SEC
    w, h = int(mat.width or 1920), int(mat.height or 1080)

    script = P.DraftFolder(draft_dir).create_draft(
        draft_name, w, h, fps=30, allow_replace=True)
    script.append_track(P.TrackSpec(P.TrackType.video, "成片"))
    script.add_segment(
        P.VideoSegment(film, P.trange_seconds(0, duration=dur_s)), "成片")

    srt_n = 0
    if with_srt:
        tl = _load_timeline(task_dir)
        if tl:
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
        f.write(_readme_content(task_dir, film, dur_s))

    return _result(task_dir, draft_dir, draft_name, how, dur_s,
                   srt_n, with_srt)


def export_roughcut(task_dir, src_video, segments, sentences=None,
                    draft_name=None):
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
    draft_dir, how = resolve_draft_dir(task_dir)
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
            roughcut=False, seg_n=None):
    dp = os.path.join(draft_dir, draft_name)
    r = {"ok": True, "mode": "roughcut" if roughcut else "film",
         "draft_dir": dp, "draft_name": draft_name, "where": how,
         "duration_sec": round(dur_s, 3), "with_srt": with_srt,
         "srt_n": srt_n}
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
