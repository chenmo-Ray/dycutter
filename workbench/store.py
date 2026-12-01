"""workbench/store.py —— 工作台的持久化层（零第三方依赖）

为什么单独一层：
  界面上每个板块（任务/素材/能力/开源项目/设置）都要有自己的数据，
  如果全塞进 server.py，接口和存取会混成一团。这里只管「读/写/放回收站」，
  不碰 HTTP，不改业务字段含义。

铁律对齐：
  - 删除一律搬进 _trash/（rename），不物理删。用户规定「只移不删、必须可还原」，
    沙箱也会拦批量 os.remove（≥50/轮 直接 SystemExit）。
  - 写文件先写 .tmp 再 os.replace，避免半截 JSON 把界面搞崩。
"""

import json
import os
import re
import shutil
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
DATA = os.path.join(HERE, "data")
TRASH = os.path.join(HERE, "_trash")

SETTINGS_FILE = os.path.join(DATA, "settings.json")
TASKS_FILE = os.path.join(DATA, "tasks.json")
OSS_FILE = os.path.join(DATA, "oss.json")
MOUNT_FILE = os.path.join(DATA, "mounts.json")   # 素材挂载区：多个素材文件夹
STYLE_FILE = os.path.join(DATA, "styles.json")   # 风格库：蒸馏出的文案规则/动效库按风格归类 + 挂载开关
PUB_FILE = os.path.join(DATA, "publish.json")    # 发布台账：抖音/视频号发过的片子 + 平台数据
PLAN_FILE = os.path.join(DATA, "plan.json")      # 每日工作计划 + 未完成任务
PART_FILE = os.path.join(DATA, "parts.json")     # 零件库：可复用的原子零件（动效/版式）
SCRIPT_FILE = os.path.join(DATA, "script_lib.json")  # 文案规则库：独立于剪辑风格，专服务脚本生成
RUNTIME_LOG = os.path.join(DATA, "runtime.log")  # 运行时监测日志：出错/异常都记这里，供外部排查
CAP_FILE = os.path.join(DATA, "capabilities.json")
AI_CONFIG = os.path.join(ROOT, "config", "ai.json")

def _default_storage_root():
    r"""新建任务的默认落点。

    优先级：
      ① 安装向导写的 config/paths.json → data_dir\_tasks
      ② 项目根 _tasks（开发机直接跑的样子）

    为什么要有第①条：程序装上后本体在 %LOCALAPPDATA%\\LuoJian，
    但用户的片子和素材绝不能跟程序混在一起——重装、升级、卸载都在程序目录动刀。
    安装向导会让用户单独选一个「项目文件夹」，写进 paths.json，这里读回来。
    """
    p = os.path.join(ROOT, "config", "paths.json")
    try:
        with open(p, encoding="utf-8") as f:
            d = ((json.load(f) or {}).get("data_dir") or "").strip()
        if d:
            return os.path.join(d, "_tasks")
    except Exception:
        pass                      # 没有 / 坏了 / 没权限，都退回项目根，不许启动失败
    return os.path.join(ROOT, "_tasks")


def _data_anchor():
    r"""四类存储（成片/过程/反拆/库）的默认落点锚点。

    ★ 他拍板（2026-11-26）：首次安装**必须有默认位置**——就放软件本体所在
      目录里面；选择按钮只是给想改位置的人留的口子，没需求就用默认。
      「空=随任务目录」这种含糊兜底废掉，否则新用户根本不知道东西存哪了。

    安装版带 config/paths.json 时随安装向导选的数据目录走（程序目录重装
    会在 %LOCALAPPDATA% 动刀，见 _default_storage_root 的说明）；
    开发/便携版没有 paths.json，锚点就是软件本体目录（dycutter/）。
    """
    p = os.path.join(ROOT, "config", "paths.json")
    try:
        with open(p, encoding="utf-8") as f:
            d = ((json.load(f) or {}).get("data_dir") or "").strip()
        if d:
            return d
    except Exception:
        pass
    return ROOT


# key → 软件锚点下的默认子目录。_feed/library 沿用历史内置位置（已有效），
# _films/_work 是新固定名：以前空=散在任务目录里，现在统一收进软件本体。
DIR_DEFAULT_SUBDIRS = {
    "films_dir": "_films",     # 成片副本根（下分 <任务名>/）
    "work_dir": "_work",       # 过程文件根（下分 <任务名>/_review 等）
    "feed_dir": "_feed",       # 反拆下载/帧/文案
    "library_dir": "library",  # 库与素材
}


def _default_dir(key: str) -> str:
    return os.path.join(_data_anchor(), DIR_DEFAULT_SUBDIRS[key])


DEFAULT_SETTINGS = {
    "_note": "全局软件设置。storage_root 是新建任务的默认落点；"
             "films_dir=成片副本落点；work_dir=过程文件根（评审/补参等大产物）；"
             "feed_dir=反拆产物根（下载视频/帧/文案）；library_dir=库根（保存后点迁移搬存量，junction 不断链）。"
             "★ 四类存储出厂即有默认值（软件本体目录下），清空也会自动兜回默认——不允许「没有默认位置」。",
    "storage_root": _default_storage_root(),
    "films_dir": _default_dir("films_dir"),
    "work_dir": _default_dir("work_dir"),
    "feed_dir": _default_dir("feed_dir"),
    "library_dir": _default_dir("library_dir"),
    "default_preset": "quality",
    "auto_preview": True,
    "confirm_before_render": False,
    "keep_trash": 3,
    "editor_port": 7878,
    # S10 剪映草稿导出：空=自动探测剪映默认草稿目录，探测不到落任务
    # 目录 _jianying/（ai/jianying.py 三级兜底）。不进 DIR_DEFAULT_SUBDIRS
    # ——探测失败不许写死假路径冒充有效位置。
    "jianying_draft_dir": "",
}


def dir_setting(key: str, *join):
    """取一个目录类设置的**生效路径**：设了就用用户的，没设回内置默认。

    返回 None 表示"沿用内置位置，调用方按原逻辑走"。
    用户目录不存在会自动创建（写动作发生时才真正用到）。
    """
    p = (get_settings().get(key) or "").strip()
    if not p or not os.path.isabs(p):
        return None
    os.makedirs(p, exist_ok=True)
    return os.path.join(p, *join) if join else p


def _ensure():
    for d in (DATA, TRASH):
        os.makedirs(d, exist_ok=True)


def read_json(path, default=None):
    if not os.path.exists(path):
        return default
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        # 坏文件不吞掉整块功能：留 .bad 副本再从默认起
        try:
            shutil.copy2(path, path + ".bad")
        except Exception:
            pass
        return default


def write_json(path, obj):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=1)
    os.replace(tmp, path)


def slug_time():
    return time.strftime("%Y%m%d_%H%M%S")


def now():
    return time.strftime("%Y-%m-%d %H:%M:%S")


def trash(path, tag=""):
    """把文件/目录搬进 _trash/<时间戳>_<名>，返回新路径。绝不物理删。"""
    _ensure()
    if not os.path.exists(path):
        return None
    name = os.path.basename(path.rstrip("/\\")) or "item"
    dst = os.path.join(TRASH, f"{slug_time()}{('_' + tag) if tag else ''}_{name}")
    shutil.move(path, dst)          # move 不计数，不触发 safe-delete
    return dst


# ── 全局设置 ──

def get_settings():
    s = read_json(SETTINGS_FILE, None) or {}
    out = dict(DEFAULT_SETTINGS)
    out.update({k: v for k, v in s.items() if k != "_note"})
    # 四类存储一定有默认值（2026-11-26 他拍板）：老 settings.json 里存的空串
    # （旧版「空=随任务目录」遗留）也兜回软件本体默认，新装用户开箱即有位置。
    # 兜回结果写回盘，UI 上看到的就是真实生效路径，不再是空输入框。
    changed = False
    for k in DIR_DEFAULT_SUBDIRS:
        v = out.get(k)
        if not (isinstance(v, str) and v.strip() and os.path.isabs(v.strip())):
            out[k] = _default_dir(k)
            if k in s and s.get(k) != out[k]:
                changed = True
    if s and (changed or any(k not in s for k in DIR_DEFAULT_SUBDIRS)):
        merged = {k: v for k, v in s.items() if k != "_note"}
        merged.update({k: out[k] for k in DIR_DEFAULT_SUBDIRS})
        write_json(SETTINGS_FILE, merged)
    return out


def save_settings(patch: dict):
    cur = get_settings()
    cur.update({k: v for k, v in (patch or {}).items() if k != "_note"})
    write_json(SETTINGS_FILE, cur)
    return cur


# ── 任务 ──
# 一个任务 = 一个项目目录（里面是 cut.json / 素材 / 成片）。
# tasks.json 只是索引，目录才是真相：索引丢了能靠扫目录重建。

# voice：这一期的音轨来源。三种形态靠它区分，别再靠"有没有视频文件"猜：
#   ""          有人像视频，音轨在视频里（形态①）
#   "user"      用户上传/挂载的音频当音轨（形态②）
#   "tts"       没有音轨，用 TTS 合成（形态③）
#   "assets/xxx.mp3"  显式指定某个音频文件
TASK_FIELDS = ("id", "name", "path", "status", "created", "updated", "note", "preset",
               "route", "topic", "audience", "angle", "stage", "voice")

def get_tasks():
    t = read_json(TASKS_FILE, None)
    if not isinstance(t, list):
        t = _rebuild_tasks()
        write_json(TASKS_FILE, t)
        return t
    # 自愈：早期版本写进过 path=null 的脏行。按 id 在 storage_root 下找回目录；
    # 找不回来又不在项目根里的，丢弃（索引可以少，不能假）。
    root = get_settings()["storage_root"]
    fixed = []
    for row in t:
        if not isinstance(row, dict):
            continue
        p = row.get("path") or ""
        if not (p and os.path.isdir(p)):
            cand = os.path.join(root, row.get("id") or "")
            if os.path.isdir(cand):
                row["path"] = cand
            else:
                continue
        fixed.append({k: row.get(k) for k in TASK_FIELDS})
    if fixed != t:
        write_json(TASKS_FILE, fixed)
    return fixed


def _rebuild_tasks():
    """索引丢失时按 storage_root 扫目录重建，不让「任务全没了」发生。"""
    root = get_settings()["storage_root"]
    out = []
    if not os.path.isdir(root):
        return out
    for name in sorted(os.listdir(root)):
        p = os.path.join(root, name)
        if not os.path.isdir(p) or name.startswith("_"):
            continue
        meta = read_json(os.path.join(p, "task.json"), {}) or {}
        st = meta.get("status") or ("done" if os.path.exists(os.path.join(p, "cut.json")) else "draft")
        out.append({"id": name, "name": meta.get("name") or name, "path": p,
                    "status": st, "created": meta.get("created") or "",
                    "updated": meta.get("updated") or "",
                    "note": meta.get("note") or "", "preset": meta.get("preset") or "",
                    "route": meta.get("route") or "clip",
                    "voice": meta.get("voice") or ""})
    return out


def save_tasks(t):
    write_json(TASKS_FILE, t)


def create_task(name, note="", preset="", topic=None, route="clip"):
    """建任务。

    注意流程方向（用户定的，2026-11-23）：
      真实生产是「选题 → 文案 → 素材 → 编排 → 渲染 → 自检 → 发布」，
      **不是从素材开始**。素材是第 3 步，而且可以缺（纯代码/图文片不需要）。
      所以建任务时就把选题要素落进 brief.md，后面 AI 写稿才有依据，
      不至于「先要素材、没素材就卡住」。
    """
    root = get_settings()["storage_root"]
    os.makedirs(root, exist_ok=True)
    base = "task_" + slug_time()
    tid, i = base, 1
    while os.path.exists(os.path.join(root, tid)):
        i += 1
        tid = f"{base}_{i}"
    p = os.path.join(root, tid)
    os.makedirs(os.path.join(p, "assets"), exist_ok=True)
    topic = topic or {}
    meta = {"id": tid, "name": name or tid, "path": p, "status": "draft",
            "created": now(), "updated": now(), "note": note, "preset": preset,
            # 路线：clip=做片 / reverse=反拆对标 / distill=蒸馏风格 / scratch=临时快拆
            "route": route or "clip",
            # 选题要素：这三项决定文案怎么写，缺了写不出像样的稿
            "topic": topic.get("title", "") or "",
            "audience": topic.get("audience", "") or "",
            "angle": topic.get("angle", "") or "",
            "stage": "topic",     # 当前处在哪一步，见 STAGES_NOTE
            "voice": ""}          # 音轨来源，见 TASK_FIELDS 顶部注释
    write_json(os.path.join(p, "task.json"), meta)
    _touch_note(p, name, note, topic)
    t = get_tasks()
    t.append({k: meta.get(k) for k in TASK_FIELDS})
    save_tasks(t)
    return meta


# 生产链路的七步。顺序是硬约束：前一步没产出，后一步没依据。
STAGES_NOTE = [
    ("topic", "选题", "定选题 + 目标观众 + 讲的角度。没有这一步，后面全是瞎写。"),
    ("script", "文案", "把选题写成口播稿。这一步出的稿决定成片质量上限。"),
    ("material", "素材", "拍或找素材。**可以缺**：纯代码/图文片不需要真人素材。"),
    ("arrange", "编排", "稿子 + 素材 → 每段用什么版式、放哪。"),
    ("render", "渲染", "代码逐帧算，出成片。"),
    ("check", "自检", "闪帧/黑屏/文字重叠/安全框/卡点，逐秒过一遍。"),
    ("publish", "发布", "出片发平台，数据回流做复盘。"),
]


def _touch_note(p, name, note, topic=None):
    f = os.path.join(p, "brief.md")
    if os.path.exists(f):
        return
    topic = topic or {}
    with open(f, "w", encoding="utf-8") as fh:
        fh.write(f"# {name}\n\n- 建立：{now()}\n")
        if topic.get("title"):
            fh.write(f"- 选题：{topic['title']}\n")
        if topic.get("audience"):
            fh.write(f"- 目标观众：{topic['audience']}\n")
        if topic.get("angle"):
            fh.write(f"- 讲的角度：{topic['angle']}\n")
        fh.write("\n## 需求原文\n\n")
        fh.write(f"> {note or '（未填写）'}\n")
        fh.write("\n## 生产链路（前一步没产出，后一步没依据）\n\n")
        for i, (k, label, why) in enumerate(STAGES_NOTE, 1):
            mark = " ←当前" if k == (topic.get("stage") or "topic") else ""
            fh.write(f"{i}. **{label}**：{why}{mark}\n")


def update_task(tid, patch: dict):
    t = get_tasks()
    for row in t:
        if row["id"] == tid:
            row.update({k: v for k, v in (patch or {}).items() if k in TASK_FIELDS})
            row["updated"] = now()
            meta_p = os.path.join(row["path"], "task.json")
            if os.path.isdir(row["path"]):
                m = read_json(meta_p, {}) or {}
                m.update({k: row[k] for k in TASK_FIELDS})
                write_json(meta_p, m)
            save_tasks(t)
            return row
    return None


def delete_task(tid, keep_dir=False):
    """删除 = 索引里移除 + 目录搬进 _trash。目录可还原。"""
    t = get_tasks()
    hit = next((r for r in t if r["id"] == tid), None)
    if not hit:
        return None
    moved = None
    if not keep_dir and os.path.isdir(hit["path"]):
        moved = trash(hit["path"], "task")
    t = [r for r in t if r["id"] != tid]
    save_tasks(t)
    return {"removed": hit, "trashed_to": moved}


# ── 开源项目登记表 ──

def get_oss():
    o = read_json(OSS_FILE, None)
    if not isinstance(o, list):
        o = []
        write_json(OSS_FILE, o)
    return o


def save_oss(o):
    write_json(OSS_FILE, o)


# ── 素材挂载区：挂载多个素材文件夹 ──
# 设计：只记路径 + 别名，不复制素材。渲染/扫描时扫这些目录拼素材池。
# 挂载不等于信任：列目录时只读，绝不删改外部目录里的东西。

def get_mounts():
    m = read_json(MOUNT_FILE, None)
    if not isinstance(m, list):
        m = []
        write_json(MOUNT_FILE, m)
    return m


def save_mounts(m):
    write_json(MOUNT_FILE, m)


def add_mount(path, alias=""):
    path = os.path.abspath(path)
    if not os.path.isdir(path):
        raise ValueError("目录不存在：" + path)
    m = get_mounts()
    if any(os.path.normcase(x["path"]) == os.path.normcase(path) for x in m):
        raise ValueError("这个目录已经挂载过了")
    # id 用短字符串：Python hash() 会产出 64 位整数，传到 JS 会丢精度（4000 变 8000）
    import hashlib
    sid = "md_" + hashlib.md5(os.path.normcase(path).encode("utf-8")).hexdigest()[:10]
    item = {"path": path, "alias": alias or os.path.basename(path) or path,
            "added": now(), "id": sid}
    m.append(item)
    save_mounts(m)
    return item


def remove_mount(mid):
    m = get_mounts()
    hit = next((x for x in m if str(x.get("id")) == str(mid)), None)
    if not hit:
        return {"removed": None}
    m = [x for x in m if str(x.get("id")) != str(mid)]
    save_mounts(m)
    return {"removed": hit}


# ── 风格库：蒸馏/反拆产出的规则与代码，按风格归类 + 可挂载 ──
# 一个"风格"= 一套可复用的视觉与文案规范（如"财经口播·硬核蓝"）。
# 挂载中的风格才参与编排；没挂的留在库里不干扰。

DEFAULT_STYLES = {
    "_note": "每个风格是一个可挂载的规范包：文案规则(rules/) + 动效代码(library/) + 设计变量。",
    "items": [],
    "mounted": [],
}


def get_styles():
    d = read_json(STYLE_FILE, None)
    if not isinstance(d, dict) or "items" not in d:
        d = dict(DEFAULT_STYLES)
        d["items"] = []
        d["mounted"] = []
        write_json(STYLE_FILE, d)
    return d


def save_styles(d):
    write_json(STYLE_FILE, d)


def upsert_style(sid, patch):
    """新增或更新一个风格。sid 为空则生成。"""
    d = get_styles()
    hit = next((x for x in d["items"] if x.get("id") == sid), None) if sid else None
    if hit:
        hit.update(patch)
    else:
        import uuid
        sid = sid or ("st_" + uuid.uuid4().hex[:8])
        it = {"id": sid, "mounted": False, "created": now(),
              "name": "", "desc": "", "source": "",
              "parts": [],           # ← 主要：引用零件库里的零件 id
              "rules": [], "codes": [], "sample_frames": []}
        it.update(patch)
        d["items"].append(it)
        hit = it
    save_styles(d)
    return hit


def gate_style_payload(payload):
    """闸门3（2026-11-26 P2）：入库内容必须参数化，纯形容词拒收。

    目标：库里每一条都要能直接参与渲染/编排。参数化的形态 =
      零件 id 列表 / 节奏数字（每段组件数）/ 颜色值 / 字号 / 版式规则代码 / 文案规则结构。
    「高级感」「大气」「有节奏感」这类词收进来就是空壳——挡在门外。
    """
    p = payload or {}
    problems = []
    # ① 必须带至少一类可执行参数
    has_parts = bool(p.get("parts")) or bool(p.get("distinct_parts"))
    has_rhythm = (isinstance(p.get("rhythm"), (list, dict)) and len(p.get("rhythm") or []) > 0) \
        or (isinstance(p.get("rhythm_per_segment"), list) and len(p.get("rhythm_per_segment")) > 0)
    has_codes = bool(p.get("codes"))
    has_rules = bool(p.get("rules"))
    has_params = isinstance(p.get("params"), dict) and len(p.get("params") or {}) > 0
    has_forms = isinstance(p.get("forms"), dict) and len(p.get("forms") or {}) > 0
    if not (has_parts or has_rhythm or has_codes or has_rules or has_params or has_forms):
        problems.append("没有任何可执行参数（零件id/节奏数字/代码/规则结构至少占一样）")
    # ② 描述不许是纯形容词堆砌
    desc = str(p.get("desc") or "")
    ADJ = ("高级感", "大气", "有质感", "炫酷", "好看", "漂亮", "时尚", "简约大方",
           "有节奏感", "震撼", "高级", "动感十足", "很专业")
    if desc:
        stripped = desc
        for w in ADJ:
            stripped = stripped.replace(w, "")
        stripped = re.sub(r"[\s、,，。.!！的]*", "", stripped)
        if not stripped:
            problems.append("desc 是纯形容词堆砌（" + desc[:24] + "），说不出参数就别入库")
    if problems:
        return {"ok": False, "error": "；".join(problems)}
    return {"ok": True}


def toggle_style_mount(sid, on):
    d = get_styles()
    hit = next((x for x in d["items"] if x.get("id") == sid), None)
    if hit:
        hit["mounted"] = bool(on)
        save_styles(d)
    return d


def mount_only(sid):
    """只挂这一个，其余全卸。

    ★ 为什么必须互斥：成片和画面台都按「mounted 的第一条」取皮肤。
      挂载允许并存时，反拆完新风格后旧风格还在，取到的永远是插入更早的那条
      —— 表现是「明明反拆完了、挂上了，出片还是旧皮肤」（2026-11-25 实测）。
      皮肤是单选，不是多选。
    """
    d = get_styles()
    changed = False
    for it in d["items"]:
        want = (it.get("id") == sid)
        if bool(it.get("mounted")) != want:
            it["mounted"] = want
            changed = True
    if changed:
        save_styles(d)
    return d


def mount_if_empty(sid):
    """冷启动才自动挂载：库里已经有人挂着就不抢。

    ★ 2026-11-26 他拍板：反拆/投喂/归拢一律不再悄悄抢挂载——
      之前用户把勾选取消了，下一次投喂又自动挂回去，
      表现就是「默认勾选删不掉、库里的风格取消不了」。
      现在只有库里空无一挂时才自动挂（新用户冷启动兜底），
      用户手动挂哪套永远由用户在面板上说了算。
    """
    d = get_styles()
    if not any(x.get("mounted") for x in (d.get("items") or [])):
        return mount_only(sid)
    return d


def _merge_style_assets(dst, src):
    """把 src 的规则/代码/示例帧/视频记录并进 dst，全部去重。"""
    for k in ("codes", "rules", "forms"):
        for v in (src.get(k) or []):
            if v not in dst.setdefault(k, []):
                dst[k].append(v)
    seen = set()
    for f in (dst.get("sample_frames") or []):
        u = f.get("url") if isinstance(f, dict) else f
        if u:
            seen.add(u)
    for f in (src.get("sample_frames") or []):
        u = f.get("url") if isinstance(f, dict) else f
        if u and u not in seen:
            dst.setdefault("sample_frames", []).append(
                f if isinstance(f, dict) else {"url": f})
            seen.add(u)
    for v in (src.get("videos") or []):
        if v and v not in dst.setdefault("videos", []):
            dst["videos"].append(v)


def reverse_into_author(author, task_id, name, desc, code_rel, frames_rel,
                        threshold=3, forms_rel=None):
    """同一博主的片子反拆够 threshold 条 → 归拢成一个「{博主}风格模版」。

    用户 2026-11-24 定的规矩：
      「反拆视频的时候如果用户上传同一个博主视频超过三个以上，
        那就先自动归拢到一个模版下面，模板名称 xxx（博主名）风格模版」

    为什么第 3 条就拢（不是等第 4 条）：
      等到第 4 条，前 3 条已经散成 3 张卡，还得回头手工合并一次，白折腾。
      这样第 1、2 条仍能单独看，第 3 条一到自动收口。

    `author` 为空时**不动任何已有数据**，返回 (None, 0)，由调用方走「单独建一条」的老路。

    返回 (style, merged_n)：merged_n 是这次并进去的条数（0 = 还在攒，没到条件）。
    """
    author = (author or "").strip()
    if not author:
        return None, 0

    d = get_styles()
    items = d["items"]
    tpl = next((x for x in items
                if x.get("author") == author and x.get("is_template")), None)

    this = {"name": name, "desc": desc or "（反拆产出，未写说明）",
            "codes": [code_rel] if code_rel else [],
            "rules": [], "sample_frames": list(frames_rel or []),
            "forms": list(forms_rel or []),
            "videos": [task_id] if task_id else []}

    # ① 模板已经存在 → 往里追加
    if tpl:
        _merge_style_assets(tpl, this)
        n = len(tpl.get("videos") or [])
        tpl["source"] = f"反拆自 {n} 条视频（自动归拢）"
        if not tpl.get("desc") or tpl["desc"].startswith("（反拆产出"):
            tpl["desc"] = f"{author} 的视觉风格，已归拢 {n} 条对标视频。"
        save_styles(d)
        return tpl, 1

    # ② 还没模板 → 看这个博主散着几条（被并过的就不算）
    loose = [x for x in items
             if x.get("author") == author
             and not x.get("is_template") and not x.get("merged_into")]
    vids = set(this["videos"])
    for x in loose:
        vids.update(x.get("videos") or [])
    n_total = len([v for v in vids if v])

    # ③ 攒够了 → 建模板，把散的并进来，散的标 merged_into（不删，可追查）
    if n_total >= threshold:
        import uuid
        tid = "st_" + uuid.uuid4().hex[:8]
        tpl = {"id": tid, "mounted": False, "created": now(),
               "name": author + "风格模版",
               "desc": f"{author} 的视觉风格，由 {n_total} 条对标视频自动归拢。",
               "source": f"反拆自 {n_total} 条视频（自动归拢）",
               "author": author, "is_template": True,
               "parts": [], "rules": [], "codes": [], "sample_frames": [],
               "forms": [], "videos": []}
        for x in loose:
            _merge_style_assets(tpl, x)
            x["merged_into"] = tid
            x["mounted"] = False        # 收进模板后不再单独挂载，免得同一套风格挂两遍
        _merge_style_assets(tpl, this)
        items.append(tpl)
        save_styles(d)
        return tpl, n_total

    # ④ 还没攒够 → 单独建一条，但打上 author 标记，等下条来一起收
    # author_n 记的是这个博主的**累计**条数（不只本次），
    # 提示「还差几条」必须用它，否则永远只会说「差 3-1=2 条」。
    import uuid
    it = {"id": "st_" + uuid.uuid4().hex[:8], "mounted": False, "created": now(),
          "name": name, "desc": this["desc"], "source": "",
          "author": author, "author_n": n_total, "parts": [], "rules": [],
          "codes": this["codes"], "sample_frames": this["sample_frames"],
          "forms": this.get("forms") or [], "videos": this["videos"]}
    items.append(it)
    save_styles(d)
    return it, 0


# ══════════ 发布台账（抖音/视频号数据落盘）══════════
# 平台数据是用户手动/半自动录入的：抖音和视频号都不给免费开放接口读自己账号数据，
# 官方开放平台要资质审批。所以这里做「台账 + 手动录入」，不做假数据。

DEFAULT_PUB = {"items": [], "_note": "发布台账。播放/点赞等数据靠人工回填，接口读不到。"}


def get_publish():
    d = read_json(PUB_FILE, None)
    if not isinstance(d, dict) or "items" not in d:
        d = dict(DEFAULT_PUB)
        d["items"] = []
        write_json(PUB_FILE, d)
    return d


def add_publish(item):
    d = get_publish()
    item.setdefault("id", "pub_" + slug_time())
    item.setdefault("created", now())
    item.setdefault("platform", "douyin")
    item.setdefault("title", "")
    item.setdefault("url", "")
    # ★ 2026-11-24 22:40：关联到任务 id。没有这条，就永远算不出「这条片子
    #   花了多少 token、换回多少播放」——投入产出对照表的唯一依赖。
    item.setdefault("task", "")
    item.setdefault("published_at", now()[:10])
    # 数据字段（对齐平台后台真实字段）：
    #   view 播放 / like 点赞 / comment 评论数 / share 分享 / collect 收藏 / follow 涨粉
    #   complete 完播率(%) / avg_sec 平均播放时长 / drop2s 2秒跳出率(%)
    #   followers_delta 粉丝净增 / dm 私信数 / dm_hot 私信中咨询数
    item.setdefault("stats", {})
    d["items"].append(item)
    write_json(PUB_FILE, d)
    return item


def update_publish(pid, patch):
    d = get_publish()
    hit = next((x for x in d["items"] if x.get("id") == pid), None)
    if hit:
        if isinstance(patch.get("stats"), dict):
            hit.setdefault("stats", {}).update(patch["stats"])
            patch = {k: v for k, v in patch.items() if k != "stats"}
        hit.update(patch)
        write_json(PUB_FILE, d)
    return hit


def remove_publish(pid):
    d = get_publish()
    d["items"] = [x for x in d["items"] if x.get("id") != pid]
    write_json(PUB_FILE, d)
    return d


# ══════════ 每日工作计划 + 未完成任务 ══════════

DEFAULT_PLAN = {"daily": {}, "_note": "每日计划按日期存。done=False 即未完成，跨天自动滚进「未完成」。"}


def get_plan():
    d = read_json(PLAN_FILE, None)
    if not isinstance(d, dict) or "daily" not in d:
        d = dict(DEFAULT_PLAN)
        d["daily"] = {}
        write_json(PLAN_FILE, d)
    return d


def add_plan_item(date, text):
    d = get_plan()
    day = d["daily"].setdefault(date, [])
    it = {"id": "pl_" + slug_time(), "text": text, "done": False, "created": now()}
    day.append(it)
    write_json(PLAN_FILE, d)
    return it


def set_plan_done(date, pid, done):
    d = get_plan()
    for it in d["daily"].get(date, []):
        if it.get("id") == pid:
            it["done"] = bool(done)
            it["done_at"] = now() if done else ""
    write_json(PLAN_FILE, d)
    return d


def remove_plan_item(date, pid):
    d = get_plan()
    d["daily"][date] = [x for x in d["daily"].get(date, []) if x.get("id") != pid]
    write_json(PLAN_FILE, d)
    return d


def pending_plans():
    """所有日期里没做完的，按日期升序（越早越该先补）。"""
    d = get_plan()
    out = []
    for date, items in sorted(d["daily"].items()):
        for it in items:
            if not it.get("done"):
                out.append({**it, "date": date})
    return out


# ══════════ 零件库（Parts）══════════
# 设计原则（2026-11-23 用户定的）：
#   零件是原子，不依赖风格存在。风格 = 零件的组合。
#   用户可以先攒零件，再拼风格；也可以让 AI 拼，拼完自己增删调整。
# 三类零件：
#   copy  文案零件：开场钩子、句式骨架、结构模板
#   motion 动效零件：入场、转场、数字跳动、强调
#   layout 版式零件：字幕位置、人像窗口、HUD 元素

# 零件分类（用户定的，2026-11-23）：不止动效和版式两类。
# 拆一条对标时，画面能拆出的独立维度有 8 个，每个都可以单独成为零件。
# copy 不在这里 —— 文案归 script_lib（服务脚本生成，与画面剪辑独立）。
PART_KINDS = ("motion", "layout", "color", "type", "light", "bg", "aesthetic", "sound")
PART_KIND_CN = {
    "motion": "动效",        # 入场/强调/转场/节奏
    "layout": "版式",        # 元素怎么摆、占多少
    "color": "配色",         # 主色/强调色/底色关系
    "type": "字体",          # 字号/字重/行距/字形
    "light": "打光",         # 明暗/暗角/高光/氛围
    "bg": "背景",            # 纯色/网格/纹理/实拍垫底
    "aesthetic": "审美",     # 整体调性/禁令（什么绝对不用）
    "sound": "声音",         # BGM 类型/音效/人声处理
}

# 每类零件该带什么证据 —— 界面提示用，避免拆出「高级感」这种空话
PART_EVIDENCE = {
    "motion": "代码/时长/缓动曲线 + 一张动起来的帧",
    "layout": "像素坐标/占比 + 一张版式帧",
    "color": "色值 HEX + 占比 + 一张应用帧",
    "type": "字号 px/%H、字重 + 一张文字特写帧",
    "light": "明暗分布（四角/中心亮度）+ 一张代表作帧",
    "bg": "背景类型与透明度 + 一张露底帧",
    "aesthetic": "原话里的「绝对不用什么」+ 至少 2 张对照帧",
    "sound": "BGM 风格标签/节拍密度/音效位置",
}

DEFAULT_PARTS = {"items": [], "_note": "零件库。风格从这里挑零件组合而成。"}


def get_parts():
    d = read_json(PART_FILE, None)
    if isinstance(d, dict) and "items" in d:
        return d
    # 2026-11-27 修（parts.json 被清空事故）：原来这里读到空/坏会**当场把空库写回去**——
    # 相当于一次读抖动就把整个零件库抹掉（01:35→02:34 之间 71 条就是这样没的，且无任何日志）。
    # 现在：文件存在但读不出来 → 只用内存默认值，绝不覆盖磁盘（人还能救）；文件真不存在（首次启动）
    # 才落默认空库，并大声记一笔事件，让"库被重置"这件事在 runtime.log 里可见。
    import json as _json
    exists = os.path.exists(PART_FILE)
    if exists:
        try:
            log_event("error", "parts:read",
                      "parts.json 读不出来但没有覆盖它（旧逻辑会把空库写回去=清库）。"
                      "现场文件还在，请人工检查 workbench/data/parts.json(.bad)。")
        except Exception:
            pass
        return {"items": [], "_note": "零件库。风格从这里挑零件组合而成。", "_degraded": True}
    d = dict(DEFAULT_PARTS)
    d["items"] = []
    try:
        write_json(PART_FILE, d)
        log_event("warn", "parts:boot", "parts.json 不存在，已按空库初始化（首次启动属正常）。")
    except Exception:
        pass
    return d


def save_parts(d):
    # 2026-11-27 修（清库事故保险丝）：调用方传裸 list（旧 promote 证据链就这么传的）
    # 会把 parts.json 写成裸 list，get_parts 从此读不出来 → 正式库人间蒸发。
    # 这里兜底包装，任何调用形态都不会再把库写坏。
    if isinstance(d, list):
        d = {"items": d, "_note": "零件库。风格从这里挑零件组合而成。"}
    write_json(PART_FILE, d)


def upsert_part(pid, patch):
    """新增/更新一个零件。

    用户定的零件字段（2026-11-23）：**案例图比代码重要**。
    所以 sample（案例帧）是必填的，code 是补充。
    还要标明来源是什么类型的视频、适合什么赛道/选题/视频类型 ——
    没有这三项，零件就是孤立的，选的时候不知道什么时候该用它。
    """
    d = get_parts()
    hit = next((x for x in d["items"] if x.get("id") == pid), None) if pid else None
    if hit:
        hit.update(patch)
    else:
        import uuid
        pid = pid or ("pt_" + uuid.uuid4().hex[:8])
        it = {"id": pid, "created": now(), "kind": "motion", "name": "", "desc": "",
              "code": "", "sample": [], "tags": [], "source": "",
              # ── 新增：让零件可被「按场景检索」而不是只能凭记忆 ──
              "source_kind": "",    # 来源视频类型：知识口播/软件测评/经验分享/财经解说…
              "source_repo": "",    # 具体来源（对标作者 + 视频标题 / 仓库名）
              "fit_track": [],      # 适合赛道：知识分享/软件分享/经验分享
              "fit_topic": "",      # 适合什么选题方向
              "fit_video": "",      # 适合什么视频类型（长度/形态）
              "evidence": "",       # 证据：这个零件从哪一帧/哪句话看出来的
              }
        it.update(patch)
        d["items"].append(it)
        hit = it
    save_parts(d)
    return hit


def remove_part(pid, reason="", by="ui"):
    """删零件出库。规矩（他 2026-11-27）：只移不删——先原样归档再出库。

    旧实现直接过滤掉就完事：删了就查不到、也说明不了「库里怎么少了东西」。
    现在每次出库都①原样追加到 parts_dropped_<日期>.json ②写一条运行时事件。
    """
    d = get_parts()
    hit = next((x for x in d["items"] if x.get("id") == pid), None)
    if hit is None:
        return d
    d["items"] = [x for x in d["items"] if x.get("id") != pid]
    save_parts(d)
    try:
        import json as _json, time as _t, os as _os
        _seg = _os.path.join(DATA, "parts_dropped_%s.json" % _t.strftime("%Y%m%d"))
        if _os.path.exists(_seg):
            _arch = _json.load(open(_seg, encoding="utf-8"))
        else:
            _arch = {"archived_at": _t.strftime("%Y-%m-%d %H:%M:%S"), "why": "",
                     "items": []}
        _rec = dict(hit)
        _rec["_archived_at"] = _t.strftime("%Y-%m-%d %H:%M:%S")
        _rec["_why"] = "零件出库（%s）：%s" % (by, reason or "未注明")
        _arch.setdefault("items", []).append(_rec)
        _json.dump(_arch, open(_seg, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    except Exception:
        pass
    try:
        log_event("info", "parts:remove",
                  "零件出库：%s %s（%s）" % (pid, hit.get("name") or "", reason or by),
                  {"code_len": len(hit.get("code") or "")})
    except Exception:
        pass
    return d


# ══════════ 运行时监测日志 ══════════
# 目的：软件跑着出的问题不用用户截图口述，直接落盘，外部（WorkBuddy 里的 AI）
# 读这个文件就能定位。三个纪律：
#   ① 只追加，从不回写历史
#   ② 单文件超过 2MB 自动轮转成 runtime.log.1（只留一份备份，不堆垃圾）
#   ③ 绝不记 API Key、不记完整请求体

import threading as _th
_LOG_LOCK = _th.Lock()
LOG_MAX = 2 * 1024 * 1024


def log_event(level, where, msg, extra=None):
    """记一条运行时事件。level: info / warn / error。"""
    try:
        line = {
            "at": now(), "level": level, "where": where,
            "msg": str(msg)[:2000],
        }
        if extra:
            # 过滤敏感字段
            safe = {k: v for k, v in dict(extra).items()
                    if not re.search(r"key|token|secret|password", k, re.I)}
            line["extra"] = safe
        os.makedirs(DATA, exist_ok=True)
        with _LOG_LOCK:
            if os.path.exists(RUNTIME_LOG) and os.path.getsize(RUNTIME_LOG) > LOG_MAX:
                bak = RUNTIME_LOG + ".1"
                if os.path.exists(bak):
                    os.remove(bak)
                os.replace(RUNTIME_LOG, bak)
            with open(RUNTIME_LOG, "a", encoding="utf-8") as f:
                f.write(json.dumps(line, ensure_ascii=False) + "\n")
    except Exception:
        pass   # 日志本身不许影响主流程


def read_log(limit=400, level=None):
    """读最近 N 条。level 传入则只返回该级别。"""
    if not os.path.exists(RUNTIME_LOG):
        return []
    out = []
    try:
        with open(RUNTIME_LOG, encoding="utf-8", errors="replace") as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                try:
                    it = json.loads(line)
                except Exception:
                    continue
                if level and it.get("level") != level:
                    continue
                out.append(it)
    except Exception:
        return []
    return out[-limit:]


def clear_log():
    """清空日志（先备份再清，可还原）。"""
    if not os.path.exists(RUNTIME_LOG):
        return {"ok": True, "cleared": 0}
    try:
        n = sum(1 for _ in open(RUNTIME_LOG, encoding="utf-8", errors="replace"))
    except Exception:
        n = 0
    bak = os.path.join(DATA, "runtime.log.bak")
    if os.path.exists(bak):
        os.remove(bak)
    os.replace(RUNTIME_LOG, bak)
    return {"ok": True, "cleared": n, "backup": bak}


# ══════════ 文案规则库（独立于剪辑风格）═════════
# ★ 架构修正（2026-11-23 用户定）：
#   蒸馏出来的文案规则【不属于】剪辑风格库。
#   它服务的是「脚本文案生成」，不是「画面怎么剪」。
#   两条路线独立迭代：
#     · 文案规则库 ← 持续投喂对标视频文案 + 账号数据反馈
#     · 剪辑风格库 ← 持续投喂对标视频关键帧 + 反拆
#   一个文案规则可以配任意剪辑风格，一个剪辑风格也能用任意文案规则。

DEFAULT_SCRIPT_LIB = {
    "_note": "文案规则库。按「账号/赛道」分类，每条规则服务脚本生成，与剪辑风格解耦。",
    "items": [],
    "mounted": [],
}


def get_script_lib():
    d = read_json(SCRIPT_FILE, None)
    if not isinstance(d, dict) or "items" not in d:
        d = {"_note": DEFAULT_SCRIPT_LIB["_note"], "items": [], "mounted": []}
        write_json(SCRIPT_FILE, d)
    return d


def save_script_lib(d):
    write_json(SCRIPT_FILE, d)


def upsert_script_rule(rid, patch):
    """新增或更新一条文案规则。rid 为空则生成。"""
    d = get_script_lib()
    hit = next((x for x in d["items"] if x.get("id") == rid), None) if rid else None
    if hit:
        hit.update(patch)
        hit["updated"] = now()
    else:
        import uuid
        rid = rid or ("sr_" + uuid.uuid4().hex[:8])
        it = {
            "id": rid, "created": now(), "updated": now(),
            "name": "", "niche": "",       # niche = 赛道/账号（财经/生活/知识…）
            "desc": "", "rule_file": "", "source": "",
            "iterations": [],              # 迭代记录：每次投喂对标/数据反馈都追加
            "mounted": False,
        }
        it.update(patch)
        d["items"].append(it)
        hit = it
    save_script_lib(d)
    return hit


def iterate_script_rule(rid, note, evidence=""):
    """记录一次迭代：投喂了新对标或拿到数据反馈。"""
    d = get_script_lib()
    hit = next((x for x in d["items"] if x.get("id") == rid), None)
    if not hit:
        return None
    hit.setdefault("iterations", []).append({
        "at": now(), "note": note, "evidence": evidence,
    })
    hit["updated"] = now()
    save_script_lib(d)
    return hit


def toggle_script_mount(rid, on):
    d = get_script_lib()
    hit = next((x for x in d["items"] if x.get("id") == rid), None)
    if hit:
        hit["mounted"] = bool(on)
        save_script_lib(d)
    return d


def remove_script_rule(rid):
    d = get_script_lib()
    d["items"] = [x for x in d["items"] if x.get("id") != rid]
    save_script_lib(d)
    return d


# ══════════ 内容复盘：从发布数据反推生产流程该怎么改 ══════════
# ★ 修正（2026-11-23 用户定）：
#   数据复盘的核心不是"软件用了多少次"，
#   而是"我们发布的视频表现如何"，用来反哺生产流程。
#   所以复盘必须绑定到具体片子：这条片用了什么风格、什么文案规则、什么结构，
#   然后看它的数据表现，才知道下次该改哪里。

def review_insights():
    """从发布台账推导内容表现结论。只用真实回填的数据，不回填就明说。"""
    d = get_publish()
    items = [x for x in (d.get("items") or []) if (x.get("stats") or {}).get("view")]
    if not items:
        return {
            "has_data": False,
            "n": 0,
            "note": "台账里没有回填过播放数据的片子。先去「发布台账」把平台后台的数字抄进来，才有复盘可谈。",
            "best": [], "worst": [], "patterns": [],
        }

    def score(x):
        s2 = x.get("stats") or {}
        # 综合分：播放为主，完播率和互动做修正项
        base = float(s2.get("view") or 0)
        comp = float(s2.get("complete") or 0) / 100.0
        eng = (float(s2.get("like") or 0) + float(s2.get("comment") or 0)
               + float(s2.get("share") or 0) + float(s2.get("collect") or 0))
        return base * (1 + comp) + eng * 3

    ranked = sorted(items, key=score, reverse=True)
    best = ranked[:3]
    worst = ranked[-3:] if len(ranked) > 3 else []

    # 找规律：按风格/文案规则/时长分组看均值
    def group_by(keyfn, label):
        g = {}
        for x in items:
            k = keyfn(x) or "未标注"
            g.setdefault(k, []).append(x)
        out = []
        for k, lst in g.items():
            if len(lst) < 1:
                continue
            avg_view = sum(float((q.get("stats") or {}).get("view") or 0) for q in lst) / len(lst)
            avg_comp = sum(float((q.get("stats") or {}).get("complete") or 0) for q in lst) / len(lst)
            out.append({"key": k, "n": len(lst),
                        "avg_view": round(avg_view), "avg_complete": round(avg_comp, 1)})
        out.sort(key=lambda z: z["avg_view"], reverse=True)
        return {"label": label, "groups": out}

    patterns = [
        group_by(lambda x: x.get("style"), "按剪辑风格"),
        group_by(lambda x: x.get("script_rule"), "按文案规则"),
        group_by(lambda x: x.get("duration_bucket"), "按时长档位"),
    ]
    # 只保留真的有分组的维度
    patterns = [p for p in patterns if len(p["groups"]) >= 2]

    return {
        "has_data": True, "n": len(items),
        "note": f"共 {len(items)} 条片子有回填数据。",
        "best": [_brief(x) for x in best],
        "worst": [_brief(x) for x in worst],
        "patterns": patterns,
    }


def _brief(x):
    s2 = x.get("stats") or {}
    return {
        "id": x.get("id"), "title": x.get("title"), "platform": x.get("platform"),
        "published_at": x.get("published_at"),
        "view": s2.get("view", 0), "like": s2.get("like", 0),
        "comment": s2.get("comment", 0), "follow": s2.get("follow", 0),
        "complete": s2.get("complete", 0), "dm": s2.get("dm", 0),
        "style": x.get("style", ""), "script_rule": x.get("script_rule", ""),
    }


# ══════════ 评论 / 私信：单独存，用来挖选题和需求 ══════════

COMMENT_FILE = os.path.join(DATA, "comments.json")


def get_comments():
    d = read_json(COMMENT_FILE, None)
    if not isinstance(d, dict) or "items" not in d:
        d = {"items": []}
        write_json(COMMENT_FILE, d)
    return d


def add_comment(item):
    d = get_comments()
    item.setdefault("id", "cm_" + slug_time())
    item.setdefault("created", now())
    item.setdefault("kind", "comment")     # comment 评论 / dm 私信
    item.setdefault("text", "")
    item.setdefault("tag", "")             # 需求 / 疑问 / 夸奖 / 吐槽 / 选题
    d["items"].append(item)
    write_json(COMMENT_FILE, d)
    return item


def remove_comment(cid):
    d = get_comments()
    d["items"] = [x for x in d["items"] if x.get("id") != cid]
    write_json(COMMENT_FILE, d)
    return d
