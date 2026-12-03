"""workbench/feed_ref.py —— 喂一条对标链接，同时跑两套蒸馏

用户的默认设定（2026-11-23）：
  **只给一个抖音分享链接，默认两样都做**：文案 + 画面（动效/版式/配色/字体/打光/背景/审美/声音）。
  如果只要其中一样，用户会明确说「只要文案」或「只要画面」。

为什么单独写一个编排器，不直接改 distill/reverse：
  那两个函数只负责「输入 → 输出」的单步转换，不该管下载、抽帧、分流。
  这里只做编排，每一步都能单独失败、单独报原因，不假装整条成功。

链路（物理上一拆两路，逻辑上一条命令）：
  ① 下载视频（外部 skill / 本地已有文件）
  ② ffmpeg 拆音轨 → ASR 转写 → distill（文案规则）
  ③ ffmpeg 抽帧   → 视觉反拆 → reverse（8 类零件）
"""
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)


def _load_capture():
    """按路径加载 capture/capture.py。

    为什么不用 `import capture.capture`：capture 目录没有 __init__.py（不是包），
    而且 capture 这个名字容易和别的库撞，直接按文件加载最稳。
    """
    import importlib.util
    p = os.path.join(ROOT, "capture", "capture.py")
    if not os.path.exists(p):
        raise RuntimeError("找不到采集器 capture/capture.py")
    spec = importlib.util.spec_from_file_location("dy_capture", p)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def download_from_link(link, workdir, step, need_transcript=True):
    """抖音分享链接 → 本地视频（顺带转写稿）。

    **这里原来是断的**：`run()` 见到 link 就直接返回「需要先把链接下载成本地视频」，
    等于用户填了链接什么也不会发生（2026-11-24 用户指出「逻辑不对」）。
    现在真去下载：解析链接 → 抓流（重试 3 次）→ 下两轨合流 → 转写。
    """
    m = _load_capture()
    idx = m.capture_one(
        link, workdir,
        onstep=lambda msg, _d=None: step(msg),
        want_frames=False,          # 帧交给后面的 grab_frames 按全片均分抽，质量更好
        want_transcript=need_transcript,
    )
    if not idx.get("video"):
        raise RuntimeError("下载完成但没拿到视频文件")
    checks = idx.get("checks") or {}
    if checks.get("有声音") is False and need_transcript:
        raise RuntimeError("这条视频没有音轨，没法蒸馏文案（反拆画面不受影响）")
    return idx


# ══════════ 下载缓存（2026-12-03 他拍板：同一条链接视频只下一次）══════════
# 痛点：文案蒸馏和视觉反拆各是一条独立流水线，各开各的 _ref/<时间戳> 工作目录，
# 同一条对标拆两样 = 视频下载两遍（1-3 分钟的白等）。现在把下载结果按链接
# 哈希落进共享缓存，第二次直接复用，几秒就位。
# 缓存放 dycutter/_feed/_dlcache/（项目内、与任务无关），meta.json 记录
# 视频/转写稿路径和采集时的检查结论，供下次命中时原样复用。

def _dl_cache_dir(link):
    """链接 → 缓存目录。key = 分享文案里第一个 URL 的 md5 前 16 位。"""
    m = re.search(r"https?://\S+", (link or "").replace("\u3000", " "))
    key_src = (m.group(0) if m else (link or "")).strip().rstrip("/?,;")
    if not key_src:
        raise RuntimeError("链接里解析不出可缓存的地址")
    h = hashlib.md5(key_src.encode("utf-8")).hexdigest()[:16]
    d = os.path.join(ROOT, "_feed", "_dlcache", h)
    os.makedirs(d, exist_ok=True)
    return d


def _copy_into_work(src, work):
    """把缓存里的文件复制进本次工作目录（保持原有目录布局，下游零改动）。"""
    if not src or not os.path.exists(src):
        return ""
    os.makedirs(work, exist_ok=True)
    dst = os.path.join(work, os.path.basename(src))
    if os.path.abspath(dst) != os.path.abspath(src):
        shutil.copyfile(src, dst)
    return dst


def _download_cached(link, work, step, need_transcript=True):
    """带缓存的下载：命中直接复用视频（和转写稿），没命中才真下载。

    返回结构和 download_from_link 一致（多一个 cached 标记），
    且视频/转写稿都已复制进本次 work，run() 后续步骤不用改。
    """
    cdir = _dl_cache_dir(link)
    meta_fp = os.path.join(cdir, "meta.json")
    meta = {}
    if os.path.exists(meta_fp):
        try:
            meta = json.load(open(meta_fp, encoding="utf-8")) or {}
        except Exception:
            meta = {}
    cached_vid = meta.get("video") or ""
    if cached_vid and os.path.exists(cached_vid):
        step("这条链接之前下过：直接复用缓存视频，不再采集（几秒就位）")
        checks = meta.get("checks") or {}
        if checks.get("有声音") is False and need_transcript \
                and not os.path.exists(meta.get("transcript") or ""):
            raise RuntimeError("这条视频没有音轨，没法蒸馏文案（反拆画面不受影响）")
        dst = _copy_into_work(cached_vid, work)
        tdst = _copy_into_work(meta.get("transcript") or "", work)
        return {"video": dst or cached_vid,
                "video_id": meta.get("video_id") or "",
                "spec": meta.get("spec") or "",
                "checks": checks,
                "transcript": tdst,
                "cached": True}
    # 首次遇到这条链接：下载进缓存目录（转写稿也落缓存，下次不用重转）
    idx = download_from_link(link, cdir, step, need_transcript)
    meta = {
        "video": idx.get("video") or "",
        "transcript": os.path.join(cdir, "transcript_plain.txt")
                      if os.path.exists(os.path.join(cdir, "transcript_plain.txt"))
                      else "",
        "video_id": idx.get("video_id") or "",
        "spec": idx.get("spec") or "",
        "checks": idx.get("checks") or {},
        "ts": time.strftime("%Y-%m-%d %H:%M:%S"),
        "link_head": (link or "")[:120],
    }
    try:
        json.dump(meta, open(meta_fp, "w", encoding="utf-8"),
                  ensure_ascii=False, indent=1)
    except Exception:
        pass                        # meta 写不进去只影响下次缓存命中，本次照常
    dst = _copy_into_work(meta["video"], work)
    tdst = _copy_into_work(meta["transcript"], work)
    idx["video"] = dst or idx.get("video") or ""
    idx["transcript"] = tdst
    return idx


def ffmpeg() -> str:
    """找 ffmpeg。包内 bin/ 优先，系统 PATH 兜底，都没有就明确报错（不静默降级）。

    原来这里是 for c in ("ffmpeg","ffmpeg.exe") 挨个试——只在开发机成立，
    打包给用户后对方没装 ffmpeg 就直接挂。统一收到 ffbin 里判。
    """
    try:
        import ffbin
    except ImportError:
        if ROOT not in sys.path:
            sys.path.insert(0, ROOT)
        import ffbin
    return ffbin.ffmpeg_path()


def split_audio(video, outdir) -> str:
    """拆音轨成 16k 单声道 wav（ASR 要的标准格式）。"""
    os.makedirs(outdir, exist_ok=True)
    wav = os.path.join(outdir, "audio.wav")
    if os.path.exists(wav):
        return wav
    subprocess.run([ffmpeg(), "-y", "-i", video, "-vn", "-ac", "1",
                    "-ar", "16000", "-f", "wav", wav],
                   capture_output=True, timeout=900, check=True)
    return wav


def grab_frames(video, outdir, n=12) -> list:
    """按时间均分抽 n 帧。抽帧不是分镜，是为了让多模态模型看到全片的样子。"""
    os.makedirs(outdir, exist_ok=True)
    dur = probe_duration(video)
    if not dur:
        raise RuntimeError("读不到视频时长，无法均分抽帧")
    frames = []
    for i in range(n):
        t = dur * (i + 0.5) / n
        fp = os.path.join(outdir, f"f{i + 1:02d}.jpg")
        if not os.path.exists(fp):
            subprocess.run([ffmpeg(), "-y", "-ss", f"{t:.2f}", "-i", video,
                            "-frames:v", "1", "-q:v", "3", fp],
                           capture_output=True, timeout=120)
        if os.path.exists(fp):
            frames.append(fp)
    return frames


def probe_duration(video) -> float:
    """用 ffprobe 读时长；没有 ffprobe 就用 ffmpeg 的输出解析。"""
    try:
        r = subprocess.run(["ffprobe", "-v", "error", "-show_entries",
                            "format=duration", "-of", "json", video],
                           capture_output=True, text=True, timeout=60)
        if r.returncode == 0:
            d = json.loads(r.stdout or "{}")
            return float((d.get("format") or {}).get("duration") or 0)
    except Exception:
        pass
    try:
        r = subprocess.run([ffmpeg(), "-i", video], capture_output=True,
                           text=True, timeout=60)
        for line in (r.stderr or "").splitlines():
            if "Duration:" in line:
                hms = line.split("Duration:")[1].split(",")[0].strip()
                h, m, s = hms.split(":")
                return int(h) * 3600 + int(m) * 60 + float(s)
    except Exception:
        pass
    return 0.0


def transcribe(wav) -> str:
    """本地转写：优先 faster-whisper（已有模型缓存），失败再试 FunASR。

    ★ 2026-11-25 修：模型不能直接传 "small" 这个名字——那样 faster-whisper 会
      联网到 HuggingFace 校验，一断网/502 整条投喂就挂（实测栽过）。
      design/asr.py 已有本地缓存快照解析（_model_dir，离线可用），这里复用它，
      不另造一份缓存探测逻辑。
    """
    try:
        from faster_whisper import WhisperModel
        try:
            sys.path.insert(0, os.path.join(ROOT, "design"))
            from asr import _model_dir
            src = _model_dir("small")
        except Exception:
            src = "small"
        m = WhisperModel(src, device="cpu", compute_type="int8")
        segs, _ = m.transcribe(wav, language="zh", vad_filter=True)
        return "\n".join(s.text.strip() for s in segs if s.text.strip())
    except Exception as e1:
        try:
            from funasr import AutoModel
            m = AutoModel(model="paraformer-zh", vad_model="fsmn-vad", punc_model="ct-punc")
            r = m.generate(input=wav)
            return "\n".join(x.get("text", "") for x in r)
        except Exception as e2:
            raise RuntimeError(f"转写两条路都失败：whisper={e1} / funasr={e2}")


def run(video=None, link=None, mode="both", name="", style_desc="",
        track="知识分享", source_kind="", n_frames=12, onstep=None,
        workdir=None):
    """主入口。mode: both / copy / visual。

    返回结构里每一步都有 state 和原因，前端直接照着显示，不猜。

    ⚠ 这里**只产生产物，不登记风格**：用户要先看到结果、自己填名字，
    点保存才进风格库（2026-11-24 用户定的顺序）。
    保存走 save_copy_style() / save_visual_style()。
    """
    def step(msg, data=None):
        if onstep:
            onstep(msg, data or {})
        return msg

    out = {"ok": False, "mode": mode, "steps": [], "result": {}}
    # 反拆产物根随用户（2026-11-26 拍板）：feed_dir 设了就落用户目录，
    # 下载的视频/帧/文案都归那里；没设沿用内置 _feed。
    try:
        from workbench import store as _S
        _user_feed = _S.dir_setting("feed_dir", time.strftime("%Y%m%d_%H%M%S"))
    except Exception:
        _user_feed = None
    work = workdir or _user_feed \
        or os.path.join(ROOT, "_feed", time.strftime("%Y%m%d_%H%M%S"))
    os.makedirs(work, exist_ok=True)
    out["workdir"] = work

    try:
        # ① 视频从哪来
        if link and not video:
            step("收到链接，准备采集（首次要下载，约 1-3 分钟；下过的走缓存几秒）…")
            idx = _download_cached(link, work, step,
                                   need_transcript=(mode in ("both", "copy")))
            video = (idx or {}).get("video") or ""
            out["link"] = link
            out["cached_download"] = bool((idx or {}).get("cached"))
            out["capture"] = {k: idx.get(k) for k in
                              ("video_id", "video", "spec", "checks", "frames")}
        if not video or not os.path.exists(video):
            raise RuntimeError("没有可用的视频文件")
        out["video"] = video
        step(f"视频就位：{os.path.basename(video)}")

        # ② 文案那一路
        if mode in ("both", "copy"):
            # 采集时已经转写过就直接复用，别让用户等第二遍
            cached = os.path.join(work, "transcript_plain.txt")
            if os.path.exists(cached) and os.path.getsize(cached) > 50:
                text = open(cached, encoding="utf-8", errors="replace").read()
                step(f"复用采集时的转写稿：{len(text)} 字")
            else:
                wav = split_audio(video, work)
                step(f"音轨已拆：{os.path.getsize(wav) // 1024}k")
                text = transcribe(wav)
            if not text.strip():
                raise RuntimeError("转写结果为空（可能没音轨）")
            tp = os.path.join(work, "transcript.txt")
            open(tp, "w", encoding="utf-8").write(text)
            out["steps"].append({"k": "transcribe", "ok": True,
                                 "chars": len(text), "file": tp})
            step(f"转写完成：{len(text)} 字")

            if mode == "both" or mode == "copy":
                from ai import distill as D
                r = D.distill(text, name=name or "对标文案", style_desc=style_desc)
                md = r if isinstance(r, str) else str(r)
                step("文案规则已产出")
                # 先落在本次工作目录，等用户填名字点保存才正式进 rules/
                dc = os.path.join(work, "copy_rule.md")
                open(dc, "w", encoding="utf-8").write(md)
                out["copy_file"] = dc
                out["result"]["copy"] = {
                    "chars": len(md),
                    "headings": sum(1 for ln in md.splitlines() if ln.startswith("#")),
                    "preview": md[:600],
                }

        # ③ 画面那一路
        if mode in ("both", "visual"):
            # ★ 分镜级反拆（2026-11-27 他拍板）：先内容切分镜头、每镜取代表帧，
            #   拿到「每个分镜用了多少图层/什么动作」的分镜级事实；
            #   scenedetect 不可用或切不出（纯口播无切换）→ 回落均匀抽帧。
            shot_meta = None
            try:
                from ai import scenes as SC
                scenes = SC.scene_split(video)
                if len(scenes) >= 2:
                    frames, shot_meta = SC.scene_frames(
                        video, scenes, os.path.join(work, "frames"))
                    step(f"分镜切分：{len(scenes)} 个镜头，逐镜取代表帧 {len(frames)} 张")
                else:
                    step(f"镜头切换少（{len(scenes)} 个），按均匀抽帧走")
            except Exception as e:
                step("分镜切分不可用，回落均匀抽帧：" + str(e)[:80])
            if not frames:
                frames = grab_frames(video, os.path.join(work, "frames"), n=n_frames)
                step(f"抽帧 {len(frames)} 张")
            if not frames:
                raise RuntimeError("抽帧失败")
            from ai import reverse as R
            # 反拆只喂 8 张：抽 12 张是为了「留证据」，但一次塞 12 张大图，
            # 模型写到一半就被超时掐断（2026-11-24 实测 5 分钟失败），
            # 整个投喂流程跑不完。8 张足够看出手法，且能跑完。
            use = R._pick_frames(os.path.dirname(frames[0]), 8)
            r = R.reverse(use, name=name or "对标视觉", llm_obj=None,
                          shot_meta=shot_meta)
            if r.get("_parse_error"):
                raise RuntimeError("模型没返回合法 JSON：" + (r.get("_raw") or "")[:200])
            step("视觉零件已拆出")
            # 落一份可读的组件 md（先放工作目录，保存时才进 library/）
            md_fp, raw_fp, saved = R.save_components(
                r, name or "对标视觉", os.path.join(work, "library"), frames)
            out["visual_file"] = md_fp
            out["frames"] = saved
            out["result"]["visual"] = {
                "components": len(r.get("components") or []),
                "shots": len(r.get("shots") or []),
                "summary": r.get("style_summary") or "",
                "names": [c.get("name") for c in (r.get("components") or [])
                          if c.get("name")][:12],
            }
            if shot_meta:
                # S12（2026-12-01）：镜号映射透传给配方卡证据链（帧→第N镜）
                out["result"]["visual"]["shot_meta"] = shot_meta

            # ③-b 版式：同一批帧再读一遍「标题放哪、多大、字幕压哪」。
            # 零件（reverse）管怎么动，版式（form）管怎么摆 —— 两件事，缺版式
            # 画面台就只能画中性占位。这里失败不算整条流水线失败：零件已经拿到了，
            # 版式读不出来就如实标出来，别把用户已经等到的产物一起丢掉。
            try:
                from ai import form as Fm
                # 版式只需要看「几种不同场景」，4 张就够，多了纯烧时间
                fd = Fm.learn(R._pick_frames(os.path.dirname(frames[0]), 4),
                              name or "对标视觉", r)
                if fd.get("_parse_error"):
                    out["result"]["visual"]["form_error"] = "版式读不出来（模型没给合法 JSON）"
                    step("版式没读出来：模型返回不合法，零件仍然可用")
                else:
                    ffp = Fm.save_form(fd, name or "对标视觉",
                                       os.path.join(work, "library"))
                    out["form_file"] = ffp
                    out["result"]["visual"]["form"] = {
                        "name": fd.get("name") or "",
                        "palette": fd.get("palette") or {},
                        "notes": fd.get("notes") or "",
                        "title_at": [fd.get("title", {}).get("x"),
                                     fd.get("title", {}).get("y")],
                        "caption": bool((fd.get("caption") or {}).get("show")),
                    }
                    step("版式已读出：标题 %s%% / %s%%，%s"
                         % (int(fd.get("title", {}).get("x") or 0),
                            int(fd.get("title", {}).get("y") or 0),
                            fd.get("name") or "未命名"))
            except Exception as e:                 # 版式是加分项，不能拖垮整条链
                out["result"]["visual"]["form_error"] = str(e)
                step("版式这一步出错：" + str(e))

        out["ok"] = True
        out["workdir"] = work
        return out

    except Exception as e:
        out["error"] = str(e)
        out["steps"].append({"k": "fail", "ok": False, "why": str(e)})
        step("失败：" + str(e))
        return out


# ══════════ 用户命名后保存（产物 → 风格库）══════════
# 为什么不在跑完时自动登记：用户 2026-11-24 定的顺序是
# 「先出产物 → 我看一眼 → 自己填风格名 → 保存」，不许替他命名。

def save_copy_style(md_file, name, desc="", author="", source="对标链接蒸馏"):
    """蒸馏产物 + 用户填的名字 → 正式写进 rules/ 并登记成风格。"""
    from ai import distill as D
    if not os.path.exists(md_file):
        raise RuntimeError("找不到蒸馏产物，可能已被清理，请重新跑一次")
    md = open(md_file, encoding="utf-8", errors="replace").read()
    # 跑的时候用的是占位名，标题按用户最终定的名改掉
    lines = md.splitlines()
    for i, ln in enumerate(lines[:3]):
        if ln.startswith("# "):
            lines[i] = "# 写作规则：" + name
            break
    md = "\n".join(lines)
    fp = D.save_rule(md, name)          # 同名自动加后缀，不覆盖旧规则
    st = D.register_style(name, desc, fp, source)
    return {"ok": True, "kind": "copy", "rule": fp, "style": st, "chars": len(md)}


def save_visual_style(md_file, name, desc="", author="", task_id="", frames=None,
                      form_file=""):
    """反拆产物 + 用户填的名字 → 正式写进 library/ 并登记成风格。"""
    import re
    import shutil
    from ai import reverse as R
    if not os.path.exists(md_file):
        raise RuntimeError("找不到反拆产物，可能已被清理，请重新跑一次")
    md = open(md_file, encoding="utf-8", errors="replace").read()
    lines = md.splitlines()
    if lines and lines[0].startswith("# 视觉组件库"):
        lines[0] = "# 视觉组件库：" + name
    md = "\n".join(lines)

    out_dir = os.path.join(ROOT, "library")
    os.makedirs(out_dir, exist_ok=True)
    slug = re.sub(r"[\\/:*?\"<>|\s]+", "_", (name or "style").strip())[:40] or "style"
    fp = os.path.join(out_dir, f"code_{slug}.md")
    n = 2
    while os.path.exists(fp):          # 同名不覆盖，加序号
        fp = os.path.join(out_dir, f"code_{slug}_{n}.md")
        n += 1
    open(fp, "w", encoding="utf-8").write(md)

    # 版式一起入库：只留零件的话，画面台拿不到「标题放哪」这类参数，
    # 下次预览又是中性占位（这就是 2026-11-24 之前的状态）。
    forms_rel = []
    if form_file and os.path.exists(form_file):
        fname = "form_%s%s" % (slug, os.path.splitext(form_file)[1] or ".json")
        fdest = os.path.join(out_dir, fname)
        if os.path.abspath(fdest) != os.path.abspath(form_file):
            shutil.copyfile(form_file, fdest)
        forms_rel.append("library/" + fname)

    # 示例帧也搬进 library/：留在 _feed/<时间戳>/ 里，一清缓存就断图，
    # 风格卡变一排红叉（之前就是这样）。搬过来才是真资产。
    kept = []
    fdir = os.path.join(out_dir, "frames_" + slug)
    for fp in (frames or []):
        try:
            if not os.path.exists(fp):
                continue
            os.makedirs(fdir, exist_ok=True)
            dst = os.path.join(fdir, os.path.basename(fp))
            if os.path.abspath(dst) != os.path.abspath(fp):
                if not os.path.exists(dst):
                    shutil.copyfile(fp, dst)
            kept.append(dst)
        except Exception:
            pass

    st, merged = R.register_style_for_author(
        name, desc, fp, kept, author=author, task_id=task_id,
        forms=forms_rel)

    # 组件落零件库（2026-11-25 修断链）：命名保存时读产物同目录的
    # code_*.json，组件 upsert 进 parts，编排/渲染才真正用得上。
    parts_n = 0
    json_cand = os.path.splitext(md_file)[0] + ".json"
    if os.path.exists(json_cand):
        try:
            parts_n = R.register_parts_from_json(
                json_cand, slug=slug,
                source_kind=(desc or "")[:40], fit_topic=(desc or ""))
        except Exception:
            parts_n = 0

    return {"ok": True, "kind": "visual", "code": fp, "style": st,
            "merged": merged, "author": author, "forms": forms_rel,
            "frames": len(kept), "parts": parts_n}


if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser(description="喂一条对标，同时跑文案+画面两套蒸馏")
    ap.add_argument("--video", help="本地视频路径（推荐先用 skill 下载好）")
    ap.add_argument("--link", help="抖音分享链接（会自动下载 + 转写 + 抽帧）")
    ap.add_argument("--mode", default="both", choices=["both", "copy", "visual"])
    ap.add_argument("--name", default="")
    args = ap.parse_args()
    r = run(video=args.video, link=args.link, mode=args.mode, name=args.name)
    print(json.dumps({k: v for k, v in r.items() if k != "frames"},
                     ensure_ascii=False, indent=1)[:3000])
