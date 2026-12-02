"""
workbench/server.py —— 口播剪辑工作台本地服务（零第三方依赖）

本版目标（2026-11-23 交互重构）：
  对话框只负责「人和 AI 说话」，每个板块都有自己的直连入口与兜底表单，
  不再出现「想改模型也得先跟 AI 说一句」这种反人类路径。

路由分组：
  基础     /api/health /api/bootstrap /api/project /api/timeline /api/chat(SSE)
  任务     /api/tasks /api/tasks/create /api/tasks/update /api/tasks/delete /switch
  素材     /api/assets /api/assets/text /api/upload /api/assets/delete
  产物     /api/outputs /api/file
  规则/库  /api/rules /api/rules/save /api/codelib
  模型     /api/models /api/models/save /api/models/preset /api/key
  能力     /api/caps /api/caps/save
  开源     /api/oss /api/oss/save /api/oss/prompt /api/oss/bundle /api/oss/remove
  复盘     /api/analytics
  设置     /api/settings /api/settings/save
  文件     /media/<name>（当前任务） /t/<task>/<rel>（任意任务，防穿越）

安全边界：只监听 127.0.0.1；文件路由一律 realpath 校验，不越出项目根与存储根。
"""

import json
import mimetypes
import os
import re
import shutil
import subprocess
import sys
import threading
import time
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import unquote, urlparse, parse_qs

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
WEB = os.path.join(HERE, "web")
sys.path.insert(0, ROOT)
sys.path.insert(0, HERE)

# 包内 ffmpeg 优先：把 <项目根>/bin 插到 PATH 最前面。
# 全项目几十处 subprocess.run(["ffmpeg", ...]) 由此统一命中包内版本，
# 用户机器上不用装 ffmpeg 也能跑。（找不到 bin/ 时静默跳过，退回系统 PATH）
try:
    import ffbin
    ffbin.ensure_path()
except Exception:                                  # noqa: BLE001 - 入口不许因它起不来
    ffbin = None                                   # type: ignore

import store as S            # 持久化层（任务/设置/开源登记）
import evolve as EV          # 进化层（待确认池/冲突/快照/回滚）

PROJECT = None          # 当前任务目录，由 main() 设定


def _inside(root: str, p: str) -> bool:
    """p 是否落在 root 目录之内。

    接口收到的路径一律先过这一关：前端正常只会传自己的工作目录，
    但万一有人传 `../../..`，不能让他把文件写到项目外面去。
    """
    try:
        rp, rr = os.path.abspath(p), os.path.abspath(root)
        return os.path.commonpath([rp, rr]) == rr
    except Exception:
        return False
PORT = 7878


def set_project(p):
    """切换当前任务。统一走这里，避免散落的 global 声明（Python 不允许
    「先用后 global」——那会在编译期直接 SyntaxError）。"""
    global PROJECT
    PROJECT = p
    return PROJECT


# ── 「这句是提问还是开工」的判定 ──
# 2026-11-23 用户报的 bug：「现在能干什么」被当任务名自动建了任务。
# 判据用中文里真实的开工说法，宁可漏建（用户再说一句就建）也不许误建：
# 误建会留一堆垃圾任务，还得手动删，比漏建烦得多。
_START_WORDS = (
    "做一条", "做个", "做期", "做一期", "剪一条", "剪个", "剪期", "剪一期",
    "出一条", "出个", "出期", "来一条", "来一期", "帮我做", "帮我剪",
    "我要做", "我想做", "给我做", "给我剪", "开工", "开始做", "开始剪",
    "生成一条", "生成一期", "写一条", "写一期",
)
_ASK_WORDS = (
    "怎么", "如何", "什么", "为什么", "能不能", "可不可以", "是不是",
    "有哪些", "有什么", "能不能", "干嘛", "干啥", "介绍", "说明", "区别",
    "现在", "目前", "状态", "怎么办", "有没有",
)


def _wants_to_start(text: str) -> bool:
    """这句话是不是「要开工」。

    规则：命中开工词 → True；只命中提问词 → False；
    两者都没命中（比如「关于手机摄影的一天」这种纯选题）→ False，
    因为光给一个选题不等于让我建任务，先答再说更安全。
    """
    t = (text or "").strip()
    if not t:
        return False
    if any(w in t for w in _START_WORDS):
        return True
    if any(w in t for w in _ASK_WORDS):
        return False
    return False


def _task_name_from(text: str, limit: int = 22) -> str:
    """从一句话里抠出能当任务名的部分。

    不把整句问句原样抄上去（那是上一个 bug 的根源），
    做法：去掉开工动词前缀、去掉标点和空白、去掉末尾的问号／语气词。
    """
    import re as _re
    t = _re.sub(r"\s+", " ", (text or "").strip())
    for w in _START_WORDS:
        if t.startswith(w):
            t = t[len(w):]
            break
    # 只取第一个小句：后面通常是附加要求（「，要 3 分钟」「；风格轻快」），
    # 塞进任务名会变成一长串，看着像备注而不是选题。
    t = _re.split(r"[，,；;。]", t)[0]
    t = t.strip("，,。.：:；;！!？?、的 ")
    # 再去掉残留在开头的量词（「一期手机摄影」「一条保温杯」→「手机摄影」「保温杯」）
    t = _re.sub(r"^(?:这|那)?(?:一期|一条|一个|一期视频|一条视频)", "", t).strip("，,。.：:；;！!？?、的 ")
    # ★ 去掉「关于…的片子」这种口语外壳（实测：「帮我剪一条关于手机摄影入门的片子」
    #   建出来叫「关于手机摄影入门的片子」，看着像文件名，不像选题）
    t = _re.sub(r"^(?:关于|有关|讲讲|聊聊|说一下)", "", t).strip("，,。.：:；;！!？?、的 ")
    t = _re.sub(r"的(?:片子|视频|内容|东西|教程|小片)$", "", t).strip("，,。.：:；;！!？?、的 ")
    # 抠空了才退回原文（总得有个名字），但绝不合成问句。
    # ★ 阈值是 2 不是 4：「我想做一期讲理财的视频」洗完就是「讲理财」（3 个字），
    #   短不等于没意义；按 4 判断会把洗干净的又退回整句，等于白洗。
    if len(t) < 2:
        t = _re.sub(r"\s+", " ", (text or "").strip())
    return t[:limit] or "对话新建的任务"


MIME = {
    ".mp4": "video/mp4", ".webm": "video/webm", ".png": "image/png",
    ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".webp": "image/webp",
    ".gif": "image/gif", ".svg": "image/svg+xml",
    ".json": "application/json; charset=utf-8",
    ".html": "text/html; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".js": "text/javascript; charset=utf-8",
    ".md": "text/markdown; charset=utf-8",
    ".txt": "text/plain; charset=utf-8",
    ".wav": "audio/wav", ".mp3": "audio/mpeg", ".m4a": "audio/mp4",
    ".woff2": "font/woff2",
}

TEXT_EXT = {".json", ".md", ".txt", ".js", ".css", ".py", ".html", ".csv", ".log", ".yml", ".yaml"}


def _read_json(path, default=None):
    return S.read_json(path, default)


def _write_json(path, obj):
    S.write_json(path, obj)


def _fmt_time(ts):
    return time.strftime("%Y-%m-%d %H:%M", time.localtime(ts))


# ═══════════════════════════ 数据聚合 ═══════════════════════════

def need_task(tid=None) -> str:
    """取一个**确定存在**的任务目录；取不到就抛人话错误。

    允许「0 任务」之后，PROJECT 可能是 None。凡是「产物要落盘到某个任务」的
    接口，都必须先过这一关，否则会一路传到 os.path.join 崩成
    TypeError: expected str, bytes or os.PathLike object, not NoneType。
    """
    tp = _task_dir(tid) or PROJECT
    if tp and os.path.isdir(tp):
        return tp
    raise RuntimeError("现在没有当前任务，没地方落盘。先去「新建任务」开一个再操作。")


def project_payload(p: str = None) -> dict:
    p = p or PROJECT
    # 没有当前任务是**合法状态**（任务列表允许 0 条，用户定的）。
    # 这里返回一个字段齐全的空壳，而不是崩掉或假装有个任务。
    if not p or not os.path.isdir(p):
        return {"id": "", "name": "", "path": "", "status": "idle", "empty": True,
                "segments": [], "total": 0, "proxyUrl": "", "alpha": "",
                "cur": "", "files": [], "hasCut": False}
    cut = _read_json(os.path.join(p, "cut.json")) or {}
    track = _read_json(os.path.join(p, "track.json")) or {}
    timeline = _read_json(os.path.join(p, "timeline.json")) or {}
    meta = _read_json(os.path.join(p, "task.json")) or {}
    # 口播句（beat）：主时间轴的唯一数据源。没有就返回空，界面如实说「还没写稿」，
    # 绝不用界面里的示例句子充数（用户定的：不造假数据）。
    script = _read_json(os.path.join(p, "script.json")) or {}
    # 稿子段数（他问：左栏分段和 script.json 分段啥关系）——
    # 主时间轴吃 cut.json（编排产物），script.json 是文案分段（编排的输入源），
    # 两边段数不一致 = 稿子更新了但编排没跟上，前端拿这个数提示用户
    try:
        script_seg_n = len(script.get("segments") or [])
    except Exception:
        script_seg_n = 0

    proxy = cut.get("proxy") or os.path.join(p, "cut_proxy.mp4")
    # 预览优先带 alpha 的代理，否则预览是矩形、成片是抠像轮廓（R2 铁律）
    alpha = os.path.join(p, "cut_alpha.webm")
    use = alpha if os.path.exists(alpha) else proxy
    base = os.path.basename(p.rstrip("/\\"))
    ok = os.path.exists(use)

    # 背景素材：**只对有人像的任务有意义**（用户定的：只有人像需要背景）。
    # 无人像时如实说「不需要」，而不是显示一张没用上的图 —— 免得用户以为生效了。
    bg_url, bg_why, bg_kind = "", "", "none"
    try:
        from ai import backdrop as BD
        bpath, bg_why, bg_kind = BD.resolve(p)
        if bpath and bg_kind == "image":
            try:
                still = BD.make_still(bpath, 1920, 1080)
                dst = os.path.join(p, "assets_bg.png")
                if not os.path.exists(dst) or os.path.getmtime(still) > os.path.getmtime(dst):
                    import shutil as _sh
                    _sh.copy2(still, dst)
                bg_url = f"/t/{base}/assets_bg.png"
            except Exception as e:
                bg_why = f"背景图处理失败：{e}"
        elif bpath and bg_kind == "video":
            bg_url = f"/t/{base}/" + os.path.basename(bpath)
    except Exception as e:
        bg_why = f"背景识别失败：{e}"

    return {
        "name": base,
        "title": meta.get("name") or base,
        # 路线是「这个任务要干什么」：clip 做片 / reverse 拆对标 / distill 蒸馏 / scratch 临时快拆。
        # 界面头部和按钮组全按它分叉，否则三个不同路线的任务看起来一模一样。
        "route": meta.get("route") or "clip",
        "note": meta.get("note") or "",
        "created": meta.get("created") or "",
        "total": cut.get("total", 0),
        "scriptSegN": script_seg_n,
        "fps": cut.get("fps", 30),
        "w": 1920, "h": 1080,
        "bgUrl": bg_url, "bgWhy": bg_why, "bgKind": bg_kind,
        "src_w": track.get("src_w", 1080), "src_h": track.get("src_h", 1920),
        "proxyUrl": (f"/t/{base}/{os.path.basename(use)}") if ok else "",
        "alpha": os.path.exists(alpha),
        "proxyOk": ok,
        "segments": cut.get("segments", []),
        "chapters": cut.get("chapters", []),
        "track": track,
        "timeline": timeline,
        "script": {"title": script.get("title") or "",
                   "segments": script.get("segments") or []},
        "lib": _lib_size(),
        "form": _active_form(),
        "path": p,
        "status": meta.get("status") or ("done" if cut else "draft"),
    }


def _task_dir(tid):
    """按 id 找任务目录。id 可以是存储根下的目录名，也可以是当前任务名。"""
    if not tid:
        return PROJECT
    if PROJECT and os.path.basename(PROJECT) == tid:
        return PROJECT
    for r in S.get_tasks():
        if r["id"] == tid and os.path.isdir(r["path"]):
            return r["path"]
    root = S.get_settings()["storage_root"]
    p = os.path.join(root, tid)
    return p if os.path.isdir(p) else None


def _fitem(p: str, fp: str, tid: str) -> dict:
    st = os.stat(fp)
    isdir = os.path.isdir(fp)
    cnt = None
    if isdir:
        try:
            cnt = len([f for f in os.listdir(fp)
                       if f.lower().endswith((".png", ".jpg", ".html"))])
        except Exception:
            cnt = 0
    rel = os.path.relpath(fp, p).replace("\\", "/")
    return {
        "name": os.path.basename(fp),
        "rel": rel,
        "dir": isdir,
        "count": cnt,
        "size": 0 if isdir else st.st_size,
        "mtime": _fmt_time(st.st_mtime),
        "url": "" if isdir else f"/t/{tid}/{rel}",
        "text": (not isdir) and os.path.splitext(fp)[1].lower() in TEXT_EXT,
    }


def _video_role(name: str) -> str:
    """给任务根目录里的视频标身份 —— 交付件和预览件混在一张卡里，用户分不清。

    2026-11-24 用户问「这个成片是啥？是粗剪吗？哪个阶段是渲染」：
      根因就是这里只按扩展名收文件，不区分用途。
    """
    n = (name or "").lower()
    if n.endswith(".webm"):
        return "透明预览"        # VP9+alpha，给网页合成预览用，不是交付件
    if "proxy" in n:
        return "代理预览"        # 按成片顺序剪好的原素材，小体积，快速看
    if n.startswith("film_") or n == "cut.mp4":
        return "交付件"
    return "视频"


def outputs_payload(p: str) -> dict:
    """按「阶段」归集产物，让用户不翻磁盘也能看见每一步出了什么。

    ★ 顺序必须按**因果**排：包装层（渲染的输入）在成片（渲染的输出）之前。
      原来把「设计帧」排在自检后面，会让人以为片子先出再画包装，反了。
    """
    if not p or not os.path.isdir(p):
        return {"groups": [], "dir": "", "task": "", "empty": True,
                "task_name": "", "created": "", "updated": ""}
    tid = os.path.basename(p)
    # 2026-11-27 他要求：产物要标「来自哪个任务、什么时候输出的」，方便追溯查询。
    # 任务名从任务索引里按目录路径反查（id 目录名 ≠ 展示名，别拿 basename 混充）。
    task_name, created = "", ""
    try:
        _ap = os.path.normcase(os.path.abspath(p))
        for r in (S.get_tasks() or []):
            if r.get("path") and os.path.normcase(os.path.abspath(r["path"])) == _ap:
                task_name = r.get("name") or ""
                created = r.get("created") or ""
                break
    except Exception:
        task_name = ""
    if not created:
        try:
            created = _fmt_time(os.path.getctime(p))
        except Exception:
            created = ""
    # 输出时间 = 任务目录里所有产物的最新 mtime（比任务索引的 updated 字段更真）
    latest = 0.0
    for _root, _dirs, files in os.walk(p):
        for f in files:
            try:
                latest = max(latest, os.stat(os.path.join(_root, f)).st_mtime)
            except Exception:
                pass
    updated = _fmt_time(latest) if latest else ""
    groups = [
        ("input", "输入源", ["source.mp4", "_all.mp4", "audio.wav"]),
        ("script", "写稿产物", ["script.json", "script.md"]),
        ("arrange", "编排产物", ["cut.json", "cut.json.bak"]),
        ("design", "包装层 · 版式 / HUD", ["_design", "_design_over", "_hud", "_segs"]),
        ("render", "成片（可播）", []),
        ("check", "自检与量测", ["matte.json", "measure.json", "check.json", "track.json"]),
        ("frames", "关键帧", []),
    ]
    # 每个分组属于「总调度七步」的哪一步，直接标在卡上，别再让人自己猜
    STEP_OF = {
        "input": "第 3 步 · 素材",
        "script": "第 2 步 · 文案",
        "arrange": "第 4 步 · 编排",
        "design": "第 5 步 · 渲染的中间层（片子好不好看就看这里）",
        "render": "第 5 步 · 渲染的产物",
        "check": "第 6 步 · 自检",
        "frames": "第 6 步 · 自检用截图",
    }
    out = []
    for key, label, fixed in groups:
        items = []
        for name in fixed:
            fp = os.path.join(p, name)
            if os.path.exists(fp):
                items.append(_fitem(p, fp, tid))
        if key in ("render", "frames"):
            exts = (".mp4", ".webm") if key == "render" else (".png", ".jpg")
            for name in sorted(os.listdir(p)) if os.path.isdir(p) else []:
                fp = os.path.join(p, name)
                if (os.path.isfile(fp) and name.lower().endswith(exts)
                        and not name.startswith(".")):
                    it = _fitem(p, fp, tid)
                    if key == "render":
                        it["role"] = _video_role(name)
                    items.append(it)
        seen, dedup = set(), []
        for it in items:
            if it["name"] in seen:
                continue
            seen.add(it["name"])
            dedup.append(it)
        # 交付件排最前，预览件排后面 —— 用户第一眼要看的是能交出去的那个
        if key == "render":
            order = {"交付件": 0, "视频": 1, "代理预览": 2, "透明预览": 3}
            dedup.sort(key=lambda x: order.get(x.get("role") or "", 9))
        out.append({"stage": key, "label": label, "step": STEP_OF.get(key, ""),
                    "items": dedup, "n": len(dedup)})
    return {"task": tid, "groups": out, "dir": p,
            "task_name": task_name, "created": created, "updated": updated}


def home_payload() -> dict:
    """主屏一屏拿全：账号、发布台账、今日计划、未完成、复盘、AI 建议。

    ★ 只用真数据。平台数据靠人工回填，读不到就写 0，绝不编造趋势。
    """
    import datetime
    today = datetime.date.today().isoformat()

    # ── 发布台账 ──
    pub = S.get_publish()
    items = pub.get("items") or []
    by_plat = {"douyin": [], "channels": []}
    for x in items:
        by_plat.setdefault(x.get("platform") or "douyin", []).append(x)

    def _sum_stat(lst, k):
        return sum(int((x.get("stats") or {}).get(k) or 0) for x in lst)

    plat_stats = {}
    for k, lst in by_plat.items():
        plat_stats[k] = {
            "count": len(lst),
            "view": _sum_stat(lst, "view"),
            "like": _sum_stat(lst, "like"),
            "comment": _sum_stat(lst, "comment"),
            "follow": _sum_stat(lst, "follow"),
        }
    recent = sorted(items, key=lambda x: (x.get("published_at") or ""),
                    reverse=True)[:8]

    # ── 近 14 天发布趋势（按发布日期聚合，没数据就是 0）──
    trend = []
    for i in range(13, -1, -1):
        dt = (datetime.date.today() - datetime.timedelta(days=i)).isoformat()
        day_items = [x for x in items if (x.get("published_at") or "") == dt]
        trend.append({
            "date": dt,
            "label": dt[5:],   # MM-DD
            "count": len(day_items),
            "view": sum(int((x.get("stats") or {}).get("view") or 0) for x in day_items),
            "like": sum(int((x.get("stats") or {}).get("like") or 0) for x in day_items),
        })

    # ── 今日计划 + 未完成 ──
    plan = S.get_plan()
    todays = plan["daily"].get(today) or []
    pending = S.pending_plans()

    # ── 复盘：任务产出（复用 analytics）──
    an = analytics_payload()
    t = an.get("totals") or {}

    # ── AI 建议：基于真实状态的规则判断，不是模型即兴发挥 ──
    tips = []
    if not items:
        tips.append(("先发第一条", "台账还是空的。出一支片，发出去，回来把数据填上——没有真实数据，复盘全是猜。"))
    elif sum(p["count"] for p in plat_stats.values()) and \
            all(p["view"] == 0 for p in plat_stats.values()):
        tips.append(("数据还没回填", "已经登记的片子播放量都是 0。去平台后台抄一遍数据填进来，才看得出哪类内容跑得动。"))
    if pending:
        old = [p for p in pending if p.get("date") and p["date"] < today]
        if old:
            tips.append((f"{len(old)} 项过期未完成", "跨天没做完的先处理掉，不然计划表会变成一堆欠账。"))
    if not todays:
        tips.append(("今天还没列计划", "写 1-3 件事就够。列太多必然做不完，做不完就失去参考价值。"))
    todo_tasks = [x for x in (S.get_tasks() or []) if x.get("status") in ("doing", "draft")]
    if todo_tasks:
        tips.append((f"{len(todo_tasks)} 个任务没收尾", "草稿/进行中的任务挑一个推完，比同时开五个都停在半路有用。"))
    if not tips:
        tips.append(("状态健康", "台账有数据、计划有推进、任务没积压。保持这个节奏。"))

    return {
        "today": today,
        "publish": {
            "items": items, "recent": recent,
            "stats": plat_stats, "total": len(items),
            "trend": trend,
        },
        "plan": {"today": todays, "pending": pending, "date": today},
        "review": {
            "tasks": t.get("tasks", 0), "rendered": t.get("rendered", 0),
            "seconds": t.get("seconds", 0),
            "tokens": (t.get("prompt_tokens", 0) + t.get("completion_tokens", 0)),
            "runs": t.get("runs", 0),
        },
        "tips": [{"title": a, "body": b} for a, b in tips],
    }


def mounts_payload() -> dict:
    """素材挂载区：列出所有已挂载目录及其内容。只读，绝不改外部目录。

    files 里带 rel（相对挂载根的路径），前端点选时按 rel 精确取文件，
    支持子目录递归（素材常按日期/项目分文件夹）。
    """
    media_ext = (".mp4", ".mov", ".webm", ".mkv", ".avi", ".wav", ".mp3",
                 ".m4a", ".aac", ".flac", ".png", ".jpg", ".jpeg", ".webp",
                 ".gif", ".txt", ".md", ".srt")
    out = []
    for m in S.get_mounts():
        p = m["path"]
        files = []
        if os.path.isdir(p):
            try:
                for root, dirs, names in os.walk(p):
                    # 跳过隐藏目录，别把 .git 之类扫进来
                    dirs[:] = [d for d in dirs if not d.startswith(".")][:30]
                    for name in sorted(names):
                        if not name.lower().endswith(media_ext):
                            continue
                        fp = os.path.join(root, name)
                        rel = os.path.relpath(fp, p).replace(os.sep, "/")
                        try:
                            st = os.stat(fp)
                        except OSError:
                            continue
                        files.append({
                            "name": name, "rel": rel, "size": st.st_size,
                            "kind": _kind(name),
                            "mtime": _fmt_time(st.st_mtime),
                        })
                        if len(files) >= 400:
                            break
                    if len(files) >= 400:
                        break
            except PermissionError:
                files = []
        out.append({
            "id": m.get("id"), "path": p, "alias": m.get("alias"),
            "added": m.get("added"), "exists": os.path.isdir(p),
            "n_files": len(files), "files": files,
        })
    return {"mounts": out, "n": len(out)}


def _reveal_dir(path: str) -> dict:
    """在系统资源管理器里打开目录。仅本地桌面用，不对外暴露。"""
    import subprocess
    if not os.path.isdir(path):
        return {"ok": False, "err": "目录不存在"}
    try:
        if os.name == "nt":
            subprocess.Popen(["explorer", path])
        elif sys.platform == "darwin":
            subprocess.Popen(["open", path])
        else:
            subprocess.Popen(["xdg-open", path])
        return {"ok": True, "path": path}
    except Exception as e:
        return {"ok": False, "err": str(e)}


def assets_payload(p: str) -> dict:
    if not p or not os.path.isdir(p):
        return {"assets": [], "notes": [], "history": [], "dir": "", "task": "",
                "empty": True}
    ad = os.path.join(p, "assets")
    tid = os.path.basename(p)
    files = []
    if os.path.isdir(ad):
        for name in sorted(os.listdir(ad)):
            fp = os.path.join(ad, name)
            if os.path.isfile(fp):
                st = os.stat(fp)
                files.append({
                    "name": name, "size": st.st_size, "mtime": _fmt_time(st.st_mtime),
                    "url": f"/t/{tid}/assets/{name}", "kind": _kind(name),
                })
    notes = []
    for name, label in (("brief.md", "需求原文"), ("transcript.md", "对标转写"),
                        ("script_input.md", "文案底稿"), ("input.txt", "其它输入")):
        fp = os.path.join(p, name)
        if os.path.exists(fp):
            notes.append({"name": name, "label": label,
                          "text": open(fp, encoding="utf-8", errors="replace").read()[:20000]})
    hist = []
    hf = os.path.join(p, "input_history.jsonl")
    if os.path.exists(hf):
        for line in open(hf, encoding="utf-8", errors="replace"):
            line = line.strip()
            if not line:
                continue
            try:
                hist.append(json.loads(line))
            except Exception:
                pass
    return {"assets": files, "notes": notes, "history": hist[-50:], "dir": ad, "task": tid}


def _kind(name):
    e = os.path.splitext(name)[1].lower()
    if e in (".mp4", ".mov", ".webm", ".mkv", ".avi"):
        return "video"
    if e in (".wav", ".mp3", ".m4a", ".aac", ".flac"):
        return "audio"
    if e in (".png", ".jpg", ".jpeg", ".webp", ".gif"):
        return "image"
    if e in (".txt", ".md", ".srt", ".json", ".csv"):
        return "text"
    return "other"


def _tag_agg(items):
    """标签聚合：{标签: 计数}。分类不预设（2026-11-26 拍板），
    前端页签吃这个动态生成，不做写死的分类体系。"""
    agg = {}
    for x in items:
        tags = x.get("tags")
        if not isinstance(tags, list) or not tags:
            tags = ["未归类"]
        for t in tags:
            agg[t] = agg.get(t, 0) + 1
    return dict(sorted(agg.items(), key=lambda kv: -kv[1]))


def rules_payload() -> dict:
    """口播文案蒸馏规则库：rules/ 下每条规则一个 md。"""
    rd = os.path.join(ROOT, "rules")
    os.makedirs(rd, exist_ok=True)
    items = []
    for name in sorted(os.listdir(rd)):
        fp = os.path.join(rd, name)
        if not os.path.isfile(fp) or name.startswith("_"):
            continue
        if not name.lower().endswith((".md", ".txt", ".json")):
            continue
        items.append({"name": name, "size": os.path.getsize(fp),
                      "mtime": _fmt_time(os.path.getmtime(fp)),
                      "text": open(fp, encoding="utf-8", errors="replace").read()[:40000]})
    return {"dir": rd, "items": items}


def codelib_payload() -> dict:
    """反拆出的视觉动效/版式代码库：library/ + design/tokens.json。"""
    lib = os.path.join(ROOT, "library")
    os.makedirs(lib, exist_ok=True)
    items = []
    for name in sorted(os.listdir(lib)):
        fp = os.path.join(lib, name)
        if name.startswith("_") or not os.path.isfile(fp):
            continue
        e = os.path.splitext(name)[1].lower()
        if e not in (".js", ".json", ".md", ".css", ".py"):
            continue
        items.append({"name": name, "size": os.path.getsize(fp), "ext": e,
                      "text": open(fp, encoding="utf-8", errors="replace").read()[:40000]})
    core = []
    fp = os.path.join(ROOT, "design", "tokens.json")
    if os.path.exists(fp):
        core.append({"name": "design/tokens.json", "label": "设计变量表（改这里等于改所有片子）",
                     "text": open(fp, encoding="utf-8", errors="replace").read()[:40000]})
    return {"dir": lib, "items": items, "core": core}


TPL_ROOT = os.path.join(ROOT, "library_templates")


def templates_payload() -> dict:
    """基础风格模板库：GitHub 下来的真实开源模板，给 AI 抄现成组件用。

    只列清单 + 每个模板里实际存在的源码文件，不假装有预览图（这些模板
    是源码，不是成品片，没有缩略图可言）。
    """
    tf = os.path.join(HERE, "data", "templates.json")
    d = _read_json(tf, {}) or {}
    items = []
    for it in (d.get("items") or []):
        x = dict(it)
        # 目录真实存在才算「已就位」，避免清单写了但盘上没有
        rel = x.get("dir") or ""
        fp = os.path.join(TPL_ROOT, rel) if rel else ""
        x["present"] = bool(rel) and os.path.isdir(fp)
        files = []
        if x["present"]:
            for dirpath, _, fns in os.walk(fp):
                if "node_modules" in dirpath:
                    continue
                for fn in fns:
                    if fn.endswith((".tsx", ".ts", ".jsx", ".js", ".py", ".css", ".json")):
                        rp = os.path.relpath(os.path.join(dirpath, fn), TPL_ROOT).replace("\\", "/")
                        files.append({"rel": rp,
                                      "size": os.path.getsize(os.path.join(dirpath, fn))})
                if len(files) > 400:
                    break
        x["files"] = sorted(files, key=lambda z: -z["size"])[:60]
        x["file_count"] = len(files)
        items.append(x)
    return {"items": items, "root": TPL_ROOT,
            "scanned": d.get("_scanned", ""),
            "families": sorted({i.get("family", "") for i in items if i.get("family")})}


def read_template_file(rel: str) -> dict:
    """读模板里的单个源文件。只允许 library_templates 下的源码扩展名。

    注意这是**模块级函数**，返回 dict 或 {"error":..., "code":...}，
    由 handler 自己转成响应。之前写成 self._template_file 的方法调用，
    但函数在模块级 → AttributeError → 连接被直接断开，前端只看到空响应。
    """
    if not rel or ".." in rel:
        return {"error": "路径不合法", "code": 400}
    fp = os.path.join(TPL_ROOT, rel)
    real = os.path.realpath(fp)
    if not real.startswith(os.path.realpath(TPL_ROOT)):
        return {"error": "越界", "code": 403}
    if not os.path.isfile(real):
        return {"error": "文件不存在", "code": 404}
    if os.path.splitext(real)[1].lower() not in (
            ".tsx", ".ts", ".jsx", ".js", ".py", ".css", ".json", ".md"):
        return {"error": "这个类型不允许读", "code": 403}
    txt = open(real, encoding="utf-8", errors="replace").read()
    return {"rel": rel, "text": txt[:40000], "size": os.path.getsize(real),
            "truncated": len(txt) > 40000}


def _channels_payload() -> dict:
    """七个渠道 + 每个渠道的 key 状态。key 只回掩码，全文永不出网。"""
    try:
        import channels as CH
        return CH.payload()
    except Exception as e:
        return {"current": "", "channels": [], "error": str(e)[:120]}


def models_payload() -> dict:
    cfg = _read_json(os.path.join(ROOT, "config", "ai.json"), {}) or {}
    try:
        from ai import llm as L
        stages = L.stage_table()
        for st in stages:
            v = (cfg.get("stages") or {}).get(st["stage"], {})
            st["online"] = v.get("online", True)
            st["temperature"] = v.get("temperature")
            # vision 读配置里的标记（vision=true = 这个环节会吃图）
            need_vis = bool(v.get("vision")) or st["stage"] in ("dispatch", "reverse")
            st["vision"] = "多模态" if need_vis else "文本"
            st["need_vision"] = need_vis
            # 致命风险提示：吃图的环节配了没有视觉能力的模型 → 界面必须标红
            from ai.llm import check_vision
            st["vision_error"] = check_vision(st["stage"], st.get("model") or "")
    except Exception:
        stages = [{"stage": k, "label": v.get("label", k), "model": v.get("model"),
                   "why": v.get("why", ""), "alt": v.get("alt", []),
                   "online": v.get("online", True), "temperature": v.get("temperature"),
                   "vision": "多模态" if k in ("dispatch", "reverse") else "文本"}
                  for k, v in (cfg.get("stages") or {}).items()]
    ref = cfg.get("key_ref") or ""
    # 渠道化之后，key 状态按「当前渠道」判，而不是按老的单一 ark.key
    ch_id = ""
    try:
        import channels as CH
        ch_id = CH.current_id(cfg)
        ref = "channel:" + ch_id
    except Exception:
        pass
    kst = {"ref": ref, "ok": False, "hint": "", "channel": ch_id}
    try:
        from ai import llm as L
        L._key_of(ref)
        kst["ok"] = True
    except Exception as e:
        kst["hint"] = str(e)[:160]
    return {
        "endpoint": cfg.get("endpoint", ""),
        "channel": ch_id,
        "timeout": cfg.get("timeout", 300),
        "stages": stages,
        "presets": cfg.get("presets", {}),
        "available": cfg.get("available_models", []),
        "key": kst,
    }


def analytics_payload() -> dict:
    """数据复盘：只用真数据。没有就说没有，不编趋势、不估数。"""
    tasks = S.get_tasks()
    usage = []
    uf = os.path.join(S.DATA, "usage.jsonl")
    if os.path.exists(uf):
        for line in open(uf, encoding="utf-8", errors="replace"):
            line = line.strip()
            if not line:
                continue
            try:
                usage.append(json.loads(line))
            except Exception:
                pass
    totals = {"tasks": len(tasks), "rendered": 0, "seconds": 0.0, "segs": 0,
              "prompt_tokens": 0, "completion_tokens": 0, "runs": len(usage)}
    per_task = []
    for t in tasks:
        cut = _read_json(os.path.join(t["path"], "cut.json"), {}) or {}
        item = {"id": t["id"], "name": t["name"], "status": t["status"],
                "total": cut.get("total", 0), "segs": len(cut.get("segments", [])),
                "updated": t.get("updated", ""), "runs": 0, "tokens": 0,
                "created": t.get("created", "")}
        if cut:
            totals["rendered"] += 1
            totals["seconds"] += float(cut.get("total") or 0)
            totals["segs"] += item["segs"]
        per_task.append(item)
    for u in usage:
        totals["prompt_tokens"] += int(u.get("prompt", 0))
        totals["completion_tokens"] += int(u.get("completion", 0))
        for it in per_task:
            if it["id"] == u.get("task"):
                it["runs"] += 1
                it["tokens"] += int(u.get("prompt", 0)) + int(u.get("completion", 0))
                break
    return {"totals": totals, "tasks": per_task,
            "usage": usage[-200:], "has_usage": bool(usage)}


def _lib_size() -> dict:
    """库规模 —— 三个数字，回答「Agent 现在有多少本钱」。

    🔴 2026-11-27 13:27 他批评「修头不修联通」后统一口径：三个数全部
    与真实消费端同源——
    - parts = 正式零件 + 活跃试验件（未弃用）——与零件库 UI/渲染管线同口径；
      弃用的不算本钱。
    - rules = script_lib.json 条数（=融合簇+蒸馏规则，写稿真正消费的库）；
      旧口径数 rules/ 目录文件数，含已归档的单视频拆解件，纯属假数据。
    - forms = 学来的版式（投喂对标后由 ai/form.py 读出来的 form_*.json）。
      0 的时候 neutral_only=True，界面就该老实说「只会画中性占位」。
    """
    out = {"parts": 0, "forms": 0, "rules": 0, "neutral_only": True}
    try:
        # parts = 去重后的可渲染零件数：正式库本体 + 试验件（trial/official），
        # 规格卡被试验件替身接管展示的不重复计（2026-11-27 14:05 修双计：
        # 旧口径 85 正式 + 85 试验 = 170，实际替身与本体同组件，库面板只摆 85）。
        d = _read_json(os.path.join(S.DATA, "parts.json"), {}) or {}
        _formal = list(d.get("items") or [])
        tr = _read_json(os.path.join(S.DATA, "parts_trial.json"),
                        {"items": []}) or {"items": []}
        _trials = [x for x in (tr.get("items") or [])
                   if x.get("status") in ("trial", "official")]
        _twin_ids = set()
        import re as _re
        for x in _trials:
            _m = _re.search(r"规格卡 (\S+?) 按需转换", x.get("desc") or "")
            if _m:
                _twin_ids.add(_m.group(1))
        _ids = {x["id"] for x in _formal if x["id"] not in _twin_ids}
        _ids |= {x["id"] for x in _trials}
        out["parts"] = len(_ids)
    except Exception:
        pass
    try:
        out["rules"] = len(S.get_script_lib().get("items") or [])
    except Exception:
        pass
    try:
        ld = os.path.join(ROOT, "library")
        if os.path.isdir(ld):
            out["forms"] = len([f for f in os.listdir(ld)
                                if f.startswith("form_") and f.endswith(".json")])
    except Exception:
        pass
    out["neutral_only"] = out["forms"] == 0
    return out


def _list_forms() -> list:
    """library/ 里全部版式参数（form_*.json），按文件名排序。

    2026-11-27 13:41 修孤岛：以前版式只能经「挂载的风格 → forms 字段」被读到，
    风格库清零后挂载链死了 → 40 套版式躺在库里没人消费，
    「换一个画面」永远提示「库里没有版式」。现在直接扫 library/，
    版式是独立资产，跟风格挂载解耦（风格机制 2026-11-26 已废）。
    """
    out = []
    try:
        ld = os.path.join(ROOT, "library")
        if os.path.isdir(ld):
            for fn in sorted(os.listdir(ld)):
                if not (fn.startswith("form_") and fn.endswith(".json")):
                    continue
                f = _read_json(os.path.join(ld, fn), {}) or {}
                if not f:
                    continue
                f["_file"] = fn
                f.setdefault("_style", f.get("name") or fn[5:-5])
                out.append(f)
    except Exception:
        pass
    return out


def _active_form() -> dict:
    """当前可用的版式参数（给画面台默认照着画）。

    2026-11-27 修孤岛：直接取 library/ 第一套版式，不再依赖挂载风格
    （风格库已清零、挂载机制已废——旧链路 40 套版式一套都读不到）。
    只读 library/ 内的文件，路径不合法就当没有，不抛异常把整页拖崩。
    """
    try:
        forms = _list_forms()
    except Exception:
        return {}
    for f in forms:
        f.pop("_frames", None)
        return f
    return {}


def io_payload() -> dict:
    """投入产出：每条片子花了多少 token，换回多少播放。

    ★ 只有一种情况可以出现在这里：有真实记录。
      - 投入：`data/usage.jsonl` 里每一轮对话的 token（按 task 归集）
      - 产出：`data/publish.json` 里手工登记的播放/完播（靠 publish.task 关联到任务）
    任何一边缺失的片子，单独列进 unlinked，**不摊派、不估算、不补零充数** ——
    编出来的投入产出比，比没有更糟。
    """
    uf = os.path.join(S.DATA, "usage.jsonl")
    usage = []
    if os.path.exists(uf):
        for line in open(uf, encoding="utf-8", errors="replace"):
            line = line.strip()
            if not line:
                continue
            try:
                usage.append(json.loads(line))
            except Exception:
                pass

    # ── 任务名表 + 片长（片长用来算「每分钟片子花多少 token」）──
    name_of, sec_of = {}, {}
    for t in S.get_tasks():
        name_of[t["id"]] = t.get("name") or t["id"]
        cut = _read_json(os.path.join(t.get("path") or "", "cut.json"), {}) or {}
        sec_of[t["id"]] = float(cut.get("total") or 0)

    # ── 投入：按任务归集 token ──
    films = {}

    def _film(tid):
        if tid not in films:
            films[tid] = {"task": tid, "name": name_of.get(tid) or (tid or "（无任务）"),
                          "tokens": 0, "prompt": 0, "completion": 0, "runs": 0,
                          "sec": sec_of.get(tid, 0.0), "models": [],
                          "views": 0, "likes": 0, "follows": 0,
                          "collects": 0, "comments": 0, "dms": 0,
                          "complete": None, "pub_n": 0, "published_at": ""}
        return films[tid]

    by_model = {}
    for u in usage:
        tid = u.get("task") or ""
        p, c = int(u.get("prompt") or 0), int(u.get("completion") or 0)
        f = _film(tid)
        f["prompt"] += p
        f["completion"] += c
        f["tokens"] += p + c
        f["runs"] += 1
        m = (u.get("model") or "").split(",")[0]
        if m and m not in f["models"]:
            f["models"].append(m)
        if m:
            bm = by_model.setdefault(m, {"model": m, "tokens": 0, "runs": 0})
            bm["tokens"] += p + c
            bm["runs"] += 1

    # ── 产出：发布台账按 task 关联 ──
    unlinked = []
    for it in (S.get_publish().get("items") or []):
        st = it.get("stats") or {}
        tid = it.get("task") or ""
        if not tid:
            unlinked.append({"title": it.get("title") or "（未命名）",
                             "published_at": it.get("published_at") or "",
                             "views": int(st.get("view") or 0),
                             "why": "这条台账没关联任务，算不出花了多少 token"})
            continue
        f = _film(tid)
        f["views"] += int(st.get("view") or 0)
        f["likes"] += int(st.get("like") or 0)
        f["follows"] += int(st.get("followers_delta") or st.get("follow") or 0)
        # 知识付费口播的三件核心事（用户 2026-11-24 定的口径）：
        #   内容层看播放 + 收藏，转化层看私信 + 评论。完播不做核心指标。
        f["collects"] += int(st.get("collect") or 0)
        f["comments"] += int(st.get("comment") or 0)
        f["dms"] += int(st.get("dm") or 0)
        f["pub_n"] += 1
        f["published_at"] = max(f["published_at"], it.get("published_at") or "")
        cr = st.get("complete")
        if cr is not None:
            try:
                f["complete"] = float(cr)
            except Exception:
                pass

    rows = [f for f in films.values() if f["tokens"] or f["pub_n"]]
    for f in rows:
        # 效率：每千 token 换多少播放。只在两边都有数时才算，否则 None。
        f["views_per_ktok"] = (round(f["views"] / (f["tokens"] / 1000.0), 1)
                               if f["tokens"] and f["views"] else None)
        f["tokens_per_min"] = (round(f["tokens"] / (f["sec"] / 60.0), 0)
                               if f["tokens"] and f["sec"] else None)
        f["leads"] = f["comments"] + f["dms"]
    rows.sort(key=lambda x: (-x["tokens"], -x["views"]))

    # ── 汇总：只汇总真实存在的部分 ──
    tokens = sum(f["tokens"] for f in rows)
    views = sum(f["views"] for f in rows)
    pubs = [f for f in rows if f["pub_n"]]
    # 完播（complete）仍按台账原样收着，但不参与概览的核心指标 ——
    # 用户 2026-11-24 明确：知识付费口播看完播不重要，看播放/收藏/私信/评论。
    best = max(pubs, key=lambda x: x["views"]) if pubs else None

    price = (S.get_settings() or {}).get("price_per_mtok") or None

    return {
        "totals": {
            "tokens": tokens,
            "prompt": sum(f["prompt"] for f in rows),
            "completion": sum(f["completion"] for f in rows),
            "runs": sum(f["runs"] for f in rows),
            "films": len(rows),
            "published": sum(f["pub_n"] for f in rows),
            # 台账里有、但没挂任务的记录：数不算进合计，但条数必须让人看得见，
            # 否则界面会说「一条都没登记」，跟事实相反。
            "unlinked_n": len(unlinked),
            "unlinked_views": sum(int(x.get("views") or 0) for x in unlinked),
            "views": views,
            "likes": sum(f["likes"] for f in rows),
            "follows": sum(f["follows"] for f in rows),
            "collects": sum(f["collects"] for f in rows),
            "comments": sum(f["comments"] for f in rows),
            "dms": sum(f["dms"] for f in rows),
            # 获客 = 评论 + 私信。只在这两项有登记时才算，缺就 None，不补零充数。
            "leads": (sum(f["comments"] + f["dms"] for f in rows)
                      if any(f["pub_n"] for f in rows) else None),
            "leads_per_10k": (round(sum(f["comments"] + f["dms"] for f in rows)
                                    / (views / 10000.0), 1) if views else None),
            "views_per_ktok": (round(views / (tokens / 1000.0), 1) if tokens and views else None),
            "best": ({"name": best["name"], "views": best["views"],
                      "tokens": best["tokens"]} if best else None),
        },
        "films": rows,
        "by_model": sorted(by_model.values(), key=lambda x: -x["tokens"]),
        "unlinked": unlinked,
        "price": {"configured": bool(price), "unit": price,
                  "cost": (round(tokens / 1e6 * float(price), 2) if price else None)},
        "lib": _lib_size(),
        "has_usage": bool(usage),
        "_note": "投入只统计有记录的对话轮；产出只统计手工登记的台账。空着就是真的没有，不估算。",
    }


def _default_caps() -> dict:
    """首次打开给一份字段齐全的空壳，不假装已连上。"""
    skills = []
    sk = os.path.join(os.path.expanduser("~"), ".workbuddy", "skills")
    if os.path.isdir(sk):
        for name in sorted(os.listdir(sk)):
            if name.startswith("."):        # .trash / .DS_Store 之类不是能力
                continue
            fp = os.path.join(sk, name)
            if os.path.isdir(fp):
                skills.append({"id": name, "name": name, "enabled": True,
                               "path": fp, "desc": "本机 Skill 目录",
                               "kind": "user"})
    return {
        "skills": skills, "mcps": [],
        "apis": [{"id": "ark", "name": "火山方舟 (AgentPlan)",
                  "base": "https://ark.cn-beijing.volces.com/api/plan/v3",
                  "enabled": True, "key_ref": "file:config/ark.key",
                  "desc": "工作台各环节模型的主通道"}],
        "containers": [],
    }


def caps_payload() -> dict:
    c = _read_json(S.CAP_FILE, None)
    if not isinstance(c, dict):
        c = _default_caps()
        S.write_json(S.CAP_FILE, c)
    for k in ("skills", "mcps", "apis", "containers"):
        c.setdefault(k, [])

    # skills 一律走白名单扫描，不用文件里的旧全量清单。
    # 理由：本机技能是跨项目共用的，混着小程序/UI/逆向的，那些对落剪没用。
    # 不删用户文件，只是落剪不显示、不参与流程（见 workbench/skill_gate.py）。
    try:
        import skill_gate as SG
        g = SG.scan()
        c["skills"] = g["keep"]
        c["skills_meta"] = {
            "dir": g["dir"],
            "total_on_disk": g["total"],
            "kept": len(g["keep"]),
            "excluded": g["exclude"],
            "unknown": g["unknown"],
        }
    except Exception as e:
        c["skills_meta"] = {"error": str(e)[:120]}

    # API 类也跟着渠道走：七家渠道里已存 key 的才算「可用」
    try:
        import channels as CH
        p = CH.payload()
        apis = []
        for ch in p["channels"]:
            apis.append({
                "id": ch["id"], "name": ch["name"], "base": ch["endpoint"],
                "enabled": ch["has_key"],
                "key_ref": ("channel:" + ch["id"]) if ch["has_key"] else "",
                "desc": (ch["key_page_label"] or "") +
                          (" · key 已存" if ch["has_key"] else " · 缺 key"),
                "is_current": ch["is_current"],
            })
        c["apis"] = apis
    except Exception:
        pass
    return c


def bootstrap_payload() -> dict:
    ap = assets_payload(PROJECT)
    return {
        "project": project_payload(),
        "tasks": S.get_tasks(),
        "settings": S.get_settings(),
        "models": models_payload(),
        "caps": caps_payload(),
        "oss": S.get_oss(),
        "counts": {"assets": len(ap["assets"]), "rules": len(rules_payload()["items"]),
                   "lib": len(codelib_payload()["items"]), "tasks": len(S.get_tasks())},
        "cur": os.path.basename(PROJECT or ""),
        "ports": {"this": PORT},
    }


# ═══════════════════════════ 直连动作（后台线程）═══════════════════════════

_JOBS = {}
_JOB_LOCK = threading.Lock()


def _job_log(j, line):
    with _JOB_LOCK:
        j["log"].append(line)
        if len(j["log"]) > 400:
            del j["log"][:200]


def _act_status(jid):
    j = _JOBS.get(jid)
    if not j:
        return {"error": "任务不存在"}
    with _JOB_LOCK:
        out = dict(j)
        out["log"] = j["log"][-120:]
    return out


def _guess_author(tp: str, body: dict) -> str:
    """反拆要按博主归拢，得先知道这是谁的片子。

    拿不到就返回空串 —— 空串会让登记逻辑退化成「每次单独建一张卡」，
    宁可不归拢，也不许猜错博主把别人的片子并进去。
    """
    a = (body.get("author") or "").strip()
    if a:
        return a
    try:
        meta = _read_json(os.path.join(tp, "task.json"), {}) or {}
    except Exception:
        meta = {}
    topic = meta.get("topic")
    if isinstance(topic, dict):
        for k in ("author", "creator", "blogger", "up", "博主"):
            v = str(topic.get(k) or "").strip()
            if v:
                return v
    for k in ("author", "creator", "blogger"):
        v = str(meta.get(k) or "").strip()
        if v:
            return v
    return ""


def _run_act(jid, act, body):
    """用 ai/tools.py 的 Tools 直接跑，不经过 dispatch 模型 —— 零 token 成本。"""
    j = _JOBS[jid]
    try:
        from ai.tools import Tools
        tp = need_task(body.get("task"))
        # 允许「0 任务」之后，PROJECT 可能是 None。这里必须早退并说人话，
        # 否则会一路传到 os.path.join 崩成 TypeError（用户看到的那个报错）。
        # 注意：蒸馏/反拆的产物要落盘到某个任务，所以它们**必须**先有任务。
        if not tp or not os.path.isdir(tp):
            raise RuntimeError(
                "现在没有当前任务，没地方落盘。先去「新建任务」开一个"
                "（从选题开始），再回来点这个按钮。")

        # 粗剪不进 Tools：它只跑 ffmpeg 滤镜链，不碰模型、也不需要读 cut.json。
        # 单独一支，免得为了一个 trim+concat 去构造整个 Tools 对象。
        if act == "rough":
            r = _run_rough(j, body, tp)
            _job_log(j, "完成：" + str(j.get("msg") or ""))
            return r

        # 一键成片：粗剪 → 转写 → 编排 → 抠像，一条链跑完。
        # 他明确要「这三步接成一个按钮」—— 中间不该再让他记第二步点哪。
        if act == "auto":
            r = _run_onekey(j, body, tp)
            _job_log(j, "完成：" + str(j.get("msg") or ""))
            return r

        t = Tools(tp)
        t.emit = lambda k, d: _job_log(j, f"[{k}] " + json.dumps(d, ensure_ascii=False)[:300])

        if act == "check":
            r = t.check_cut(target_sec=body.get("target_sec"),
                            expect_seg_n=body.get("expect_seg_n"))
            j["result"] = r
            # 分母用工具返回的 items（审计 P1-2）：无人像任务 4 项，
            # 写死 5 会让形态②③全过也永远 warn。
            items = r.get("items") or 5
            j["state"] = "done" if r.get("pass") == items else "warn"
            j["msg"] = f"自检 {r.get('pass')}/{items}"
        elif act == "render":
            r = t.render(t0=body.get("t0"), t1=body.get("t1"))
            j["result"] = r
            j["state"] = "done" if r.get("ok") else "fail"
            j["msg"] = r.get("error") or os.path.basename(str(r.get("path") or ""))
            if r.get("ok"):
                j["preview"] = r.get("url")
        elif act == "distill":
            # 蒸馏：转写稿 → 写作规则 → 自动登记风格
            import importlib
            dm = importlib.import_module("ai.distill")
            src = body.get("file") or ""
            if not src:
                for n in ("transcript.md", "script_input.md", "brief.md"):
                    fp = os.path.join(tp, n)
                    if os.path.exists(fp):
                        src = fp
                        break
            if not src or not os.path.exists(src):
                raise RuntimeError("任务里没有 transcript.md / script_input.md / brief.md，"
                                   "先去「素材」粘贴对标转写稿")
            text = open(src, encoding="utf-8", errors="replace").read()
            if len(text) < 200:
                raise RuntimeError(f"转写稿只有 {len(text)} 字，蒸馏没有意义")
            name = body.get("name") or (os.path.basename(src) + " 风格")
            _job_log(j, f"蒸馏中… {len(text)} 字 → 风格「{name}」")
            md = dm.distill(text, name, body.get("desc") or "")
            fp = dm.save_rule(md, name)
            st = dm.register_style(name, body.get("desc") or "", fp,
                                   "蒸馏自 " + os.path.basename(src))
            j["result"] = {"ok": True, "rule": fp, "style": st, "words": len(md)}
            j["state"] = "done"
            j["msg"] = f"蒸馏完成，规则已写入 {os.path.basename(fp)}"

        elif act == "reverse":
            # 反拆：关键帧 → 动效组件 → 自动登记风格
            import importlib
            rm = importlib.import_module("ai.reverse")
            fd = body.get("frames") or ""
            if not fd:
                for sub in ("frames", "assets/frames", "keyframes"):
                    cand = os.path.join(tp, sub)
                    if os.path.isdir(cand):
                        fd = cand
                        break
            if not fd or not os.path.isdir(fd):
                raise RuntimeError("找不到关键帧目录（frames/），先渲染出片再反拆")
            frames = rm._pick_frames(fd, int(body.get("limit") or 8))
            if not frames:
                raise RuntimeError(f"{fd} 里没有图片")
            name = body.get("name") or (os.path.basename(fd) + " 风格")
            author = _guess_author(tp, body)
            _job_log(j, f"反拆中… {len(frames)} 张帧 → 风格「{name}」"
                        + (f"（博主：{author}）" if author else ""))
            data = rm.reverse(frames, name)
            if data.get("_parse_error"):
                raise RuntimeError("模型没返回合法 JSON：" + (data.get("_raw") or "")[:200])
            md_fp, raw_fp, saved = rm.save_components(data, name, None, frames)
            # 同一博主攒够 3 条自动收进「{博主}风格模版」，不给的话每次单独一张卡
            st, merged = rm.register_style_for_author(
                name, body.get("desc") or "", md_fp, saved,
                author=author, task_id=os.path.basename(tp))
            if merged > 1:
                _job_log(j, f"已归拢：{author}「{st.get('name')}」共 "
                            f"{len(st.get('videos') or [])} 条视频")
            elif merged == 1:
                _job_log(j, f"已追加进「{st.get('name')}」")
            elif author:
                # 「还差几条」用累计数（author_n），不是本次的 1 条
                have = int(st.get("author_n") or len(st.get("videos") or []) or 0)
                _job_log(j, f"{author}已攒 {have} 条，再攒 {max(0, 3 - have)} 条"
                            f"就自动归拢（到 3 条自动合）")
            j["result"] = {"ok": True, "code": md_fp, "raw": raw_fp,
                           "components": len(data.get("components") or []),
                           "frames": len(saved), "style": st,
                           "author": author, "merged": merged}
            j["state"] = "done"
            j["msg"] = (f"反拆完成，{len(data.get('components') or [])} 个组件"
                        + (f"，已归入「{st.get('name')}」" if merged else ""))

        elif act in ("distill_link", "reverse_link"):
            # 用户在界面上点「蒸馏文案」/「反拆视频」→ 填抖音链接 → 一条龙跑完。
            # 这是 2026-11-24 用户要求的新流程：
            #   填链接 → 下载/转写/拆帧（过程可见）→ 出产物 → 用户自己命名再保存。
            # 注意：**这里不登记风格**。保存走 /api/style/save。
            from workbench import feed_ref as F
            link = (body.get("link") or "").strip()
            # 本地视频：只认任务 assets 里那个文件名，不让前端指定任意磁盘路径
            # （客户端传绝对路径 = 谁都能读整台机器，没这个必要）。
            vname = os.path.basename((body.get("video") or "").strip())
            vpath = ""
            if vname:
                cand = os.path.join(tp, "assets", vname)
                if os.path.exists(cand):
                    vpath = cand
                else:
                    raise RuntimeError("任务素材里没有这个视频：" + vname)
            if not link and not vpath:
                raise RuntimeError("先给来源：抖音分享链接，或者一个本地视频文件")
            mode = "copy" if act == "distill_link" else "visual"
            j["msg"] = ("正在拆本地视频…" if vpath else "正在采集对标视频…")
            r = F.run(link=link or None, video=vpath or None, mode=mode,
                      style_desc=body.get("desc") or "",
                      onstep=lambda m, d=None: _job_log(j, m),
                      workdir=os.path.join(tp, "_ref", time.strftime("%Y%m%d_%H%M%S")))
            if not r.get("ok"):
                raise RuntimeError(r.get("error") or "流程没有跑完，看上面的过程信息")
            j["result"] = {"ok": True, "kind": mode, "link": link, "video_in": vpath,
                           "workdir": r.get("workdir"),
                           "video": r.get("video"),
                           "copy_file": r.get("copy_file"),
                           "visual_file": r.get("visual_file"),
                           "frames": r.get("frames") or [],
                           "detail": (r.get("result") or {})}
            j["state"] = "done"
            if mode == "copy":
                c = (r.get("result") or {}).get("copy") or {}
                j["msg"] = f"蒸馏完成：规则 {c.get('chars', 0)} 字，给它起个名字就能存"
            else:
                v = (r.get("result") or {}).get("visual") or {}
                j["msg"] = (f"反拆完成：{v.get('components', 0)} 个组件，"
                            f"给它起个名字就能存")

        else:  # arrange_preview：校验 cut.json 能不能读
            cut = _read_json(os.path.join(tp, "cut.json"), {}) or {}
            segs = cut.get("segments") or []
            j["result"] = {"ok": bool(segs), "seg_n": len(segs),
                           "total": cut.get("total")}
            j["state"] = "done" if segs else "fail"
        _job_log(j, "完成：" + str(j.get("msg") or ""))
        S.log_event("info", "act:" + act, str(j.get("msg") or "完成"),
                    {"job": jid, "state": j.get("state"), "task": body.get("task")})
    except Exception as e:
        j["state"] = "fail"
        # 自己 raise 的 RuntimeError 是写给用户看的原因，直接显示原文；
        # 其它异常（KeyError/TypeError…）带类型名，方便我排查是哪崩的。
        msg = str(e) if isinstance(e, RuntimeError) else repr(e)
        j["msg"] = msg[:300]
        _job_log(j, "失败：" + msg[:300])
        S.log_event("error", "act:" + act, repr(e)[:2000],
                    {"job": jid, "task": body.get("task")})
    j["ended"] = S.now()


# ═══════════════════ 粗剪：删掉「说错重来」的那几秒 ═══════════════════
#
# 为什么要有这一层（2026-11-25 他问「是不是必须一稿过」之后）：
#   （历史口径）粗剪层只能挪切点，删不掉中间几秒（cut.json 强制连续、帧号=源帧号）。
#   而 design/cutlist.py 本来就能吃任意 in/out 拼剪定版，只是入口是手写 JSON。
#   这里把那个入口做成界面：波形 + 停顿候选 → 点掉重来段 → 出干净代理。

VIDEO_EXT = (".mp4", ".mov", ".mkv", ".m4v", ".avi")


def _is_derived(name: str) -> bool:
    """派生物不能当粗剪输入 —— 拿 cut_proxy 再粗剪一次会把已经剪过的片子再剪一遍。"""
    low = name.lower()
    return (low.startswith("cut_proxy") or low.startswith("film")
            or low.startswith("assets_bg") or low.startswith("_"))


def rough_sources(tp: str) -> list:
    """任务里能当粗剪输入的文件：任务目录根 + assets/。"""
    out = []
    for d in (tp, os.path.join(tp, "assets")):
        if not d or not os.path.isdir(d):
            continue
        try:
            names = sorted(os.listdir(d))
        except OSError:
            continue
        for f in names:
            p = os.path.join(d, f)
            if not os.path.isfile(p) or os.path.splitext(f)[1].lower() not in VIDEO_EXT:
                continue
            if _is_derived(f):
                continue
            try:
                st = os.stat(p)
            except OSError:
                continue
            out.append({"path": p, "name": f,
                        "rel": os.path.relpath(p, tp).replace("\\", "/"),
                        "size": st.st_size, "mtime": int(st.st_mtime)})
    out.sort(key=lambda x: -x["mtime"])
    return out


def rough_peaks(src: str, tp: str, n: int = 1400) -> list:
    """抽波形峰值（n 个桶，0-1）。缓存在 <task>/_rough/peaks_<key>.json。

    为什么自己算而不是 showwavespic：前端要按时间百分比画块，
    一张定宽 PNG 在缩放窗口里会对不准刻度；桶数组可以随容器重画，永远对得齐。
    """
    import array
    import hashlib
    import subprocess
    try:
        st = os.stat(src)
        key = hashlib.md5(("%s|%d|%d|%d" % (os.path.abspath(src), st.st_size,
                                            int(st.st_mtime), n)).encode()).hexdigest()[:12]
    except OSError:
        return []
    cd = os.path.join(tp, "_rough")
    os.makedirs(cd, exist_ok=True)
    cp = os.path.join(cd, "peaks_%s.json" % key)
    d = _read_json(cp) or {}
    if d.get("peaks"):
        return d["peaks"]

    r = subprocess.run(["ffmpeg", "-v", "error", "-i", src, "-vn",
                        "-ac", "1", "-ar", "8000", "-f", "s16le", "-"],
                       capture_output=True)
    raw = r.stdout or b""
    if not raw:
        return []
    a = array.array("h")
    a.frombytes(raw[:len(raw) // 2 * 2])
    step = max(1, len(a) // n)
    peaks = []
    for k in range(n):
        seg = a[k * step:(k + 1) * step]
        peaks.append(max(abs(x) for x in seg) if seg else 0)
    mx = max(peaks) or 1
    peaks = [round(min(1.0, v / mx), 3) for v in peaks]
    _write_json(cp, {"peaks": peaks, "n": n, "src": src})
    return peaks


# ═══════════════════ 标注 / 修改单 ═══════════════════
# 用户的原话：「AI 做的动效、版式、配色我不满意怎么修改？直接对话我无法准确表达哪里不对。」
# 所以这条链只解决「把说不清的不满变成一条带时间码 + 坐标 + 字段的指令」，
# 不改任何像素：怎么改由 AI 依据这份单子决定，前端只负责把话说准。

_FX_FIELDS = {"headline", "sub", "text", "kicker", "role", "form", "parts",
              "layer", "accent", "shot"}


def _clean_mark(m: dict, n: int) -> dict:
    """收一条标注。宁可变宽松也不能因为一个字段脏就整单失败 —— 那是他手点的东西。"""
    def num(v, d=0.0, lo=-10000.0, hi=10000.0):
        try:
            return max(lo, min(hi, float(v)))
        except (TypeError, ValueError):
            return d

    r = m.get("rect") or {}
    hits = []
    for h in (m.get("hits") or [])[:6]:
        if not isinstance(h, dict):
            continue
        lab = str(h.get("label") or "")[:24]
        fld = str(h.get("field") or "")[:24]
        if lab:
            hits.append({"label": lab, "field": fld if fld in _FX_FIELDS else ""})
    tags = []
    for t in (m.get("tags") or [])[:8]:
        t = str(t)[:20].strip()
        if t and t not in tags:
            tags.append(t)
    tn = m.get("tune") or {}
    return {
        "n": n + 1,
        "seg": int(num(m.get("seg"), -1, -1, 9999)),
        "t": round(num(m.get("t"), 0, 0, 100000), 3),
        "rect": {"x": round(num(r.get("x")), 1), "y": round(num(r.get("y")), 1),
                 "w": round(num(r.get("w"), 0, 0, 1920), 1),
                 "h": round(num(r.get("h"), 0, 0, 1080), 1)},
        "hits": hits,
        "tags": tags,
        "note": str(m.get("note") or "")[:500].strip(),
        "tune": {"k": round(num(tn.get("k"), 1, 0.5, 2), 3),
                 "x": round(num(tn.get("x"), 0, -1920, 1920)),
                 "y": round(num(tn.get("y"), 0, -1080, 1080))},
    }


def _tune_say(tune: dict) -> str:
    """把试穿滑杆翻译成一句人话 —— 数字对 AI 有用，人话对他有用。"""
    out = []
    k = tune.get("k") or 1
    if abs(k - 1) > 0.02:
        out.append("缩到 %.0f%%" % (k * 100) if k < 1 else "放到 %.0f%%" % (k * 100))
    if abs(tune.get("x") or 0) >= 4:
        out.append(("右移" if tune["x"] > 0 else "左移") + " %dpx" % abs(tune["x"]))
    if abs(tune.get("y") or 0) >= 4:
        out.append(("下移" if tune["y"] > 0 else "上移") + " %dpx" % abs(tune["y"]))
    return "、".join(out)


def _fix_md(task_name: str, marks: list) -> str:
    import datetime
    now = datetime.datetime.now()
    lines = [
        "# 修改单 · %s" % task_name,
        "",
        "> %s · 共 %d 条 · 坐标按 1920×1080 画面左上角算 · 录于标注层" % (
            now.strftime("%Y-%m-%d %H:%M"), len(marks)),
        "",
        "下面是用户对着画面圈出来的不满，**别自己猜他的意思，按条改**。"
        "改完只动被圈到的东西，没圈到的段不要重排。",
        "",
    ]
    for m in marks:
        seg = m.get("seg", -1)
        t = m.get("t") or 0
        tc = "%02d:%05.2f" % (int(t // 60), t % 60)
        hits = m.get("hits") or []
        head = "## %d · 第 %d 段 · %s" % (m["n"], seg + 1, tc)
        lines.append(head)
        if hits:
            lines.append("- 圈住：%s" % "、".join(
                "%s（%s）" % (h["label"], h["field"]) if h.get("field") else h["label"]
                for h in hits))
        else:
            lines.append("- 圈住：（空框，只有位置）")
        if m.get("tags"):
            lines.append("- 不满：%s" % "、".join(m["tags"]))
        say = _tune_say(m.get("tune") or {})
        if say:
            lines.append("- 试穿：%s" % say)
        lines.append("- 框：x %g, y %g, 宽 %g, 高 %g" % (
            m["rect"]["x"], m["rect"]["y"], m["rect"]["w"], m["rect"]["h"]))
        if m.get("note"):
            lines.append("- 原话：%s" % m["note"])
        lines.append("")
    lines += [
        "---",
        "",
        "## 怎么用这份单子",
        "",
        "把整份内容（或上面每一条）发给 AI，让它按条改 `cut.json` 的对应字段：",
        "`headline` 大字 / `sub` 说明小字 / `text` 字幕 / `kicker` 段标 / "
        "`role` 角色 / `form` 人像形态 / `parts` 零件 / `layer` 蒙版大字。",
        "时间轴与段边界一律不动。",
        "",
        "```json",
        json.dumps({"marks": marks}, ensure_ascii=False, indent=1),
        "```",
        "",
    ]
    return "\n".join(lines)


def _fix_policy(marks: list, segs: list) -> tuple:
    """把「同一段上的几条标注」翻译成一段照单改的话，并给出允许改动的字段白名单。

    ★ 一次只写一段：实测把整片清单 + 多条跨段要求一起给模型，指令互相打架，
      它就开始长篇推演，思考 5 万字把正文挤成空（2026-11-25 连续三次复现）。
      一段一段改，prompt 短、指代清楚，也便于某段失败时只报那一段。

    ★ 白名单是安全边界，不是提示词装饰：
      decorate 会重写它看到的每段的 role/form/headline/text/parts。
      圈了大字，这一段的 form 凭什么跟着变？所以改完逐字段还原。
      求模型别乱动靠不住，代码兜住才靠得住。
    """
    allow = set()
    items = []
    si = -1
    for m in marks:
        si = int(m.get("seg") or 0)
        for h in (m.get("hits") or []):
            f = (h.get("field") or "").strip()
            if f:
                allow.add((si, f))
            bad = "、".join(m.get("tags") or []) or "说不上来，但就是不对"
            one = "%s%s：%s" % (h.get("label") or "这块",
                               "（%s）" % f if f else "", bad)
            tn = m.get("tune") or {}
            k = float(tn.get("k") or 1)
            dx, dy = int(tn.get("x") or 0), int(tn.get("y") or 0)
            if abs(k - 1) > 0.01 or dx or dy:
                bits = []
                if abs(k - 1) > 0.01:
                    bits.append("大小 %.2f 倍" % k)
                if dx:
                    bits.append("%s %dpx" % ("右移" if dx > 0 else "左移", abs(dx)))
                if dy:
                    bits.append("%s %dpx" % ("下移" if dy > 0 else "上移", abs(dy)))
                one += ("；他拖动着试过 " + "、".join(bits) +
                        "（这是位置和比大小的参考，**不要把这句写进文字里**）")
            if (m.get("note") or "").strip():
                one += "；原话：" + m["note"].strip()[:80]
            if one not in items:
                items.append(one)
    if not items:
        return "", allow
    seg = segs[si] if 0 <= si < len(segs) else {}
    t0 = float(seg.get("cut_in") or 0)
    where = "第 %d 段" % (si + 1)
    if t0:
        where += "（%02d:%05.2f 起）" % (int(t0 // 60), t0 % 60)
    policy = (
        "这一屏（%s）他要改的是：\n- " % where + "\n- ".join(items) +
        "\n只动上面列出的字段，这一屏其余字段原样保留。"
    )
    return policy, allow


def _fix_apply(tp: str, marks: list) -> dict:
    """按修改单真改 cut.json：一次改一段，改完按白名单把没圈的东西还原。

    ★ 为什么一段一段来，而不是一次把整单丢给模型：
      实测把 6 段清单 + 多条跨段要求一起给，模型会为「哪个该改」长篇推演，
      思考四五万字、正文被 max_tokens 挤成空（2026-11-25 连续三次复现）。
      一段一次，prompt 短、指代清楚，某段失败也不连累别的段。
    """
    import copy
    from ai.tools import Tools, _read_asr_rows

    cp = os.path.join(tp, "cut.json")
    cj = _read_json(cp, {}) or {}
    segs = cj.get("segments") or []
    if not segs:
        return {"ok": False, "error": "这个任务还没有 cut.json —— 先粗剪出剪定版"}
    if not _read_asr_rows(tp):
        return {"ok": False,
                "error": "没有转写结果（_asr/segments.json）—— 改字要靠它，先跑一次一键成片"}

    by_seg = {}
    for m in marks:
        si = int(m.get("seg") or 0)
        if 0 <= si < len(segs):
            by_seg.setdefault(si, []).append(m)
    if not by_seg:
        return {"ok": False, "error": "没有一条标注落在真实存在的段上"}

    bak = cp + ".bak_" + time.strftime("%Y%m%d_%H%M%S")
    shutil.copy2(cp, bak)
    base = copy.deepcopy(segs)      # 原始快照，用来判定「有没有被模型偷偷改」

    changed, restored, errors, done, policies = [], 0, [], [], []

    def rollback(msg):
        shutil.copy2(bak, cp)
        return {"ok": False, "error": msg, "backup": os.path.basename(bak),
                "changed": changed, "restored": restored}

    for si in sorted(by_seg):
        cur = _read_json(cp, {}) or {}
        cs = cur.get("segments") or []
        if len(cs) != len(base):
            return rollback("模型把段数改了（%d → %d），已回滚。改字不该动刀口"
                            % (len(base), len(cs)))
        for i, s in enumerate(cs):
            if (abs(float(s.get("cut_in", 0)) - float(base[i].get("cut_in", 0))) > 0.001 or
                    abs(float(s.get("cut_out", 0)) - float(base[i].get("cut_out", 0))) > 0.001):
                return rollback("第 %d 段的切点被改了，已回滚。时间轴不许动" % (i + 1))

        policy, allow = _fix_policy(by_seg[si], cs)
        if not policy:
            continue
        policies.append(policy)
        t = Tools(tp)
        t.think_budget = 2048
        dec = t.decorate(policy=policy, only_segs=[si])
        if not dec.get("ok"):
            errors.append("第 %d 段：%s" % (si + 1, str(dec.get("error"))[:120]))
            continue

        doc = _read_json(cp, {}) or {}
        ns = doc.get("segments") or []
        if len(ns) != len(base):
            return rollback("第 %d 段改完段数变了，已回滚" % (si + 1))
        for i, s in enumerate(ns):
            if (abs(float(s.get("cut_in", 0)) - float(base[i].get("cut_in", 0))) > 0.001 or
                    abs(float(s.get("cut_out", 0)) - float(base[i].get("cut_out", 0))) > 0.001):
                return rollback("第 %d 段改完切点变了，已回滚" % (i + 1))

        # 白名单还原：这段只放行圈到的字段，别的段一个字段都不许动
        for i, s in enumerate(ns):
            o = base[i]
            for f in _FX_FIELDS:
                if i == si and (si, f) in allow:
                    if s.get(f) != o.get(f):
                        changed.append({"seg": i + 1, "field": f,
                                        "from": o.get(f), "to": s.get(f)})
                elif s.get(f) != o.get(f):
                    restored += 1
                    if f in o:
                        s[f] = o[f]
                    else:
                        s.pop(f, None)
        _write_json(cp, doc)
        done.append(si + 1)

    if not done:
        return {"ok": False, "error": "；".join(errors) or "一段都没改成",
                "backup": os.path.basename(bak), "policy": "\n\n".join(policies)}
    S.log_event("info", "fix:apply", "%s 按单重排 %d 条 → 改 %d 处 / 还原 %d 处"
                % (os.path.basename(tp), len(marks), len(changed), restored))
    return {"ok": True, "changed": changed, "restored": restored,
            "seg_done": done, "errors": errors,
            "policy": "\n\n".join(policies), "backup": os.path.basename(bak)}


def _run_rough(j, body, tp, final=True):
    """按「删哪几处停顿」出剪定版。落回任务目录的 cut_proxy.mp4 + cut.json。

    final=False 时只干活、不改作业状态 —— 一键成片要拿这步当第一环，
    不能让它提前把作业标成 done（前端会以为整条链跑完了）。
    """
    from design import roughcut as RC
    src = body.get("src") or ""
    if not src or not os.path.exists(src):
        raise RuntimeError("找不到原始素材文件：%s" % (src or "（没给）"))

    total = RC.probe_duration(src)
    _job_log(j, "源 %s · %.2fs" % (os.path.basename(src), total))

    keep = (body.get("keep") or "").strip()
    pad = float(body.get("pad") or 0.12)
    if keep:
        keeps = RC.parse_ranges(keep)
        _job_log(j, "按手划区间保留 %d 段" % len(keeps))
    else:
        ids = [int(x) for x in (body.get("drop") or [])]
        if not ids:
            raise RuntimeError("没有选中任何要删的停顿 —— 先点掉波形上标红的那几段")
        pauses = RC.scan_pauses(src)
        chosen = [p for p in pauses if p["i"] in set(ids)]
        if not chosen:
            raise RuntimeError("选的停顿序号在这条素材里不存在（重新扫描一次）")
        keeps = RC._complement(total, chosen, pad=pad)
        _job_log(j, "删掉 %d 处停顿 / 共 %.2fs"
                 % (len(chosen), sum(p["dur"] for p in chosen)))

    tmp = os.path.join(tp, "_rough", "build")
    r = RC.build(src, keeps, tmp)
    _job_log(j, "剪定版 %.2fs（实测 %.2fs，漂移 %+.3fs）"
             % (r["total"], r["real_duration"], r["drift"]))

    # 落回任务目录：下游（摄取/编排/渲染）只认 cut_proxy.mp4 与 cut.json 这两个名字。
    # 有旧的就先备份 —— 粗剪是可以重跑的，但重跑不该抹掉上一次编排的成果。
    for name in ("cut_proxy.mp4", "cut.json"):
        s0, d0 = os.path.join(tmp, name), os.path.join(tp, name)
        if not os.path.exists(s0):
            raise RuntimeError("剪定版没生成出 %s，粗剪失败" % name)
        if os.path.exists(d0):
            shutil.move(d0, d0 + ".bak_" + time.strftime("%Y%m%d_%H%M%S"))
        shutil.move(s0, d0)

    cj = _read_json(os.path.join(tp, "cut.json"), {}) or {}
    cj["rough"] = {"src": src, "src_dur": round(total, 3),
                   "removed": round(total - float(cj.get("total") or 0), 3)}
    _write_json(os.path.join(tp, "cut.json"), cj)

    j["result"] = {"total": cj.get("total"), "segments": len(cj.get("segments") or []),
                   "removed": cj["rough"]["removed"]}
    if final:
        j["state"] = "done"
        j["msg"] = "剪定版 %.2fs（原 %.2fs，删掉 %.2fs）→ 下一步：摄取/编排" % (
            float(cj.get("total") or 0), total, cj["rough"]["removed"])
    S.log_event("info", "rough:build", "%s %.2fs → %.2fs"
                % (os.path.basename(tp), total, float(cj.get("total") or 0)))
    return j["result"]


def _run_asr(j, tp, src):
    """跑 design/asr 转写，产物落 _asr/segments.json，返回该路径。

    为什么必须开子进程：faster-whisper 是纯 CPU 重活（10 分钟片 2–4 分钟），
    在主进程里跑会把整个服务卡死 —— 前端连作业状态都轮询不到，看起来像死机。
    """
    out_dir = os.path.join(tp, "_asr")
    os.makedirs(out_dir, exist_ok=True)
    out = os.path.join(out_dir, "segments.json")
    # 剪定版没变过就复用上次的转写：一键成片重跑时不该再等几分钟 ASR
    if os.path.exists(out) and os.path.getmtime(out) >= os.path.getmtime(src):
        rows = (_read_json(out, {}) or {}).get("segments") or []
        _job_log(j, "复用已有转写（%d 句，剪定版没变过）" % len(rows))
        return out
    _job_log(j, "转写中（CPU 跑 whisper，10 分钟片大约 2–4 分钟，别关页面）…")
    cmd = [sys.executable, "-m", "design.asr", src, "-o", out]
    p = subprocess.Popen(cmd, cwd=ROOT, stdout=subprocess.PIPE,
                         stderr=subprocess.STDOUT, text=True,
                         encoding="utf-8", errors="replace", bufsize=1)
    tail = []
    for line in p.stdout:
        line = (line or "").rstrip()
        if not line:
            continue
        tail = (tail + [line])[-6:]
        _job_log(j, "转写 " + line[:160])
    rc = p.wait()
    if rc != 0 or not os.path.exists(out):
        raise RuntimeError("转写失败（退出码 %d）：%s"
                           % (rc, tail[-1] if tail else "没有任何输出"))
    return out


def _run_onekey(j, body, tp):
    """一键：粗剪 → 转写 → 编排（补字幕/版式）→ 抠像。

    ★ 执行顺序和他口述的（粗剪→摄取→编排）不一样，这是有意的：
      抠像是整条链最慢的一步，而且只有渲染才需要 matte。放最后，
      前面任何一步出问题都还留着一份能看、能改的 cut.json；
      要是放中间，吭哧抠像五分钟失败，前面全白等。
      界面上的步骤条按真实执行顺序写，不糊弄。

    ★ 编排走 Tools.decorate 而不是 arrange：
      时间轴已经被真实语音停顿定死了，只差字幕和版式。让模型重排
      等于把对齐好的口型再猜一遍（arrange 的 edit 模式栽过这个）。
    """
    from ai.tools import Tools, resplit_by_sentences
    src = (body.get("src") or "").strip()
    drop = [int(x) for x in (body.get("drop") or [])]
    keep = (body.get("keep") or "").strip()
    policy = (body.get("policy") or "").strip()
    proxy = os.path.join(tp, "cut_proxy.mp4")

    # ① 粗剪：点了停顿才重跑，没点就沿用已有剪定版（重跑会覆盖之前的编排）
    if drop or keep:
        if not src or not os.path.exists(src):
            raise RuntimeError("找不到原始素材文件：%s" % (src or "（没给）"))
        _job_log(j, "① 粗剪：删 %d 处停顿" % len(drop) if drop else "① 粗剪：按手划区间")
        _run_rough(j, body, tp, final=False)
        cj0 = _read_json(os.path.join(tp, "cut.json"), {}) or {}
        _job_log(j, "① 剪定版 %.2fs / %d 段"
                 % (float(cj0.get("total") or 0), len(cj0.get("segments") or [])))
    elif os.path.exists(proxy):
        _job_log(j, "① 沿用已有剪定版（要在波形上点停顿再点按钮才会重剪）")
    elif src and os.path.exists(src):
        # 这条素材没点任何停顿（可能一稿过、也可能没长停顿可删）：
        # 直接按整条出剪定版 —— 一键成片不该因为「没什么可删」就罢工。
        from design import roughcut as RC
        dur = RC.probe_duration(src)
        _job_log(j, "① 没点停顿，按整条 %.2fs 出剪定版" % dur)
        body2 = dict(body)
        body2["keep"] = "0-%.3f" % dur
        _run_rough(j, body2, tp, final=False)
    else:
        raise RuntimeError("还没有剪定版：先在波形上点掉要删的停顿，再点这个按钮")

    # ② 转写：整条成片喂 ASR。cut_in/cut_out 和转写时间轴是同一条，可直接对齐。
    asr = _run_asr(j, tp, proxy)
    rows = (_read_json(asr, {}) or {}).get("segments") or []
    if not rows:
        raise RuntimeError("转写结果是空的 —— 这条素材可能没人声（或音量太低）")
    _job_log(j, "② 转写完成：%d 句" % len(rows))

    # ②.5 长段重切：没点停顿的素材整条落成一段，10 分钟的字幕糊在一屏没法看。
    #      刀口只落在 ASR 句末 —— 切在字中间会把口播截断。
    cj1 = _read_json(os.path.join(tp, "cut.json"), {}) or {}
    n_new, n_old = resplit_by_sentences(cj1, rows)
    if n_new != n_old:
        p1 = os.path.join(tp, "cut.json")
        if os.path.exists(p1):
            shutil.copy2(p1, p1 + ".bak_" + time.strftime("%Y%m%d_%H%M%S"))
        _write_json(p1, cj1)
        _job_log(j, "② 按句末重切：%d 段 → %d 段（原来的段太长，一屏塞不下字幕）"
                 % (n_old, n_new))

    # ③ 编排：只填字幕和版式，时间轴一个字不动
    t = Tools(tp)
    t.emit = lambda k, d: _job_log(
        j, "[%s] " % k + json.dumps(d, ensure_ascii=False)[:300])
    _job_log(j, "③ 编排：给每段配字幕/版式/大字（模型不许改时间轴）")
    dec = t.decorate(policy=policy)
    default_layout = False
    if not dec.get("ok"):
        _job_log(j, "③ 编排没成：" + str(dec.get("error")))
        _job_log(j, "③ 退一步：不调模型，按转写文字出片（版式用默认交替，不是 AI 编的）")
        dec = t.fill_text_only()
        default_layout = bool(dec.get("ok"))
        if dec.get("ok"):
            _job_log(j, "③ 已按转写填好 %d 段字幕（默认版式，能渲能改）"
                     % (dec.get("filled") or 0))
        else:
            _job_log(j, "③ 兜底也没成：" + str(dec.get("error")))
    else:
        _job_log(j, "③ 编排完成：%d 段，%d 段有字幕"
                 % (dec.get("seg_n") or 0, dec.get("filled") or 0))

    # ④ 抠像：最慢，最后做；失败只降级成 warn，不影响已经排好的时间轴
    _job_log(j, "④ 抠像开始（最慢的一步，失败也不影响时间轴）")
    ing = t.ingest()
    if not ing.get("ok"):
        _job_log(j, "④ 抠像没成：" + str(ing.get("error")))
    else:
        _job_log(j, "④ 抠像完成（matte=%s / track=%s）"
                 % ("有" if ing.get("matte_ok") else "无",
                    "有" if ing.get("track_ok") else "无"))

    cj = _read_json(os.path.join(tp, "cut.json"), {}) or {}
    segs = cj.get("segments") or []
    n_fill = (dec.get("filled") or 0) if dec.get("ok") else 0
    ok_all = bool(dec.get("ok")) and bool(ing.get("ok"))
    j["result"] = {
        "total": cj.get("total"),
        "segments": len(segs),
        "removed": (cj.get("rough") or {}).get("removed"),
        "asr": len(rows),
        "decorated": n_fill,
        "default_layout": default_layout,
        "matte": bool(ing.get("ok")),
    }
    j["state"] = "done" if ok_all else "warn"
    sub = "字幕 %d 段" % n_fill
    if default_layout:
        sub += "（默认版式，模型没跑起来）"
    j["msg"] = ("一键成片好了：%.1fs / %d 段，%s，抠像%s"
                % (float(cj.get("total") or 0), len(segs), sub,
                   "完成" if ing.get("ok") else "没成（其余可用）"))
    S.log_event("info" if ok_all else "warn", "onekey",
                "%s %.1fs / %d 段" % (os.path.basename(tp),
                                      float(cj.get("total") or 0), len(segs)))
    return j["result"]


# ═══════════════════════════ HTTP ═══════════════════════════

class Handler(BaseHTTPRequestHandler):

    def handle(self):
        # 客户端断开是正常事件，不吞掉会打穿线程
        try:
            super().handle()
        except (ConnectionAbortedError, ConnectionResetError, BrokenPipeError):
            pass
    protocol_version = "HTTP/1.1"

    def log_message(self, fmt, *args):
        pass

    # ── 响应 ──
    def _send(self, code: int, body: bytes, ctype: str, extra: dict = None):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)

    def _json(self, obj, code=200):
        self._send(code, json.dumps(obj, ensure_ascii=False).encode("utf-8"),
                   "application/json; charset=utf-8")

    def _err(self, code, msg):
        self._json({"error": msg}, code)

    def _files(self, path: str):
        if not os.path.isfile(path):
            return self._err(404, "not found: " + os.path.basename(path))
        ext = os.path.splitext(path)[1].lower()
        ctype = MIME.get(ext) or mimetypes.guess_type(path)[0] or "application/octet-stream"
        size = os.path.getsize(path)

        rng = self.headers.get("Range")
        if rng and ext in (".mp4", ".webm", ".mp3", ".m4a", ".wav") and rng.startswith("bytes="):
            try:
                a, _, b = rng[6:].partition("-")
                start = int(a or 0)
                end = int(b) if b else size - 1
            except ValueError:
                return self._err(400, "bad range")
            start = max(0, min(start, size - 1))
            end = max(start, min(end, size - 1))
            with open(path, "rb") as f:
                f.seek(start)
                chunk = f.read(end - start + 1)
            self.send_response(206)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(chunk)))
            self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
            self.send_header("Accept-Ranges", "bytes")
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(chunk)
            return

        with open(path, "rb") as f:
            body = f.read()
        self._send(200, body, ctype, {"Accept-Ranges": "bytes"})

    def _safe(self, base, rel):
        """realpath 校验，不允许 .. 逃出 base。"""
        if not base:
            return None
        base = os.path.realpath(base)
        target = os.path.realpath(os.path.join(base, rel or ""))
        if target == base or target.startswith(base + os.sep):
            return target
        return None

    # ═══════════════ GET ═══════════════
    def do_GET(self):
        # ★ 全局异常兜底：任何 handler 崩了，都要返回一条 JSON 错误，
        #   绝不能让它冒到 BaseHTTPRequestHandler 那里 —— 那会直接断开连接，
        #   前端只看到 ERR_EMPTY_RESPONSE，跟「接口不存在」表现一样，极难排查。
        try:
            return self._do_get_inner()
        except Exception as e:
            import traceback
            S.log_event("error", "api:get", f"{self.path} → {type(e).__name__}: {e}")
            try:
                return self._json({"ok": False, "error": f"{type(e).__name__}: {e}",
                                   "path": self.path}, 500)
            except Exception:
                traceback.print_exc()

    def _do_get_inner(self):
        u = urlparse(self.path)
        p = unquote(u.path)
        q = parse_qs(u.query)
        tid = (q.get("task") or [None])[0]

        if p in ("/", "/index.html"):
            return self._files(os.path.join(WEB, "index.html"))
        # 粗剪台/精剪台/剪映导出全部停建下线（2026-11-29 停建 UI；2026-12-01
        # 他拍板剪映草稿导出也砍——导出=保真度降级，引擎归档 _archive）
        if p in ("/editor", "/editor.html", "/rough", "/rough.html"):
            return self._json({"ok": False, "deprecated": True,
                               "msg": "粗剪台/精剪台已停建：要改什么直接在对话里说，"
                                      "总调度改完重新渲染（唯一修正路径）"})

        if p == "/api/health":
            return self._json({"ok": True, "project": PROJECT, "port": PORT})
        if p == "/api/bootstrap":
            return self._json(bootstrap_payload())
        if p == "/api/project":
            # 读取类接口：没任务返回空状态，不抛错（否则连接被直接断，前端看到空响应）
            tp = _task_dir(tid) or PROJECT
            if not tp or not os.path.isdir(tp):
                return self._json(project_payload(None))
            return self._json(project_payload(tp))
        if p == "/api/models":
            return self._json(models_payload())
        # 版式全量清单（画面台「换一个画面」的候选池；2026-11-27 修孤岛后真有数据）
        if p == "/api/forms":
            forms = []
            for f in _list_forms():
                f.pop("_frames", None)
                forms.append({"name": f.get("name") or f.get("_style"),
                              "file": f.get("_file"),
                              "style": f.get("_style"),
                              "palette": f.get("palette") or {},
                              "full": f})
            return self._json({"ok": True, "items": forms})
        if p == "/api/channels":
            return self._json(_channels_payload())
        if p == "/api/tts/state":
            return self._tts_state()
        # 这一期属于哪种形态 + 音轨从哪来（界面头部那个标签用它）
        if p == "/api/task/kind":
            from ai import track as TR
            tp = _task_dir((parse_qs(u.query).get("task") or [""])[0]) or PROJECT
            if not tp:
                return self._json({"kind": "none", "label": "没有任务",
                                   "why": "先去新建任务", "has_person": False})
            voice_path, why, kind = TR.resolve(tp)
            if kind == "tts":
                # 形态③ 分两态：还没配音 / 配音已就绪。用户得知道现在该点哪个按钮
                label = "③ 只有文案·配音已就绪" if voice_path else "③ 只有文案·待配音"
            else:
                label = {"person": "① 真人出镜", "audio": "② 只有音频",
                         "none": "未定"}.get(kind, kind)
            return self._json({"kind": kind, "label": label, "why": why,
                               "has_person": TR.has_person(tp),
                               "audio": os.path.basename(voice_path) if voice_path else ""})
        # 粗剪一次给全：波形 + 停顿候选 + 可选源。前端不再来回问三趟。
        if p == "/api/rough":
            tp = _task_dir(tid) or PROJECT
            if not tp or not os.path.isdir(tp):
                return self._json({"ok": True, "src": "", "sources": [],
                                   "why": "现在没有任务，先新建一个再粗剪"})
            cands = rough_sources(tp)
            src = (q.get("src") or [""])[0] or ""
            if not src:
                # 没有指定就用最近放进来的那一条，别让人先选再点扫描
                src = cands[0]["path"] if cands else ""
            if not src or not os.path.exists(src):
                return self._json({"ok": True, "src": "", "sources": cands,
                                   "why": "这个任务里还没有原始素材，先把拍好的视频放进来"})
            from design import roughcut as RC
            dur = RC.probe_duration(src)
            audio = RC.has_audio(src)
            pauses = RC.scan_pauses(src) if audio else []
            peaks = rough_peaks(src, tp)
            cj = _read_json(os.path.join(tp, "cut.json"), {}) or {}
            return self._json({"ok": True, "src": src, "name": os.path.basename(src),
                               "dur": round(dur, 3), "pauses": pauses, "peaks": peaks,
                               "hasAudio": audio, "sources": cands,
                               "cutTotal": cj.get("total", 0),
                               "task": os.path.basename(tp)})
        if p == "/api/tasks":
            return self._json({"tasks": S.get_tasks(), "settings": S.get_settings()})
        # 标注层：把上次存的待改单捞回来（关窗重开不能丢，丢了等于白点）
        if p == "/api/fix":
            tp = _task_dir(tid) or PROJECT
            if not tp or not os.path.isdir(tp):
                return self._json({"ok": True, "marks": [], "why": "没有任务"})
            fx = _read_json(os.path.join(tp, "fix.json"), {}) or {}
            return self._json({"ok": True,
                               "marks": fx.get("marks") or [],
                               "report": fx.get("report") or "",
                               "task": os.path.basename(tp)})
        # 对话记忆回放：关窗重开后把之前聊过的话重新铺到对话框里。
        # 这是 S1 的界面那一半 —— 后端已落盘 _tasks/<id>/chat.jsonl，不读出来等于白存。
        # 2026-11-26：assistant 改为说话即落盘（一条轮次可能落多行），
        # 回放时把连续 assistant 行合并成一条，避免进度话刷屏。
        if p == "/api/chat/history":
            tp = _task_dir((parse_qs(u.query).get("task") or [""])[0]) or PROJECT
            if not tp:
                return self._json({"msgs": []})
            # 2026-11-27 他拍板：对话按面板 100% 隔离——work 只回任务工作台的记录，
            # 功能面板只回各自的，别的面板（包括 work）的一条都不给。
            panel = (parse_qs(u.query).get("panel") or ["work"])[0].strip() or "work"
            fp = os.path.join(tp, "chat.jsonl")
            raw = []
            if os.path.exists(fp):
                try:
                    with open(fp, encoding="utf-8") as f:
                        for line in f:
                            line = line.strip()
                            if not line:
                                continue
                            try:
                                r = json.loads(line)
                            except Exception:
                                continue
                            if (r.get("panel") or "work") != panel:
                                continue
                            if r.get("role") in ("user", "assistant") and (r.get("text") or r.get("images")):
                                raw.append({"role": r["role"], "text": r["text"] or "（图片）",
                                            "at": r.get("at") or "",
                                            "images": r.get("images") or []})
                except Exception:
                    raw = []
            # 连续 assistant 合并（user 原样保留）
            msgs = []
            for m in raw:
                if m["role"] == "assistant" and msgs and msgs[-1]["role"] == "assistant":
                    msgs[-1]["text"] = (msgs[-1]["text"] + "\n" + m["text"]).strip()
                    for img in m.get("images") or []:
                        if img not in msgs[-1]["images"]:
                            msgs[-1]["images"].append(img)
                else:
                    msgs.append(m)
            return self._json({"msgs": msgs[-40:]})

        # ── 成片确认卡 GET 口（2026-11-26 P1）：本支片用了哪些试验件 ──
        if p == "/api/trial/shot":
            from workbench import trial_parts as TP
            tp = _task_dir(tid)
            segs = []
            if tp:
                try:
                    cut = json.load(open(os.path.join(tp, "cut.json"), encoding="utf-8"))
                    for i, s in enumerate(cut.get("segments") or []):
                        tr = [x for x in (s.get("parts") or []) if str(x).startswith("trial_")]
                        if tr:
                            segs.append({"idx": i, "role": s.get("role") or "", "parts": tr})
                except Exception:
                    pass
            reg = {x["id"]: x for x in TP.items()}
            used = sorted({x for sg in segs for x in sg["parts"]})
            items = []
            for pid in used:
                it = reg.get(pid) or {}
                items.append({"id": pid, "name": it.get("name") or pid,
                              "desc": it.get("desc") or "", "kind": it.get("kind") or "",
                              "status": it.get("status") or "trial",
                              "source": it.get("source") or "", "created": it.get("created") or ""})
            # ── S12（2026-12-01）：本片编排表引用的 trial 配方卡一并给确认卡 ──
            #    choreography.json 镜头[].配方 记的是卡名；status=trial 的列出
            #    （formal 卡不用确认——已是货架资产）。
            cards = []
            try:
                ch_path = os.path.join(tp, "choreography.json") if tp else ""
                if ch_path and os.path.isfile(ch_path):
                    ch = json.load(open(ch_path, encoding="utf-8"))
                    names = []
                    for sh in (ch.get("镜头") or []):
                        f = sh.get("配方")
                        if isinstance(f, str) and f.strip():
                            names.append(f.strip())
                        elif isinstance(f, list):
                            names += [str(x).strip() for x in f if str(x).strip()]
                    from ai import recipes as RP
                    idx = {c["id"]: c for c in RP.load_index().get("cards", [])}
                    seen = set()
                    for nm in names:
                        if nm in seen or nm not in idx:
                            continue
                        seen.add(nm)
                        c = idx[nm]
                        if c.get("status") == "trial":
                            cards.append({"id": c["id"], "category": c["category"],
                                          "one_liner": c.get("one_liner", ""),
                                          "file": c.get("file", "")})
            except Exception:
                pass
            return self._json({"ok": True, "task": tid or "", "segments": segs,
                               "items": items, "cards": cards})

        # ── 分镜看板（2026-11-27 P2）：分镜设计稿的读 + 拍板 ──
        if p == "/api/storyboard":
            tp = _task_dir(tid)
            doc = None
            if tp:
                from ai import storyboard as SB
                doc = SB.load(tp)
                if doc:
                    mtime = os.path.getmtime(SB.path_for(tp))
                    # S6（2026-11-30）：编排表在场就一并给看板——
                    # 逐镜卡的「编排明细」吃 choreography.json 真身，
                    # 看板展示的永远是真值文件，不另存副本。
                    choreo = None
                    ch_path = os.path.join(tp, "choreography.json")
                    if os.path.isfile(ch_path):
                        try:
                            choreo = json.load(open(ch_path, encoding="utf-8"))
                        except Exception:
                            choreo = None
                    return self._json({"ok": True, "task": tid or "",
                                       "storyboard": doc, "mtime": int(mtime),
                                       "choreo": choreo})
            return self._json({"ok": True, "task": tid or "",
                               "storyboard": doc, "mtime": 0})

        # ── 分镜 PNG 示意图（2026-11-27 他要求：分镜要出示意图）──
        #    GET /api/storyboard/thumb?task=..&i=N → 现场渲染（有缓存）返回 png
        if p == "/api/storyboard/thumb":
            tp = _task_dir(tid)
            if not tp:
                return self._err(404, "no task")
            try:
                si = int((parse_qs(u.query).get("i") or ["0"])[0])
            except ValueError:
                si = 0
            qs = parse_qs(u.query)
            _bg = (qs.get("bg") or [""])[0].strip()
            _ac = (qs.get("accent") or [""])[0].strip()
            try:
                from ai import storyboard as SB
                fp = SB.ensure_thumb(tp, si, bg=_bg, accent=_ac)
            except Exception as e:
                return self._err(500, "thumb: " + repr(e)[:160])
            return self._files(fp)

        # ── 风格沉淀提议（2026-11-26 P2 闸门2）：从本片 cut.json 提炼参数化提议 ──
        #     全是参数（节奏数字/零件清单/形态统计），不带形容词（闸门3 的素材面）。
        if p == "/api/shot/proposal":
            tp = _task_dir(tid)
            if not tp:
                return self._json({"ok": False, "error": "找不到任务目录"})
            try:
                cut = json.load(open(os.path.join(tp, "cut.json"), encoding="utf-8"))
            except Exception as e:
                return self._json({"ok": False, "error": "cut.json 读不到：%r" % e})
            segs = cut.get("segments") or []
            rhythm, roles, style_refs, parts_all = [], [], [], []
            forms = {"headline": 0, "bubbles": 0, "plain_text": 0}
            for s in segs:
                ps = s.get("parts") or []
                rhythm.append(len(ps))
                parts_all.extend(ps)
                roles.append(s.get("role") or "")
                st = s.get("style")
                if st and st not in style_refs:
                    style_refs.append(st)
                if s.get("headline"):
                    forms["headline"] += 1
                if s.get("bubbles"):
                    forms["bubbles"] += 1
                if s.get("text"):
                    forms["plain_text"] += 1
            distinct = sorted(set(parts_all))
            proposal = {"params": {
                            "segments": len(segs),
                            "rhythm_per_segment": rhythm,
                            "distinct_parts": distinct,
                            "distinct_parts_n": len(distinct),
                            "roles": roles,
                            "forms": forms,
                            "style_refs": style_refs,
                            "orientation": cut.get("orientation") or "",
                        },
                        "shot": tid or os.path.basename(tp)}
            return self._json({"ok": True, "proposal": proposal})

        # ── 库健康统计（2026-11-26 P2 闸门4+5）：三数 + 冷条目 ──
        # 使用统计不另立计数器——直接扫所有任务的 cut.json（唯一真值是成片本身）。
        if p == "/api/usage/stats":
            usage = {}                                     # pid → {"shots":[...], "count":n}
            try:
                tasks = S.get_tasks()
            except Exception:
                tasks = []
            scan_dirs = []
            for r in tasks:
                if os.path.isdir(r.get("path") or ""):
                    scan_dirs.append((r["id"], r["path"]))
            if PROJECT and os.path.isdir(PROJECT):
                scan_dirs.append((os.path.basename(PROJECT), PROJECT))
            seen_t = set()
            for t_id, d in scan_dirs:
                if t_id in seen_t:
                    continue
                seen_t.add(t_id)
                try:
                    cut = json.load(open(os.path.join(d, "cut.json"), encoding="utf-8"))
                except Exception:
                    continue
                ids = set()
                for s in (cut.get("segments") or []):
                    ids.update(str(x) for x in (s.get("parts") or []))
                for pid in ids:
                    uu = usage.setdefault(pid, {"shots": [], "count": 0})
                    uu["shots"].append(t_id)
                    uu["count"] += 1
            parts = (S.get_parts().get("items") or [])
            with_ev = [x for x in parts if x.get("source_shot") or x.get("confirmed_at")]
            used_parts = [x for x in parts if x.get("id") in usage]
            cold = [x["id"] for x in parts if x.get("id") not in usage]
            try:
                from workbench import trial_parts as TP
                tr = TP.items()
            except Exception:
                tr = []
            styles = (S.get_styles().get("items") or [])
            st_ev = [x for x in styles if x.get("source_shot") or x.get("confirmed_at")]
            _u = {
                "ok": True,
                "parts_total": len(parts),
                "parts_with_evidence": len(with_ev),
                "parts_used": len(used_parts),
                "parts_cold": cold,
                "trial_total": len(tr),
                "trial_waiting": len([x for x in tr if x.get("status") == "trial"]),
                "trial_official": len([x for x in tr if x.get("status") == "official"]),
                "trial_dropped": len([x for x in tr if x.get("status") == "dropped"]),
                "styles_total": len(styles),
                "styles_with_evidence": len(st_ev),
            }
            # 经验账本扩展数（task #8）：口碑榜 + 任务自检一次通过率近似
            try:
                from ai import experience as EXP
                _u["exp"] = EXP.stats()
            except Exception:
                _u["exp"] = None
            # 能力曲线（契3，S13）：转正累计 + 一次通过率按日
            try:
                from ai import experience as EXP2
                _u["series"] = EXP2.series()
            except Exception:
                _u["series"] = None
            return self._json(_u)

        # ── S13 配方库页（2026-12-02）：货架清单 / 卡全文 / 证据帧 ──
        if p == "/api/recipes":
            try:
                from ai import recipes as RP
                return self._json(RP.list_cards())
            except Exception as e:
                return self._json({"ok": False, "error": str(e)[:200],
                                   "cards": [], "count": 0, "trial_n": 0})
        if p == "/api/recipe/card":
            try:
                from ai import recipes as RP
                cid = (q.get("id") or [""])[0]
                full = RP.read_full(cid)
                if not full:
                    return self._json({"ok": False, "error": "卡不存在"})
                return self._json({"ok": True, "id": full.get("id") or cid,
                                   "file": full.get("file"), "text": full.get("text")})
            except Exception as e:
                return self._json({"ok": False, "error": str(e)[:200]})
        if p == "/api/recipe/evidence":
            # 证据帧截图：只认 recipes/evidence/<card>/ 下的白名单扩展名，
            # card/frame 都过 _safe 防 Windows 绝对路径越权（审计 P2-3 同款口径）。
            from ai import recipes as RP
            card = (q.get("card") or [""])[0]
            frame = (q.get("frame") or [""])[0]
            if (not re.fullmatch(r"[a-z0-9][a-z0-9_-]{2,60}", card)
                    or not frame or "/" in frame or "\\" in frame or ".." in frame):
                return self._err(400, "参数不合法")
            fp = self._safe(RP.RECIPES_DIR, os.path.join("evidence", card, frame))
            if not fp or not os.path.isfile(fp) or os.path.splitext(fp)[1].lower() \
                    not in (".png", ".jpg", ".jpeg", ".webp", ".gif"):
                return self._err(404, "证据帧不存在")
            return self._files(fp)

        if p == "/api/assets":
            # 读取类接口：没任务返回空状态，不抛错（否则连接被直接断，前端看到空响应）
            tp = _task_dir(tid) or PROJECT
            if not tp or not os.path.isdir(tp):
                return self._json(assets_payload(None))
            return self._json(assets_payload(tp))
        if p == "/api/log":
            lv = (q.get("level") or [None])[0]
            lim = int((q.get("limit") or [400])[0])
            items = S.read_log(limit=min(2000, lim), level=lv)
            counts = {"info": 0, "warn": 0, "error": 0}
            for it in S.read_log(limit=100000):
                k = it.get("level") or "info"
                if k in counts:
                    counts[k] += 1
            return self._json({"items": items, "counts": counts,
                               "path": S.RUNTIME_LOG,
                               "exists": os.path.exists(S.RUNTIME_LOG)})

        if p == "/api/home":
            return self._json(home_payload())
        if p == "/api/mounts":
            return self._json(mounts_payload())
        if p == "/api/outputs":
            # 读取类接口：没任务返回空状态，不抛错（否则连接被直接断，前端看到空响应）
            tp = _task_dir(tid) or PROJECT
            if not tp or not os.path.isdir(tp):
                return self._json(outputs_payload(None))
            return self._json(outputs_payload(tp))
        if p == "/api/rules":
            return self._json(rules_payload())
        # 进化层：待确认池 / 资产 / 快照 / 变更流水（详情在 S 层，界面只负责摆出来）
        if p == "/api/evolve":
            return self._json(EV.payload())
        if p == "/api/codelib":
            return self._json(codelib_payload())
        if p == "/library-file":
            # 示例帧等 library/ 下的静态文件（限扩展名，防越权）
            rel = (q.get("rel") or [""])[0]
            if not rel or ".." in rel:
                return self._err(400, "路径不合法")
            # 审计 P2-3：原实现只挡 ".."，Windows 下 rel 传绝对路径
            # （C:\...\x.json）时 os.path.join 会直接丢弃 ROOT，可读任意盘。
            # 统一走 _safe（realpath 校验 + 越界拒绝）。
            fp = self._safe(ROOT, rel)
            if not fp or not os.path.isfile(fp) or os.path.splitext(fp)[1].lower() not in (
                    ".png", ".jpg", ".jpeg", ".webp", ".md", ".json", ".js", ".css"):
                return self._err(404, "文件不存在")
            return self._files(fp)

        if p == "/api/scriptlib":
            return self._json(S.get_script_lib())

        if p == "/api/parts":
            d = S.get_parts()
            # 附上被哪些风格引用，便于显示「用在 3 个风格里」
            used = {}
            for st in (S.get_styles().get("items") or []):
                for pid in (st.get("parts") or []):
                    used.setdefault(pid, []).append(st.get("name") or st.get("id"))
            items = []
            thumb_dir = os.path.join(S.DATA, "thumbnails")
            # 规格卡替身机制（2026-11-27）：规格卡（code={ 开头的参数说明）已被
            # 试验件替身接管展示的，这里不再摆出来——同组件两份是他点名的问题四。
            # 替身转正时原地升级该卡（见 trial_parts.promote 的 target_id 逻辑），
            # 所以正式库永远不会出现「规格卡 + 转正件」两份。
            _twin_spec_ids = set()
            try:
                from workbench import trial_parts as _TP
                for x in (_TP.items() or []):
                    m2 = re.search(r"规格卡 (\S+?) 按需转换", x.get("desc") or "")
                    if m2 and x.get("status") == "trial":
                        _twin_spec_ids.add(m2.group(1))
            except Exception:
                pass
            # ★ 2026-11-27 14:39 他点名「老问题反复出现：这张卡到底渲染了没有」——
            #   根因是零件库里混着反拆**规格卡**：code 字段是参数说明 JSON
            #   （{"params":[...],"how":"..."}），不是可执行 JS，渲染端永远画不出东西。
            #   这类条目一律不摆进零件库（不是"弃用"，是物理上不可渲染），
            #   只计数告知：要它的效果就让总调度 convert_spec 现场转成试验件。
            _spec_hidden = 0
            _playable = lambda c: bool(re.match(
                r"^(function\b|\(|[a-zA-Z_$][\w$]*\s*=>)", (c or "").strip()))
            for x in d["items"]:
                if not _playable(x.get("code")):
                    _spec_hidden += 1
                    continue
                if x["id"] in _twin_spec_ids:
                    continue          # 替身正以试验件身份展示/待拍板，规格卡本体隐身
                it = dict(x)
                it["used_by"] = used.get(x["id"], [])
                # 可视化预览：有缩略图就挂上去，前端直接显示图而不是文字描述。
                # 用户定的核心（2026-11-23）：「组件库的核心是可视化，
                # 只有可视化才能让用户有好的体验感」
                # 2026-11-27 升级：动效预览一律 GIF 优先（他拍板：PNG 看不出动效，
                # 要能看见动效效果才好拍板留/弃）；无 gif 回落 png 静帧。
                _tg = os.path.join(thumb_dir, x["id"] + ".gif")
                _tp = os.path.join(thumb_dir, x["id"] + ".png")
                if os.path.exists(_tg):
                    it["thumb"] = "/thumb/" + x["id"] + ".gif"
                elif os.path.exists(_tp):
                    it["thumb"] = "/thumb/" + x["id"] + ".png"
                else:
                    it["thumb"] = ""
                items.append(it)
            # ★ 试验件并入零件库列表（2026-11-27 P1）：用户在库里就能看见
            #   试验件的真渲染缩略图 + 状态，配合 promote/drop 清洗零件库。
            #   没有真渲染图的试验件也一样列出来——至少名字/描述/状态可见。
            #   2026-11-27 修（重复条目）：已转正且已进正式库的试验件不再以
            #   「试验件」身份重复出现——同一组件库里出现一模一样的两份是他
            #   02:37 点名的问题。只有还没写进正式库的 official 才保留展示
            #   （标「已转正」），方便用户发现"转正了但库里找不到"的异常。
            try:
                from workbench import trial_parts as _TP
                _official_ids = {x["id"] for x in d["items"]}
                for x in (_TP.items() or []):
                    if x.get("status") in ("dropped", "archived"):
                        continue                     # 已弃用/已归档的不进库面板（注册表留档）
                    if x.get("status") == "official":
                        # 已转正去重：本体 id 或其规格卡替身 id 已在正式库 → 不重复摆。
                        # （规格卡替身转正时原地升级规格卡，本体在正式库里是那张卡）
                        m3 = re.search(r"规格卡 (\S+?) 按需转换", x.get("desc") or "")
                        if (m3 and m3.group(1) in _official_ids) or x["id"] in _official_ids:
                            continue
                    _tg = os.path.join(thumb_dir, x["id"] + ".gif")
                    _tp = os.path.join(thumb_dir, x["id"] + ".png")
                    _thumb = ("/thumb/" + x["id"] + ".gif") if os.path.exists(_tg) \
                        else (("/thumb/" + x["id"] + ".png") if os.path.exists(_tp) else "")
                    items.append({
                        "id": x["id"], "name": x.get("name") or x["id"],
                        "kind": x.get("kind") or "trial",
                        "desc": x.get("desc") or "",
                        "tags": [("已转正" if x.get("status") == "official" else "试验件")]
                                + (x.get("tags") or []),
                        "code": x.get("code") or "",
                        "thumb": _thumb,
                        "trial_status": x.get("status") or "trial",
                        "used_by": [],
                    })
            except Exception:
                pass
            return self._json({"items": items,
                               "spec_hidden": _spec_hidden,
                               "kinds": {k: S.PART_KIND_CN[k] for k in S.PART_KINDS},
                               # 2026-11-26 归拢层：分类不预设，页签从 tags 聚合动态生成。
                               # tagAgg = {标签名: 计数}，前端照它画 tab，Agent 建新标签 UI 自动长出。
                               "tagAgg": _tag_agg(items)})

        if p == "/api/styles":
            return self._json(S.get_styles())
        if p == "/api/templates":
            return self._json(templates_payload())
        if p == "/api/template/file":
            rel = (q.get("rel") or [""])[0]
            r = read_template_file(rel)
            if r.get("error"):
                return self._err(r.get("code", 400), r["error"])
            return self._json(r)
        if p == "/api/caps":
            return self._json(caps_payload())
        if p == "/api/oss":
            return self._json({"items": S.get_oss(), "root": ROOT})
        if p == "/api/review":
            # 内容复盘：以「已发布视频表现」为核心，不是软件使用统计
            return self._json({
                "insights": S.review_insights(),
                "publish": home_payload()["publish"],
                "comments": S.get_comments(),
            })

        if p == "/api/analytics":
            return self._json(analytics_payload())
        if p == "/api/io":
            # 投入产出：概览第一屏的唯一数据源
            return self._json(io_payload())
        if p == "/api/settings":
            return self._json(S.get_settings())

        if p == "/api/storage/list":
            # 存储位置选择器的目录浏览：path 空→列盘符；只返回目录，防误选文件
            raw = (q.get("path") or [""])[0].strip()
            if not raw:
                drives = [{"path": c + ":\\", "name": c + ": 盘"}
                          for c in "DEFGHC" if os.path.exists(c + ":\\")]
                return self._json({"path": "", "parent": "", "dirs": drives})
            fp = os.path.normpath(raw)
            if not os.path.isdir(fp):
                return self._err(400, "目录不存在: " + fp)
            dirs = []
            try:
                for n in sorted(os.listdir(fp)):
                    if n.startswith((".", "$")):
                        continue
                    full = os.path.join(fp, n)
                    if os.path.isdir(full):
                        dirs.append({"path": full, "name": n})
            except PermissionError:
                pass
            parent = os.path.dirname(fp)
            return self._json({"path": fp,
                               "parent": parent if parent != fp else "",
                               "dirs": dirs[:300]})

        if p == "/api/storage/effective":
            # 四类目录的生效路径（用户设了 vs 内置默认），设置页一眼看清
            st = S.get_settings()
            return self._json({
                "films_dir": st.get("films_dir") or os.path.join(S.get_settings()["storage_root"], "(随任务)"),
                "work_dir": st.get("work_dir") or "(随任务)",
                "feed_dir": st.get("feed_dir") or os.path.join(ROOT, "_feed"),
                "library_dir": st.get("library_dir") or os.path.join(ROOT, "library"),
            })

        if p == "/api/file":
            tp = need_task(tid)
            rel = (q.get("rel") or [""])[0]
            fp = self._safe(tp, rel)
            if not fp or not os.path.isfile(fp):
                return self._err(404, "文件不存在")
            if os.path.splitext(fp)[1].lower() not in TEXT_EXT:
                return self._err(400, "不是文本文件")
            with open(fp, encoding="utf-8", errors="replace") as f:
                return self._json({"rel": rel, "text": f.read()[:200000]})

        if p.startswith("/media/"):
            # 2026-11-26 改：原來只认 basename（/media/<文件名>，限任务根）。
            # 对话贴图要引用 <任务>/assets/chat/xxx.png 这类子路径，改成整段
            # 相对路径 + _inside 防穿越（同 /t/ 路由的口径）。
            rel = unquote(p[len("/media/"):])
            fp = os.path.normpath(os.path.join(PROJECT, rel)) if PROJECT else ""
            if fp and _inside(PROJECT, fp) and os.path.isfile(fp):
                return self._files(fp)
            return self._err(404, "not found: " + p)

        if p.startswith("/attach/"):
            # 对话贴图的兜底展示：没有当前任务时图片落在 data/chat/，从这里取。
            name = os.path.basename(p)
            d = os.path.join(S.DATA, "chat")
            fp = os.path.normpath(os.path.join(d, name))
            if _inside(d, fp) and os.path.isfile(fp):
                return self._files(fp)
            return self._err(404, "attachment not found")

        if p.startswith("/mount/"):
            # 挂载目录里的文件（只读，用于预览图片/视频）
            rest = p[len("/mount/"):]
            parts = rest.split("/", 1)
            if len(parts) < 2:
                return self._err(400, "路径不完整")
            mid, rel = parts[0], unquote(parts[1])
            m = next((x for x in S.get_mounts() if str(x.get("id")) == mid), None)
            if not m:
                return self._err(404, "挂载不存在")
            root2 = m["path"]
            fp = os.path.normpath(os.path.join(root2, rel))
            # 防越权：只许取挂载根之内（审计 P2-3：裸 startswith 前缀会放行
            # D:\a 放行 D:\ab\... 这类兄弟目录，改用公共路径判定）
            if not _inside(root2, fp):
                return self._err(403, "路径越界")
            if not os.path.isfile(fp):
                return self._err(404, "文件不存在")
            return self._files(fp)

        if p.startswith("/t/"):
            rest = p[3:]
            parts = rest.split("/", 1)
            tname = parts[0]
            rel = parts[1] if len(parts) > 1 else ""
            fp = self._safe(_task_dir(tname), rel)
            if not fp or not os.path.isfile(fp):
                return self._err(404, "文件不存在")
            return self._files(fp)

        # 测试产物（配音试听等）放在项目根的 _t/ 下，不属于任何任务。
        # 只许读这个目录，不许读到别处 —— 这是本机服务，越权风险必须挡住。
        if p.startswith("/thumb/"):
            # 组件缩略图（data/thumbnails/<零件id>.png）
            name = os.path.basename(p[7:])
            fp = os.path.join(S.DATA, "thumbnails", name)
            if os.path.isfile(fp):
                return self._files(fp)
            return self._err(404, "没有这个缩略图：" + name)

        if p.startswith("/_t/"):
            rel = unquote(p[4:])
            fp = os.path.normpath(os.path.join(ROOT, "_t", rel))
            # 审计 P2-3：裸前缀 → 公共路径判定（同 /mount/ 的问题）
            if _inside(os.path.join(ROOT, "_t"), fp) and os.path.isfile(fp):
                return self._files(fp)
            return self._err(404, "测试文件不存在")

        rel = p.lstrip("/")
        target = os.path.normpath(os.path.join(WEB, rel))
        if _inside(WEB, target) and os.path.isfile(target):
            return self._files(target)
        return self._err(404, "not found: " + p)

    # ═══════════════ POST ═══════════════
    def do_POST(self):
        try:
            return self._do_post_inner()
        except Exception as e:
            S.log_event("error", "api:post", f"{self.path} → {type(e).__name__}: {e}")
            try:
                return self._json({"ok": False, "error": f"{type(e).__name__}: {e}",
                                   "path": self.path}, 500)
            except Exception:
                pass

    def _do_post_inner(self):
        u = urlparse(self.path)
        n = int(self.headers.get("Content-Length") or 0)
        ctype = (self.headers.get("Content-Type") or "").lower()

        if u.path == "/api/upload":
            return self._upload(self.rfile.read(n) if n else b"", ctype)

        # ── 对话语音输入（2026-11-26）：浏览器录音原始字节直传，不过 JSON 解析 ──
        if u.path == "/api/asr":
            return self._asr(self.rfile.read(n) if n else b"")

        # ── 对话贴图（2026-11-26 他提）：桌面截图直接 Ctrl+V 粘进对话框发给总调度。
        #    前端把剪贴板里的图片原始字节直传过来（同 /api/asr 的直传风格），
        #    存进任务 assets/chat/（无任务落 data/chat/），返回绝对路径给 brain 看图。 ──
        if u.path == "/api/chat/image":
            return self._chat_image(self.rfile.read(n) if n else b"")

        raw = self.rfile.read(n) if n else b"{}"
        try:
            body = json.loads(raw.decode("utf-8") or "{}")
        except Exception as e:
            return self._err(400, "bad json: %s" % e)

        # 对话（唯一保留 AI 交流通道，不再是唯一入口）
        if u.path == "/api/chat":
            return self._chat_sse(body)
        # 「清空对话」必须连盘一起清，否则重开窗又全回来了 —— 用户会以为没清掉
        # 2026-11-27 面板隔离：只清指定 panel 的行（work 清 work，功能面板清自己），
        # 别的面板的对话记录绝不能被顺手带走。
        if u.path == "/api/chat/clear":
            tp = _task_dir(body.get("task") or "") or PROJECT
            panel = (str(body.get("panel") or "").strip() or "work")[:24]
            if tp:
                try:
                    fp = os.path.join(tp, "chat.jsonl")
                    if os.path.exists(fp):
                        with open(fp, encoding="utf-8") as f:
                            lines = f.readlines()
                        keep = []
                        for ln in lines:
                            try:
                                r = json.loads(ln.strip())
                            except Exception:
                                keep.append(ln)
                                continue
                            if (r.get("panel") or "work") == panel:
                                continue
                            keep.append(ln)
                        open(fp, "w", encoding="utf-8").writelines(keep)
                except Exception:
                    pass
            return self._json({"ok": True})

        # ── 成片确认卡（2026-11-26 他拍板 P1）：界面通道的试验件审核闭环 ──
        # GET  /api/trial/shot?task=  在 do_GET 里
        # POST /api/trial/promote     转正入库（直调 trial_parts 真值函数）
        # POST /api/trial/drop        弃用
        # 操作成功后往 chat.jsonl 写一条「〔系统〕」消息通知总调度——
        # 用户可能从界面拍板而不是对话里说，总调度必须知道库变了。
        if u.path in ("/api/trial/promote", "/api/trial/drop"):
            from workbench import trial_parts as TP
            pid = str(body.get("id") or "").strip()
            task = str(body.get("task") or "").strip()
            note = str(body.get("note") or "").strip()
            if not pid:
                return self._json({"ok": False, "error": "缺 id"})
            shot = task or "界面操作"
            if u.path == "/api/trial/promote":
                r = TP.promote(pid, note=note, shot=shot)
                verb = "转正入库"
            else:
                r = TP.drop(pid, reason=note or "界面弃用", shot=shot)
                verb = "弃用"
            if r.get("ok"):
                # 通知总调度：写进对话流（role=user 的系统消息，历史回放会显示）
                tp = _task_dir(task)
                if tp:
                    try:
                        line = json.dumps({
                            "role": "user",
                            "text": "〔系统〕用户已在成片确认卡里把试验件 %s「%s」%s（出处：%s）%s" % (
                                pid, note or "", verb, shot,
                                "——零件库已更新，后续编排可直接使用。" if verb == "转正入库"
                                else "——渲染端已摘除该零件。"),
                            "at": time.strftime("%Y-%m-%d %H:%M:%S"),
                        }, ensure_ascii=False)
                        with open(os.path.join(tp, "chat.jsonl"), "a", encoding="utf-8") as f:
                            f.write(line + "\n")
                    except Exception:
                        pass
                S.log_event("info", "trial:" + verb, pid + " shot=" + shot)
                # 经验账本（task #8）：转正=好评账 / 弃用=差评账（事实影子，自动记）
                from ai import experience as EXP
                EXP.log("part_promote" if verb == "转正入库" else "part_drop",
                        task=shot, subject=pid,
                        verdict="good" if verb == "转正入库" else "bad",
                        part_ids=[pid], note=note)
            return self._json(r)

        # ── S12 配方卡 trial 闸门（2026-12-01）：成片确认卡转正/弃用 trial 卡 ──
        # POST /api/recipe/promote {task, name, rename?, note?}
        # POST /api/recipe/drop    {task, name, note?}
        # 同试验件通道：操作成功写〔系统〕消息进对话流通知总调度 + 经验账自动记。
        if u.path in ("/api/recipe/promote", "/api/recipe/drop"):
            from ai import recipes as RP
            from ai import experience as EXP
            name = str(body.get("name") or "").strip()
            task = str(body.get("task") or "").strip()
            note = str(body.get("note") or "").strip()
            rename = str(body.get("rename") or "").strip()
            if not name:
                return self._json({"ok": False, "error": "缺 name"})
            shot = task or "界面操作"
            if u.path == "/api/recipe/promote":
                r = RP.promote(name, rename=rename, note=note)
                verb = "转正"
            else:
                r = RP.drop(name, note=note or "界面弃用")
                verb = "弃用"
            if r.get("ok"):
                tp = _task_dir(task)
                if tp:
                    try:
                        line = json.dumps({
                            "role": "user",
                            "text": "〔系统〕用户已在成片确认卡里把配方卡「%s」%s（出处：%s）%s" % (
                                r.get("id") or name, verb, shot,
                                "——已转正进配方库，后续编排可直接使用。" if verb == "转正"
                                else "——已从配方库货架摘下（文件保留可追溯）。"),
                            "at": time.strftime("%Y-%m-%d %H:%M:%S"),
                        }, ensure_ascii=False)
                        with open(os.path.join(tp, "chat.jsonl"), "a", encoding="utf-8") as f:
                            f.write(line + "\n")
                    except Exception:
                        pass
                S.log_event("info", "recipe:" + verb, name + " task=" + shot)
                EXP.log("recipe_promote" if verb == "转正" else "recipe_drop",
                        task=shot, subject=r.get("id") or name,
                        verdict="good" if verb == "转正" else "bad",
                        note=note, ctx={"via": "confirm_card"})
            return self._json(r)

        # ── 分镜拍板（2026-11-27 P2）：POST /api/storyboard/confirm ──
        # {task, decisions:[{i,approved}], edits:{i:{text_short/layout/color/motion/part_hint}}}
        # 全镜 approved → status=confirmed → arrange 吃强约束。
        # 写〔系统〕消息进对话流通知总调度（同成片确认卡通道）。
        if u.path == "/api/storyboard/confirm":
            from ai import storyboard as SB
            task = str(body.get("task") or "").strip()
            tp = _task_dir(task)
            if not tp:
                return self._json({"ok": False, "error": "找不到任务目录"})
            r = SB.apply_decisions(tp, body.get("decisions") or [],
                                   body.get("edits") or {})
            if r.get("ok") and r.get("status") == "confirmed":
                try:
                    line = json.dumps({
                        "role": "user",
                        "text": "〔系统〕用户已在分镜看板逐镜确认了分镜设计稿（%d 镜全部通过）。"
                                "接下来编排必须严格按这份分镜稿：镜头顺序/文案不许改。" % r.get("shot_n", 0),
                        "at": time.strftime("%Y-%m-%d %H:%M:%S"),
                    }, ensure_ascii=False)
                    with open(os.path.join(tp, "chat.jsonl"), "a",
                              encoding="utf-8") as f:
                        f.write(line + "\n")
                except Exception:
                    pass
                S.log_event("info", "storyboard:confirm",
                            "task=%s shots=%s" % (task, r.get("shot_n")))
            return self._json(r)

        # ── S6 预览挑色（2026-11-30）：{task, name|idx} → 全片锁色 ──
        #    写回 palette/每镜 bg-accent/choreography 配色族四路（SB.choose_palette），
        #    写〔系统〕消息进对话流通知总调度（同分镜确认卡通道）。
        if u.path == "/api/palette/choose":
            from ai import storyboard as SB
            task = str(body.get("task") or "").strip()
            tp = _task_dir(task)
            if not tp:
                return self._json({"ok": False, "error": "找不到任务目录"})
            r = SB.choose_palette(tp, name=str(body.get("name") or ""),
                                  idx=body.get("idx") if isinstance(body.get("idx"), int) else None)
            if r.get("ok"):
                try:
                    line = json.dumps({
                        "role": "user",
                        "text": "〔系统〕用户已在分镜看板挑定全片配色「%s」（%s / %s）。"
                                "封面/分镜缩略图/编排表配色族已同步，后续画面全部用这套。"
                                % (r.get("chosen"), r.get("bg"), r.get("accent")),
                        "at": time.strftime("%Y-%m-%d %H:%M:%S"),
                    }, ensure_ascii=False)
                    with open(os.path.join(tp, "chat.jsonl"), "a",
                              encoding="utf-8") as f:
                        f.write(line + "\n")
                except Exception:
                    pass
                S.log_event("info", "palette:choose",
                            "task=%s chosen=%s choreo_synced=%s"
                            % (task, r.get("chosen"), r.get("choreo_synced")))
            return self._json(r)

        # ── 库健康三闸门（2026-11-26 P2）：沉淀提议 / 风格入库 / 使用统计 ──
        # GET /api/shot/proposal、/api/usage/stats 在 do_GET 里。
        # POST /api/style/propose {name, desc, task, proposal}
        #   确认卡底部「存入风格库」走这里：闸门1（带 source_shot 才收）
        #   + 闸门3（参数化校验）+ 默认不挂载（解框原则：不抢挂载）。
        if u.path == "/api/style/propose":
            name = str(body.get("name") or "").strip()
            task = str(body.get("task") or "").strip()
            prop = body.get("proposal") or {}
            if not name:
                return self._json({"ok": False, "error": "风格名必填（你自己起）"})
            if not task:
                return self._json({"ok": False, "error": "缺来源成片（task）——闸门1：说不清出身的进不了库"})
            payload = dict(prop.get("params") or {})
            payload["desc"] = str(body.get("desc") or "")
            g = S.gate_style_payload(payload)
            if not g.get("ok"):
                return self._json(g)
            import uuid as _uuid
            sid = "st_" + _uuid.uuid4().hex[:8]
            hit = S.upsert_style(sid, {
                "name": name,
                "desc": str(body.get("desc") or ("来自成片 %s 的沉淀" % task)),
                "source": "成片沉淀（用户在成片确认卡确认）",
                "source_shot": task,                       # 闸门1 证据链
                "confirmed_by": "用户成片审核",
                "confirmed_at": time.strftime("%Y-%m-%d %H:%M:%S"),
                "mounted": False,                          # 解框：入库≠挂载，挂不挂用户说了算
                "params": payload.get("params") if isinstance(payload.get("params"), dict) else payload,
                "parts": payload.get("distinct_parts") or [],
            })
            S.log_event("info", "style:propose", sid + " " + name + " shot=" + task)
            # 经验账本：风格沉淀 = 好评账（这套节奏/零件组合用户认可）
            from ai import experience as EXP
            EXP.log("style_propose", task=task, subject=name, verdict="good",
                    part_ids=payload.get("parts") or [],
                    note="用户把本片沉淀存成风格")
            # 通知总调度
            tp = _task_dir(task)
            if tp:
                try:
                    line = json.dumps({"role": "user",
                                       "text": "〔系统〕用户已把本片沉淀存成风格「%s」（出处：%s，未挂载）。后续写稿/编排可参考它的节奏与零件组合。",
                                       "at": time.strftime("%Y-%m-%d %H:%M:%S")},
                                      ensure_ascii=False) % (name, task)
                    with open(os.path.join(tp, "chat.jsonl"), "a", encoding="utf-8") as f:
                        f.write(line + "\n")
                except Exception:
                    pass
            return self._json({"ok": True, "id": sid, "msg": "风格「%s」已入库（未挂载，要启用去风格库面板勾选）" % name})

        # GET /api/usage/stats 在 do_GET 里（闸门4+5：库健康三数 + 冷条目）。

        if u.path == "/api/evolve/propose":
            r = EV.propose(body.get("rule") or body)
            if r.get("ok"):
                S.log_event("info", "evolve:propose",
                            r["id"] + " " + str((body.get("rule") or body).get("name") or ""))
            return self._json(r)
        if u.path == "/api/evolve/confirm":
            r = EV.confirm(body.get("id") or "", body.get("decision") or "update")
            if r.get("ok"):
                S.log_event("info", "evolve:apply",
                            f"{body.get('id')} → {r.get('asset')} / {r.get('applied')}")
            return self._json(r)
        if u.path == "/api/evolve/rollback":
            r = EV.rollback(body.get("snapshot") or "")
            S.log_event("warn", "evolve:rollback",
                        f"{body.get('snapshot')} 还原 {r.get('restored')}")
            return self._json(r)
        if u.path == "/api/evolve/snapshot":
            return self._json(EV.snapshot(tag=body.get("tag") or "manual",
                                          note=body.get("note") or "",
                                          files=body.get("files") or None))
        # ── 精剪台保存切点：已停建（2026-11-29 拍板，原实现随
        #    _archive/jingcut_ui_20261201 归档）────────────────────
        # 留桩不留功能：编排时代 cut.json 由 arrange/桥接真值生成，
        # 旧的「首尾相接连续段」写回会毁掉桥接件（_source=choreography）。
        # 错句修剪和微调改在对话里做——说改哪里，总调度改完重渲。
        if u.path == "/api/cut/save":
            return self._json({"ok": False, "deprecated": True,
                               "msg": "精剪台已停建，切点保存入口随之下线；"
                                      "要改什么直接在对话里说，改完重新渲染"})

        # 标注自动落盘：每存一条就写 fix.json，不弹窗不打断。
        # 只有「生成修改单」才写 .md —— 那是要发给 AI 的东西，得是他主动要的。
        if u.path == "/api/fix/save":
            tp = _task_dir(body.get("task") or "") or PROJECT
            if not tp or not os.path.isdir(tp):
                return self._err(400, "找不到这个任务目录")
            marks = body.get("marks")
            if not isinstance(marks, list):
                return self._err(400, "marks 必须是数组")
            if len(marks) > 200:
                return self._err(400, "一次最多 200 条，先清一批再存")
            clean = [_clean_mark(m, k) for k, m in enumerate(marks) if isinstance(m, dict)]
            fp = os.path.join(tp, "fix.json")
            old = _read_json(fp, {}) or {}
            _write_json(fp, {"task": os.path.basename(tp), "marks": clean,
                             "report": old.get("report") or "",
                             "saved": time.strftime("%Y-%m-%d %H:%M:%S")})
            return self._json({"ok": True, "marks": len(clean)})

        if u.path == "/api/fix/report":
            tp = _task_dir(body.get("task") or "") or PROJECT
            if not tp or not os.path.isdir(tp):
                return self._err(400, "找不到这个任务目录")
            marks = body.get("marks")
            if not isinstance(marks, list) or not marks:
                return self._err(400, "待改单是空的，没什么可生成 —— 先在画面上圈一条")
            clean = [_clean_mark(m, k) for k, m in enumerate(marks) if isinstance(m, dict)]
            if not clean:
                return self._err(400, "没有一条有效的标注")
            md = _fix_md(os.path.basename(tp), clean)
            fn = "修改单_" + time.strftime("%Y%m%d_%H%M%S") + ".md"
            fp = os.path.join(tp, fn)
            with open(fp, "w", encoding="utf-8") as f:
                f.write(md)
            _write_json(os.path.join(tp, "fix.json"),
                        {"task": os.path.basename(tp), "marks": clean, "report": fn,
                         "saved": time.strftime("%Y-%m-%d %H:%M:%S")})
            S.log_event("info", "fix:report", "%s 生成修改单 %d 条 → %s"
                        % (os.path.basename(tp), len(clean), fn))
            return self._json({"ok": True, "path": fp, "name": fn,
                               "count": len(clean), "md": md})

        # 按单重排：把修改单真的落到 cut.json 上。
        # 慢（要调模型），但服务是线程式的，不会挡住别的请求。
        if u.path == "/api/fix/apply":
            tp = _task_dir(body.get("task") or "") or PROJECT
            if not tp or not os.path.isdir(tp):
                return self._err(400, "找不到这个任务目录")
            marks = body.get("marks")
            if not isinstance(marks, list) or not marks:
                marks = (_read_json(os.path.join(tp, "fix.json"), {}) or {}).get("marks") or []
            clean = [_clean_mark(m, k) for k, m in enumerate(marks) if isinstance(m, dict)]
            if not clean:
                return self._err(400, "待改单是空的 —— 先在画面上圈一条再说")
            r = _fix_apply(tp, clean)
            if not r.get("ok"):
                return self._json({"ok": False, "error": r.get("error"),
                                   "backup": r.get("backup"),
                                   "policy": r.get("policy")}, 200)
            return self._json(r)

        if u.path == "/api/timeline":
            _write_json(os.path.join(PROJECT, "timeline.json"), body)
            return self._json({"ok": True, "bytes": len(raw)})

        if u.path == "/api/tasks/create":
            m = S.create_task(body.get("name") or "", body.get("note") or "",
                              body.get("preset") or "",
                              topic={"title": body.get("topic") or "",
                                     "audience": body.get("audience") or "",
                                     "angle": body.get("angle") or ""},
                              route=body.get("route") or "clip")
            # ★ 新建完就是「当前任务」，必须在这里落定（2026-11-24 实测发现的缺口）：
            #   前端建完只改了本地 ST.curId，从没调过 /api/tasks/switch，
            #   于是后端 PROJECT 还是 None —— 界面能看（读接口都带 task=），
            #   但 /api/chat 不带 task，总调度还以为「没有任务」，
            #   用户明明刚建了任务，对话里却被当成答疑。这种「界面有、对话没有」
            #   是最难查的一类断层：两边各自都正常，只是没接上。
            set_project(m["path"])
            S.log_event("info", "task:create", "新建并设为当前：" + m["id"])
            return self._json({"ok": True, "task": m, "tasks": S.get_tasks(),
                               "stages": S.STAGES_NOTE})
        if u.path == "/api/tasks/update":
            row = S.update_task(body.get("id") or "", body.get("patch") or {})
            return self._json({"ok": bool(row), "task": row, "tasks": S.get_tasks()})
        if u.path == "/api/tasks/delete":
            tid = body.get("id") or ""
            r = S.delete_task(tid)
            # 删的正好是当前任务 → 换到剩下任意一个；**一个都不剩就置空**。
            # 用户定的：任务列表必须允许 0 条，不许自动补一个「未命名任务」占着坑。
            if r and PROJECT and os.path.basename(PROJECT) == tid:
                live = [t for t in S.get_tasks() if os.path.isdir(t["path"])]
                set_project(live[-1]["path"] if live else None)
            return self._json({"ok": bool(r), "result": r, "tasks": S.get_tasks(),
                               "project": project_payload()})
        if u.path == "/api/tasks/switch":
            tp = _task_dir(body.get("id") or "")
            if not tp:
                return self._err(404, "任务不存在")
            set_project(tp)
            return self._json({"ok": True, "project": project_payload(),
                               "cur": os.path.basename(tp)})

        if u.path == "/api/assets/text":
            tp = need_task(body.get("task"))
            return self._save_text_input(tp, body)
        if u.path == "/api/assets/delete":
            tp = need_task(body.get("task"))
            fp = self._safe(os.path.join(tp, "assets"), os.path.basename(body.get("name") or ""))
            if not fp or not os.path.isfile(fp):
                return self._err(404, "文件不存在")
            moved = S.trash(fp, "asset")
            return self._json({"ok": True, "trashed_to": moved})

        if u.path == "/api/style/save":
            # 用户看完产物、自己填了名字 → 这里才正式进风格库
            kind = (body.get("kind") or "").strip()
            name = (body.get("name") or "").strip()
            if not name:
                return self._err(400, "风格名称不能为空")
            if kind not in ("copy", "visual"):
                return self._err(400, "kind 只能是 copy 或 visual")
            work = body.get("workdir") or ""
            # 路径必须落在项目内：前端传什么都可能，别让人用 ../ 写到别处去
            if not work or not os.path.isdir(work) or not _inside(ROOT, work):
                return self._err(400, "找不到这次的工作目录，请重新跑一次")
            from workbench import feed_ref as F
            try:
                if kind == "copy":
                    fp = os.path.join(work, "copy_rule.md")
                    r = F.save_copy_style(fp, name, body.get("desc") or "",
                                          author=body.get("author") or "")
                else:
                    import glob as _g
                    cands = sorted(_g.glob(os.path.join(work, "library", "code_*.md")))
                    if not cands:
                        return self._err(400, "这次没产出组件文件，请重新跑一次")
                    # 版式：跑的时候和组件放在同一个 library 目录里，一起入库。
                    # 没有就传空，不让「版式读失败」把已经拆好的组件卡在门外。
                    fcs = sorted(_g.glob(os.path.join(work, "library", "form_*.json")))
                    r = F.save_visual_style(
                        cands[0], name, body.get("desc") or "",
                        author=body.get("author") or "",
                        task_id=os.path.basename(_task_dir(body.get("task") or "") or ""),
                        frames=body.get("frames") or [],
                        form_file=(fcs[0] if fcs else ""))
            except Exception as e:
                return self._err(500, str(e))
            return self._json(dict(r, ok=True))

        if u.path == "/api/rules/save":
            name = os.path.basename(body.get("name") or "")
            if not name:
                return self._err(400, "缺少文件名")
            if not name.endswith((".md", ".txt", ".json")):
                name += ".md"
            rd = os.path.join(ROOT, "rules")
            os.makedirs(rd, exist_ok=True)
            fp = os.path.join(rd, name)
            if os.path.exists(fp):
                shutil.copy2(fp, fp + ".bak")
            with open(fp, "w", encoding="utf-8") as f:
                f.write(body.get("text") or "")
            return self._json({"ok": True, "name": name, "rules": rules_payload()})

        if u.path == "/api/models/save":
            return self._save_models(body)
        if u.path == "/api/models/preset":
            return self._apply_preset(body.get("preset") or "")
        if u.path == "/api/key":
            return self._save_key(body)
        if u.path == "/api/channel/use":
            return self._channel_use(body)
        if u.path == "/api/channel/endpoint":
            return self._channel_endpoint(body)
        if u.path == "/api/channel/key":
            return self._channel_key(body)
        if u.path == "/api/channel/test":
            return self._channel_test(body)

        # ── 配音（形态③）：豆包语音合成 2.0，和大模型共用同一把 Agent Plan key ──
        if u.path == "/api/tts/test":
            return self._tts_test(body)
        if u.path == "/api/tts/voiceover":
            return self._tts_voiceover(body)
        if u.path == "/api/tts/save":
            cfgp = os.path.join(ROOT, "config", "ai.json")
            cfg = _read_json(cfgp, {}) or {}
            t = cfg.get("tts") or {}
            if body.get("voice"):
                t["voice"] = body["voice"]
            if body.get("speed") is not None:
                try:
                    t["speed"] = max(0.5, min(2.0, float(body["speed"])))
                except Exception:
                    pass
            cfg["tts"] = t
            S.write_json(cfgp, cfg)
            return self._json({"ok": True, "tts": t})

        if u.path == "/api/caps/save":
            cur = caps_payload()
            for k in ("skills", "mcps", "apis", "containers"):
                if k in body:
                    cur[k] = body[k]
            S.write_json(S.CAP_FILE, cur)
            return self._json({"ok": True, "caps": cur})

        if u.path == "/api/log/clear":
            return self._json(S.clear_log())

        if u.path == "/api/log/write":
            # 前端把 JS 错误主动上报过来（浏览器侧的错误后端看不见）
            S.log_event(body.get("level") or "error",
                        body.get("where") or "frontend",
                        body.get("msg") or "", body.get("extra"))
            return self._json({"ok": True})

        if u.path == "/api/comment/add":
            S.add_comment(body.get("item") or {})
            return self._json({"ok": True, **S.get_comments()})

        if u.path == "/api/comment/remove":
            d = S.remove_comment(body.get("id") or "")
            return self._json({"ok": True, **d})

        if u.path == "/api/publish/add":
            it = S.add_publish(body.get("item") or {})
            return self._json({"ok": True, "item": it, **home_payload()})

        if u.path == "/api/publish/update":
            it = S.update_publish(body.get("id") or "", body.get("item") or {})
            if not it:
                return self._err(404, "没有这条记录")
            return self._json({"ok": True, "item": it, **home_payload()})

        if u.path == "/api/publish/remove":
            S.remove_publish(body.get("id") or "")
            return self._json({"ok": True, **home_payload()})

        if u.path == "/api/plan/add":
            S.add_plan_item(body.get("date") or "", body.get("text") or "")
            return self._json({"ok": True, **home_payload()})

        if u.path == "/api/plan/done":
            S.set_plan_done(body.get("date") or "", body.get("id") or "",
                            bool(body.get("done")))
            return self._json({"ok": True, **home_payload()})

        if u.path == "/api/plan/remove":
            S.remove_plan_item(body.get("date") or "", body.get("id") or "")
            return self._json({"ok": True, **home_payload()})

        if u.path == "/api/scriptlib/save":
            it = S.upsert_script_rule(body.get("id") or "", body.get("item") or {})
            return self._json({"ok": True, "item": it, **S.get_script_lib()})

        if u.path == "/api/scriptlib/iterate":
            it = S.iterate_script_rule(body.get("id") or "",
                                       body.get("note") or "",
                                       body.get("evidence") or "")
            if not it:
                return self._err(404, "没有这条规则")
            return self._json({"ok": True, "item": it, **S.get_script_lib()})

        if u.path == "/api/scriptlib/mount":
            d = S.toggle_script_mount(body.get("id") or "", bool(body.get("on")))
            return self._json({"ok": True, **d})

        if u.path == "/api/scriptlib/remove":
            d = S.remove_script_rule(body.get("id") or "")
            return self._json({"ok": True, **d})

        if u.path == "/api/parts/save":
            it = S.upsert_part(body.get("id") or "", body.get("item") or {})
            return self._json({"ok": True, "item": it, **S.get_parts()})

        if u.path == "/api/parts/remove":
            d = S.remove_part(body.get("id") or "",
                              reason=body.get("reason") or "零件库面板弃用", by="ui")
            return self._json({"ok": True, **d})

        if u.path == "/api/styles/parts":
            # 给风格设置零件清单（整体替换，前端勾选完一次提交）
            sid = body.get("id") or ""
            d = S.get_styles()
            hit = next((x for x in d["items"] if x.get("id") == sid), None)
            if not hit:
                return self._err(404, "没有这个风格")
            hit["parts"] = list(body.get("parts") or [])
            S.save_styles(d)
            return self._json({"ok": True, "item": hit, **d})

        if u.path == "/api/styles/save":
            it = S.upsert_style(body.get("id") or "", body.get("item") or {})
            return self._json({"ok": True, "item": it, **S.get_styles()})

        if u.path == "/api/styles/mount":
            d = S.toggle_style_mount(body.get("id") or "", bool(body.get("on")))
            return self._json({"ok": True, **d})

        if u.path == "/api/styles/remove":
            d = S.get_styles()
            d["items"] = [x for x in d["items"] if x.get("id") != (body.get("id") or "")]
            S.save_styles(d)
            return self._json({"ok": True, **d})

        if u.path == "/api/mounts/adopt":
            # 从挂载目录领用素材到当前任务：复制进 <task>/assets/
            # 用复制不用软链：软链一断素材就丢了，片子没法复现
            mid = body.get("id")
            rels = body.get("rels") or []
            tp = need_task(body.get("task"))
            if not tp or not rels:
                return self._err(400, "缺少任务或文件")
            m = next((x for x in S.get_mounts() if str(x.get("id")) == str(mid)), None)
            if not m:
                return self._err(404, "这个挂载不存在")
            src_root = m["path"]
            ad = os.path.join(tp, "assets")
            os.makedirs(ad, exist_ok=True)
            ok, skipped = [], []
            for rel in rels:
                src = os.path.normpath(os.path.join(src_root, rel))
                # 防越权：只许取挂载根之内的
                if not os.path.abspath(src).startswith(os.path.abspath(src_root)):
                    skipped.append({"rel": rel, "why": "路径越界"})
                    continue
                if not os.path.isfile(src):
                    skipped.append({"rel": rel, "why": "文件不存在"})
                    continue
                # 重名不覆盖：加序号后缀
                base = os.path.basename(src)
                dst = os.path.join(ad, base)
                n = 1
                stem, ext = os.path.splitext(base)
                while os.path.exists(dst):
                    dst = os.path.join(ad, f"{stem}_{n}{ext}")
                    n += 1
                try:
                    shutil.copyfile(src, dst)
                    ok.append(os.path.basename(dst))
                except Exception as e:
                    skipped.append({"rel": rel, "why": repr(e)[:80]})
            return self._json({"ok": True, "adopted": ok, "skipped": skipped,
                               **assets_payload(tp)})

        if u.path == "/api/mounts/add":
            try:
                it = S.add_mount(body.get("path") or "", body.get("alias") or "")
                return self._json({"ok": True, "item": it, **mounts_payload()})
            except ValueError as e:
                return self._err(400, str(e))

        if u.path == "/api/mounts/remove":
            r = S.remove_mount(body.get("id"))
            return self._json({"ok": True, **r, **mounts_payload()})

        if u.path == "/api/mounts/browse":
            # 打开系统选文件夹对话框，返回选中的路径（桌面壳里由前端传路径更稳，
            # 这里只做"选完直接挂"的便捷入口）
            return self._err(400, "请用前端选择文件夹后传 path")

        if u.path == "/api/reveal":
            r = _reveal_dir(body.get("path") or "")
            if not r.get("ok"):
                return self._err(400, r.get("err") or "打不开")
            return self._json(r)

        if u.path == "/api/oss/save":
            o = S.get_oss()
            item = dict(body.get("item") or {})
            if not item.get("id"):
                return self._err(400, "缺少 id")
            hit = next((x for x in o if x["id"] == item["id"]), None)
            if hit:
                hit.update(item)
            else:
                item.setdefault("status", "not_installed")
                item.setdefault("bundled", False)
                o.append(item)
            S.save_oss(o)
            return self._json({"ok": True, "items": o})
        if u.path == "/api/oss/remove":
            o = [x for x in S.get_oss() if x["id"] != (body.get("id") or "")]
            S.save_oss(o)
            return self._json({"ok": True, "items": o})
        if u.path == "/api/oss/prompt":
            return self._oss_prompt(body)
        if u.path == "/api/oss/bundle":
            return self._oss_bundle(body)

        if u.path == "/api/settings/save":
            return self._json({"ok": True, "settings": S.save_settings(body)})

        if u.path == "/api/storage/migrate":
            # 库迁移：把 library/ 存量搬到 library_dir，原位留 junction 不断链。
            # 危险动作：必须 confirm:true；目标不许在程序目录内；失败自动回滚。
            if not body.get("confirm"):
                return self._err(400, "迁移需 confirm:true（会搬动存量库文件）")
            tgt = os.path.normpath((body.get("target") or "").strip())
            if not tgt or not os.path.isabs(tgt):
                return self._err(400, "target 必须是绝对路径")
            root_abs = os.path.abspath(ROOT)
            if os.path.abspath(tgt).lower().startswith(root_abs.lower() + os.sep):
                return self._err(400, "目标不能在程序目录内（会和本体混在一起）")
            src = os.path.join(ROOT, "library")
            if os.path.realpath(src) != os.path.normpath(src):
                return self._json({"ok": True, "note": "library 已是链接，无需再迁"})
            if not os.path.isdir(src):
                return self._err(400, "library/ 不存在")
            os.makedirs(tgt, exist_ok=True)
            moved = 0
            for n in os.listdir(src):
                shutil.move(os.path.join(src, n), os.path.join(tgt, n))
                moved += 1
            os.rmdir(src)
            r = subprocess.run(["cmd", "/c", "mklink", "/J", src, tgt],
                               capture_output=True, text=True)
            if r.returncode != 0 or not os.path.isdir(src):
                os.makedirs(src, exist_ok=True)   # 回滚：搬回去
                for n in os.listdir(tgt):
                    shutil.move(os.path.join(tgt, n), os.path.join(src, n))
                return self._err(500, "junction 创建失败，已回滚: " + (r.stderr or "")[-150:])
            return self._json({"ok": True, "moved": moved, "junction": src,
                               "target": tgt})

        # ── 直连动作（不经 AI 对话）──
        if u.path == "/api/act/start":
            return self._act_start(body)
        if u.path == "/api/act/status":
            return self._json(_act_status(body.get("job") or ""))

        return self._err(404, "unknown api")

    # ─────────────────────── 具体动作 ───────────────────────

    def _asr(self, raw: bytes):
        """对话语音输入（2026-11-26 他拍板一档）：录音字节 → 豆包 ASR → 文字。
        只服务聊天框这种几秒~两分钟的短音频；长音频归 voiceover/录音文件识别。"""
        if not raw:
            return self._err(400, "没有收到音频")
        if len(raw) > 8 * 1024 * 1024:
            return self._err(400, "录音太大（上限 8MB ≈ 2 分钟），分几段说")
        try:
            from ai import asr as A
            r = A.transcribe(raw)
        except Exception as e:
            return self._json({"ok": False,
                               "error": "%s: %s" % (type(e).__name__, e)})
        if not r.get("ok"):
            return self._json({"ok": False, "error": r.get("error") or "识别失败"})
        S.log_event("info", "asr:chat",
                    "%ss → %d 字" % (r.get("seconds", 0), len(r.get("text", ""))))
        return self._json({"ok": True, "text": r.get("text", ""),
                           "seconds": r.get("seconds")})

    # 魔数 → 扩展名：不信任前端声明的类型，剪贴板里是什么格式以文件头为准
    _IMG_MAGIC = ((b"\x89PNG\r\n\x1a\n", "png"), (b"\xff\xd8\xff", "jpg"),
                  (b"GIF8", "gif"), (b"RIFF", "webp"))

    @classmethod
    def _img_ext(cls, raw: bytes) -> str:
        for magic, ext in cls._IMG_MAGIC:
            if raw.startswith(magic):
                # RIFF 还得确认子码是 WEBP，不然任何 RIFF 容器都误判
                if ext == "webp" and raw[8:12] != b"WEBP":
                    continue
                return ext
        return ""

    def _chat_image(self, raw: bytes):
        """对话贴图落盘（2026-11-26）：截图 Ctrl+V → 原始字节 → 存成文件给总调度看。

        有任务 → <任务>/assets/chat/（跟素材走，/media/assets/chat/<名> 可回看）；
        没任务 → data/chat/（/attach/<名> 可回看）。
        绝不写进渲染素材根目录——这是对话附件，不是剪辑素材，两者别混。
        """
        if not raw:
            return self._err(400, "没有收到图片")
        if len(raw) > 12 * 1024 * 1024:
            return self._err(400, "图片太大（上限 12MB），截关键部分即可")
        ext = self._img_ext(raw)
        if not ext:
            return self._err(400, "只支持 PNG/JPG/GIF/WebP 图片")
        if PROJECT and os.path.isdir(PROJECT):
            d = os.path.join(PROJECT, "assets", "chat")
            url_prefix = "/media/assets/chat/"
        else:
            d = os.path.join(S.DATA, "chat")
            url_prefix = "/attach/"
        os.makedirs(d, exist_ok=True)
        fp = os.path.join(d, "chat_%s.%s" % (S.slug_time(), ext))
        i = 1
        while os.path.exists(fp):        # 同秒多张：追加序号，不覆盖
            fp = os.path.join(d, "chat_%s_%d.%s" % (S.slug_time(), i, ext))
            i += 1
        with open(fp, "wb") as f:
            f.write(raw)
        S.log_event("info", "chat:image",
                    "%s 贴图 %s" % (os.path.basename(PROJECT or "") or "无任务",
                                    ("%.0fKB" % (len(raw) / 1024)) if len(raw) >= 1024
                                    else "%dB" % len(raw)))
        return self._json({"ok": True, "path": fp, "name": os.path.basename(fp),
                           "url": url_prefix + os.path.basename(fp)})

    def _upload(self, raw: bytes, ctype: str):
        """极简 multipart：只取 name="file" 的文件 + 可选 name="task"。不引第三方库。"""
        m = re.search(r"boundary=(?:\"|')?(.+?)(?:\"|')?$", ctype)
        if not m or not raw:
            return self._err(400, "需要 multipart/form-data")
        b = m.group(1).encode()
        for part in raw.split(b"--" + b):
            if b"\r\n\r\n" not in part:
                continue
            head, data = part.split(b"\r\n\r\n", 1)
            hd = head.decode("utf-8", "replace")
            fm = re.search(r'filename="([^"]*)"', hd)
            if not fm or not fm.group(1):
                continue
            md = re.search(r'name="task"\s*\r\n\r\n(.*?)\r\n', hd + "\r\n")
            taskid = md.group(1).strip() if md else None
            # task 字段通常在文件之前，这里从整段里兜一下
            if not taskid:
                m2 = re.search(rb'name="task"\r\n\r\n([^\r]+)', raw)
                taskid = m2.group(1).decode("utf-8", "replace").strip() if m2 else None
            tp = need_task(taskid)
            ad = os.path.join(tp, "assets")
            os.makedirs(ad, exist_ok=True)
            fname = os.path.basename(fm.group(1))
            dst = os.path.join(ad, fname)
            if os.path.exists(dst):
                stem, ext = os.path.splitext(fname)
                dst = os.path.join(ad, f"{stem}_{S.slug_time()}{ext}")
            with open(dst, "wb") as f:
                f.write(data.rstrip(b"\r\n"))
            return self._json({"ok": True, "name": os.path.basename(dst),
                               "size": os.path.getsize(dst),
                               "assets": assets_payload(tp)})
        return self._err(400, "没收到文件")

    def _save_text_input(self, tp, body):
        """素材文本输入 = 先逐字原文留档（用户铁律），旧档留 .bak。"""
        text = (body.get("text") or "")
        if not text.strip():
            return self._err(400, "内容为空")
        kind = body.get("kind") or "brief"
        target = {"brief": "brief.md", "transcript": "transcript.md",
                  "script_input": "script_input.md"}.get(kind, "input.txt")
        fp = os.path.join(tp, target)
        if os.path.exists(fp):
            os.replace(fp, fp + ".bak")
        with open(fp, "w", encoding="utf-8") as f:
            f.write(text if text.endswith("\n") else text + "\n")
        with open(os.path.join(tp, "input_history.jsonl"), "a", encoding="utf-8") as f:
            f.write(json.dumps({"at": S.now(), "kind": kind, "chars": len(text),
                                "file": target}, ensure_ascii=False) + "\n")
        return self._json({"ok": True, "file": target, "chars": len(text),
                           "assets": assets_payload(tp)})

    def _channel_use(self, body):
        """切渠道：只改 endpoint，key 各自保留，切回来还在。"""
        import channels as CH
        cid = body.get("id") or ""
        try:
            CH.set_current(cid)
        except Exception as e:
            return self._err(400, str(e))
        return self._json({"ok": True, **_channels_payload(), "models": models_payload()})

    def _channel_endpoint(self, body):
        """手改当前渠道的地址。传空 url 或不传 = 恢复该渠道出厂默认。"""
        import channels as CH
        cid = body.get("id") or ""
        url = (body.get("url") or "").strip()
        try:
            if not url:
                dft = CH.BY_ID[cid]["endpoint"] if cid in CH.BY_ID else ""
                if not dft:
                    return self._err(400, "没有这个渠道：" + cid)
                r = CH.set_endpoint(cid, dft)
                S.log_event("info", "channel_endpoint", f"{cid} 恢复默认地址", {"endpoint": dft})
            else:
                r = CH.set_endpoint(cid, url)
                S.log_event("info", "channel_endpoint", f"{cid} 地址改为 {r['endpoint']}",
                            {"is_default": r["is_default"]})
        except Exception as e:
            return self._err(400, str(e))
        return self._json({"ok": True, **r, **CH.endpoint_of(cid),
                           **_channels_payload(), "models": models_payload()})

    def _channel_key(self, body):
        cid = body.get("id") or ""
        key = (body.get("key") or "").strip()
        import channels as CH
        if cid not in CH.BY_ID:
            return self._err(400, "没有这个渠道：" + cid)
        if not key:
            return self._err(400, "key 为空")
        if len(key) < 8 or " " in key or "\n" in key:
            return self._err(400, "key 格式不对（检查有没有带空格或换行）")
        r = CH.write_key(cid, key)
        return self._json({"ok": True, **r, **_channels_payload()})

    def _channel_test(self, body):
        """连通性测试：只验 key+endpoint+模型名是否匹配，不动配置。"""
        import channels as CH
        r = CH.test(body.get("id") or "", body.get("model") or "")
        S.log_event("info" if r.get("ok") else "warn", "channel_test",
                    (body.get("id") or "") + " → " + ("通" if r.get("ok") else "不通"),
                    {"model": r.get("model"), "status": r.get("status")})
        return self._json(r)

    # ── 配音（形态③）───────────────────────────────────
    # 为什么 key 不在这里单独配：用户明确要求「直接配置这个和大模型的 key 一致」。
    # 所以这里只读 key 状态、不提供第二个 key 输入框 —— 少一个配置项就少一处配错。
    def _tts_state(self):
        from ai import tts as T
        try:
            key = T._key()
        except Exception as e:
            key, err = "", str(e)
        cfgp = os.path.join(ROOT, "config", "ai.json")
        cfg = _read_json(cfgp, {}) or {}
        v = cfg.get("tts") or {}
        return self._json({
            "ok": True,
            "has_key": bool(key),
            "masked": (key[:4] + "…" + key[-4:]) if len(key) > 8 else "",
            "voices": T.VOICES,
            "default_voice": T.DEFAULT_VOICE,
            "voice": v.get("voice") or T.DEFAULT_VOICE,
            "speed": v.get("speed") or 1.0,
            "endpoint": T.TTS_URL,
            "resource_id": T.RESOURCE_ID,
            "price_note": "约 ¥3/万字符，按字符（含标点空格）计费",
            "note": "和大模型共用同一把 Agent Plan key，在「模型·Key」里配",
        })

    def _tts_test(self, body):
        """测一句：只合 6 个字，花不到 ¥0.01。真出声，不是只 ping 接口。"""
        from ai import tts as T
        try:
            d = os.path.join(ROOT, "_t", "ttstest")
            os.makedirs(d, exist_ok=True)
            out = os.path.join(d, "ui_test.mp3")
            r = T.synth("落剪配音测试", out,
                        voice=body.get("voice") or "", speed=float(body.get("speed") or 1))
            return self._json({"ok": True, "chars": r["chars"],
                               "url": "/_t/ttstest/ui_test.mp3"})
        except Exception as e:
            return self._json({"ok": False, "error": str(e)[:300]})

    def _tts_voiceover(self, body):
        """给当前任务生成整条配音，并按真实语速回写 cut.json 的时间轴。

        这是形态③（只有文案）的核心动作：先配音，再定时间轴。
        反过来的话，配音念不完或念完还剩空白，字幕和声音永远对不上。
        """
        from ai import voiceover as VO
        tp = need_task(body.get("task"))
        cutp = os.path.join(tp, "cut.json")
        if not os.path.exists(cutp):
            return self._err(400, "还没有 cut.json（编排还没跑）")
        cut = _read_json(cutp, {}) or {}
        segs = cut.get("segments") or []
        if not segs:
            return self._err(400, "cut.json 里没有段落")
        events = []
        r = VO.build(tp, segs,
                     voice=body.get("voice") or "",
                     speed=float(body.get("speed") or 1),
                     emit=lambda k, d=None: events.append({"kind": k, **(d or {})}))
        S.log_event("info", "tts", f"配音完成 {r['total']:.1f}s / {len(segs)} 段",
                    {"chars": r["chars"]})
        return self._json({"ok": True, "result": r, "events": events,
                           "url": "/t/" + os.path.basename(tp) + "/voice/voiceover.mp3"})

    def _save_models(self, body):
        cfgp = os.path.join(ROOT, "config", "ai.json")
        cfg = _read_json(cfgp, {}) or {}
        if body.get("endpoint"):
            cfg["endpoint"] = body["endpoint"]
        if body.get("timeout"):
            try:
                cfg["timeout"] = int(body["timeout"])
            except Exception:
                pass
        stages = cfg.get("stages") or {}
        for st in (body.get("stages") or []):
            k = st.get("stage")
            if k in stages:
                if st.get("model"):
                    stages[k]["model"] = st["model"]
                if st.get("temperature") is not None:
                    try:
                        stages[k]["temperature"] = float(st["temperature"])
                    except Exception:
                        pass
        cfg["stages"] = stages
        S.write_json(cfgp, cfg)
        return self._json({"ok": True, "models": models_payload()})

    def _apply_preset(self, preset):
        cfgp = os.path.join(ROOT, "config", "ai.json")
        cfg = _read_json(cfgp, {}) or {}
        p = (cfg.get("presets") or {}).get(preset)
        if not p:
            return self._err(404, "没有这个预设")
        for k, v in p.items():
            if k.startswith("_"):
                continue
            if k in (cfg.get("stages") or {}):
                cfg["stages"][k]["model"] = v
        S.write_json(cfgp, cfg)
        return self._json({"ok": True, "models": models_payload()})

    def _save_key(self, body):
        """key 只写文件，永不回显内容。写前备份旧文件。"""
        key = (body.get("key") or "").strip()
        if not key:
            return self._err(400, "key 为空")
        if len(key) < 8 or " " in key or "\n" in key:
            return self._err(400, "key 格式不对")
        kp = os.path.join(ROOT, "config", "ark.key")
        os.makedirs(os.path.dirname(kp), exist_ok=True)
        if os.path.exists(kp):
            shutil.copy2(kp, kp + ".bak")
        with open(kp, "w", encoding="utf-8") as f:
            f.write(key)
        cfgp = os.path.join(ROOT, "config", "ai.json")
        cfg = _read_json(cfgp, {}) or {}
        cfg["key_ref"] = "file:config/ark.key"
        if body.get("endpoint"):
            cfg["endpoint"] = body["endpoint"]
        S.write_json(cfgp, cfg)
        try:
            from ai import llm as L
            L._key_of("file:config/ark.key")
        except Exception as e:
            return self._json({"ok": False, "error": str(e)[:120]}, 400)
        return self._json({"ok": True, "masked": key[:4] + "…" + key[-4:],
                           "len": len(key), "models": models_payload()})

    # ── 直连动作：渲染 / 自检 不经对话（界面上有按钮就该能直接按）──
    def _act_start(self, body):
        act = body.get("act") or ""
        if act not in ("render", "check", "arrange_preview", "distill", "reverse",
                       "distill_link", "reverse_link", "rough", "auto"):
            return self._err(400, "未知动作：" + act)
        # 投喂类动作先同步校验：链接或本地视频，二选一，都没有就立刻报
        # （2026-11-24 加本地视频：对标片早就躺在硬盘里的，不该逼人再传一次抖音）
        if act in ("distill_link", "reverse_link"):
            if not (body.get("link") or "").strip() and not (body.get("video") or "").strip():
                return self._err(400, "先给来源：抖音分享链接，或者选一个本地视频文件")
        jid = "job_" + S.slug_time()
        j = {"id": jid, "act": act, "state": "run", "log": [],
             "t0": body.get("t0"), "t1": body.get("t1"), "started": S.now()}
        _JOBS[jid] = j
        th = threading.Thread(target=_run_act, args=(jid, act, body), daemon=True)
        th.start()
        return self._json({"ok": True, "job": jid})

    def _oss_prompt(self, body):
        """一键生成给别人 Agent 用的安装提示词（自包含，可整段粘贴）。"""
        o = S.get_oss()
        ids = body.get("ids") or ([body.get("id")] if body.get("id") else [])
        sel = [x for x in o if x["id"] in ids] if ids else o
        if not sel:
            return self._err(404, "没有可选项目")
        root = S.get_settings()["storage_root"]
        lines = ["你是我的开发环境搭建助手。请按下面清单在本机安装这些开源项目，"
                 "装完逐个验证能跑起来，并把实际安装路径回报给我。", "",
                 "## 落点", f"统一装到 `{root}` 同级的独立目录，"
                 "每个项目一个子目录，不要写进系统目录。", "", "## 清单"]
        for i, x in enumerate(sel, 1):
            lines.append(f"{i}. **{x.get('name') or x['id']}**")
            if x.get("repo"):
                lines.append(f"   - 仓库 / 来源: {x['repo']}")
            if x.get("version"):
                lines.append(f"   - 版本 / 分支: {x['version']}")
            if x.get("install_dir"):
                lines.append(f"   - 目标目录: `{x['install_dir']}`")
            if x.get("license"):
                lines.append(f"   - 许可: {x['license']}")
            if x.get("note"):
                lines.append(f"   - 备注: {x['note']}")
        lines += ["", "## 纪律",
                  "- 只在这个落点内操作，不动系统目录、不 sudo 覆盖系统包",
                  "- 依赖冲突就在项目内建虚拟环境，不污染全局",
                  "- 装完输出表格：项目 / 版本号 / 可执行入口 / 占用体积 / 自检结果", ""]
        text = "\n".join(lines)
        dp = os.path.join(S.DATA, "oss_prompts")
        os.makedirs(dp, exist_ok=True)
        fp = os.path.join(dp, f"install_{S.slug_time()}.md")
        with open(fp, "w", encoding="utf-8") as f:
            f.write(text)
        return self._json({"ok": True, "prompt": text, "count": len(sel), "saved": fp})

    def _oss_bundle(self, body):
        """把清单（含安装目录/版本/许可）打成可随软件分发的 manifest。"""
        o = S.get_oss()
        ids = body.get("ids") or []
        sel = [x for x in o if (not ids or x["id"] in ids)]
        manifest = {
            "_note": "工作台开源依赖清单，随软件升级分发；对方 Agent 读它即可复刻环境。",
            "generated": S.now(),
            "storage_root": S.get_settings()["storage_root"],
            "items": [{k: x.get(k) for k in
                       ("id", "name", "repo", "version", "install_dir", "license",
                        "bundled", "note")} for x in sel],
        }
        op = os.path.join(ROOT, "oss_manifest.json")
        S.write_json(op, manifest)
        return self._json({"ok": True, "path": op, "manifest": manifest})

    # ── /api/chat：brain 事件流 → SSE ──
    def _chat_sse(self, body: dict):
        from ai.brain import Brain
        text = (body.get("text") or "").strip()
        # 对话贴图（2026-11-26）：可以只发图不打字——总调度看图理解需求
        images = []
        for ip in (body.get("images") or []):
            ip = str(ip or "").strip()
            if not ip:
                continue
            ext = os.path.splitext(ip)[1].lower().lstrip(".")
            if ext not in ("png", "jpg", "jpeg", "gif", "webp"):
                continue
            # 只收上传口刚落盘的图片（assets/chat 或 data/chat），别把任意路径当附件读
            if not (os.path.isfile(ip) and
                    (os.sep + "assets" + os.sep + "chat" + os.sep in ip
                     or os.sep + "data" + os.sep + "chat" + os.sep in ip)):
                continue
            images.append(ip)
        if not text and not images:
            return self._err(400, "text is empty")

        # 前端可以把「用户当前看的任务」带上来（body.task）。
        # 为什么不只靠服务端 PROJECT：PROJECT 是全局的，开两个窗口或在别处切过任务，
        # 对话就会落到另一个任务上，产物也会落错目录。带上就以它为准。
        tid_hint = (body.get("task") or "").strip()
        if tid_hint:
            for t in S.get_tasks():
                if t.get("id") == tid_hint and os.path.isdir(t.get("path") or ""):
                    if t["path"] != PROJECT:
                        set_project(t["path"])
                    break

        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Connection", "close")
        self.send_header("X-Accel-Buffering", "no")
        self.end_headers()

        acc = {"prompt": 0, "completion": 0, "final": {}}
        _t0 = time.time()
        S.log_event("info", "chat:run", f"开始处理：{text[:60]}")
        try:
            # 没有当前任务时：**对话即工作起点**，但要分清「提问」和「开工」。
            #
            # 2026-11-23 用户报的 bug：只是问了一句「现在能干什么」，
            # 结果自动建出一个叫「现在能干什么」的任务，还带一句需求原文，
            # 看着像谁乱塞的东西 —— 根因就是这里把**任意第一句话**当成了任务名。
            #
            # 现在的规矩：只有用户表达了「要开工」的意图才建任务；
            # 纯提问（干嘛/怎么用/有哪些）不建，直接答。
            # 真建的时候任务名也要是人能看懂的名字，不是把问句原样抄上去。
            if not PROJECT or not os.path.isdir(PROJECT):
                if _wants_to_start(text):
                    name = _task_name_from(text)
                    m = S.create_task(name, "由对话自动建立（当时没有当前任务）")
                    set_project(m["path"])
                    S.log_event("info", "chat:autotask", "无任务时自动建立：" + m["id"])
                    say = {"kind": "say",
                           "text": f"（当前没有任务，已自动建了一个：{name}。后续产物都会落在它下面。）"}
                    self.wfile.write(("data: " + json.dumps(say, ensure_ascii=False) + "\n\n").encode("utf-8"))
                    self.wfile.flush()
                else:
                    # 只是提问：不建任务，告诉它没有任务上下文，先当答疑答
                    say = {"kind": "say",
                           "text": "（现在没有任务，这句话当答疑处理，不建任务。"
                                   "要开工就说「做一条关于××的片子」。）"}
                    self.wfile.write(("data: " + json.dumps(say, ensure_ascii=False) + "\n\n").encode("utf-8"))
                    self.wfile.flush()

            brain = Brain(PROJECT)
            # 2026-11-27 他拍板：对话面板归属——前端把当前面板带上来，
            # 落盘按面板隔离，功能面板的对话不进任务记忆（brain._load_chat 已过滤）
            panel = (str(body.get("panel") or "").strip() or "work")[:24]
            for ev in brain.run(text, images=images, panel=panel):
                if ev.get("kind") == "cost":
                    m = re.search(r"(\d+)\D+(\d+)", str(ev.get("text") or ""))
                    if m:
                        acc["prompt"] += int(m.group(1))
                        acc["completion"] += int(m.group(2))
                if ev.get("kind") == "final":
                    acc["final"] = ev
                self.wfile.write(f"data: {json.dumps(ev, ensure_ascii=False)}\n\n".encode("utf-8"))
                self.wfile.flush()
            self.wfile.write(b"data: {\"kind\": \"end\"}\n\n")
            self.wfile.flush()
            self._log_usage(acc, text, brain=brain)
            S.log_event("info", "chat:run",
                        f"正常收尾 {time.time()-_t0:.0f}s（prompt {acc.get('prompt',0)} / completion {acc.get('completion',0)}）")
        except Exception as e:
            import traceback
            S.log_event("error", "chat:sse",
                        f"对话流异常中断 {type(e).__name__}: {e}（{_t0:.0f} 起 {time.time()-_t0:.0f}s）",
                        {"trace": traceback.format_exc()[-2000:]})
            try:
                msg = json.dumps({"kind": "step", "step": "dispatch",
                                  "state": "fail", "error": str(e)[:300]},
                                 ensure_ascii=False)
                self.wfile.write(f"data: {msg}\n\n".encode("utf-8"))
                self.wfile.write(b"data: {\"kind\": \"end\"}\n\n")
                self.wfile.flush()
            except Exception:
                pass

    def _log_usage(self, acc, text, brain=None):
        try:
            os.makedirs(S.DATA, exist_ok=True)
            fin = acc.get("final") or {}
            # ★ 2026-11-24 22:40：带上模型名，概览才能按模型拆 token。
            #   也带上每片的口播时长，用来算「每分钟片子花多少 token」。
            models = []
            for u in (getattr(brain, "usage_all", None) or []):
                m = u.get("_model")
                if m and m not in models:
                    models.append(m)
            rec = {"at": S.now(), "task": os.path.basename(PROJECT or ""),
                   "prompt": acc.get("prompt", 0), "completion": acc.get("completion", 0),
                   "model": ",".join(models),
                   "total_sec": fin.get("total"), "segs": fin.get("seg_n"),
                   "check": fin.get("check"), "req": text[:80]}
            with open(os.path.join(S.DATA, "usage.jsonl"), "a", encoding="utf-8") as f:
                f.write(json.dumps(rec, ensure_ascii=False) + "\n")
        except Exception:
            pass


def main():
    global PORT
    import argparse
    ap = argparse.ArgumentParser(description="落剪 LuoJian · 口播剪辑工作台")
    ap.add_argument("--project", default="", help="任务目录（不传则用最近任务或新建）")
    ap.add_argument("--port", type=int, default=7878)
    ap.add_argument("--no-open", action="store_true")
    a = ap.parse_args()

    S._ensure()
    if a.project:
        p = os.path.abspath(a.project)
        if not os.path.isdir(p):
            raise SystemExit("项目目录不存在：" + p)
    else:
        tasks = S.get_tasks()
        p = tasks[-1]["path"] if (tasks and os.path.isdir(tasks[-1]["path"])) else ""
        # 没有任务就**保持为空**，不自动新建。
        # 用户定的：开机该停在概览，没任务也是一种正常状态；
        # 自动补一个「未命名任务」等于永远删不掉最后一个，是 bug 不是保护。
    set_project(p or None)
    PORT = a.port

    if p and os.path.basename(p) not in [t["id"] for t in S.get_tasks()]:
        S.create_task(os.path.basename(p), "外部目录，已登记")

    srv = ThreadingHTTPServer(("127.0.0.1", PORT), Handler)
    url = f"http://127.0.0.1:{PORT}/"
    print(f"落剪 LuoJian 已启动: {url}")
    print(f"任务: {PROJECT}")
    print("Ctrl+C 退出")
    if not a.no_open:
        threading.Timer(0.6, lambda: webbrowser.open(url)).start()
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        print("\n已退出")


if __name__ == "__main__":
    main()
