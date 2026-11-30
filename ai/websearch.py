"""ai/websearch.py —— 云搜索（2026-11-27 他拍板：写稿/分镜/编排三岗都能用）

两个能力，一个文件：

1. web_search(query)     联网搜资料。走方舟 chat/completions + web_search_options
                         （实测 2026-11-27：Agent Plan 的 /api/plan/v3 通，
                         模型自行判断搜什么、汇总带来源）。
2. search_ui(software)   搜真实软件界面截图落盘 —— 他拍板的核心场景：
                         「用到真实软件界面的时候，你不知道软件长啥样，就能去搜索」。
                         复用 fetch_media.image_search（DuckDuckGo 免 key）+ download。
3. describe_ui(paths)    多模态看界面截图 → 输出界面结构描述（给分镜/造零件当参考），
                         用 reverse 环节模型（VISION_STAGES 必能读图）。

搜索失败一律如实报错，不静默 —— 没资料比假资料强。
"""
import json
import os
import re
import urllib.request

from ai import llm as L

ROOT = L.ROOT
ARK_CHAT = "https://ark.cn-beijing.volces.com/api/plan/v3/chat/completions"


def _key():
    return L._key_of("channel:ark-plan")


def web_search(query: str, max_tokens: int = 2000) -> dict:
    """联网搜一轮。返回 {ok, answer, refs}。

    refs 从响应里宽松提取（方舟的引用字段位置随版本变，找不到就空表，
    answer 正文里通常已带来源描述）。
    """
    q = str(query or "").strip()
    if not q:
        return {"ok": False, "error": "搜索词为空"}
    body = {
        "model": "doubao-seed-2-1-lite-251215",   # 轻模型+联网足够，快且省
        "messages": [{"role": "user", "content":
                      f"联网搜索：{q}\n\n把搜到的关键事实整理成要点清单（每条一行，"
                      "重要数据/日期/来源保留），最多 10 条。只输出要点，不要客套话。"}],
        "max_tokens": max_tokens,
        "temperature": 0.3,
        "web_search_options": {},
    }
    req = urllib.request.Request(
        ARK_CHAT, data=json.dumps(body, ensure_ascii=False).encode("utf-8"),
        headers={"Content-Type": "application/json",
                 "Authorization": "Bearer " + _key()})
    try:
        with urllib.request.urlopen(req, timeout=90) as r:
            d = json.loads(r.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        return {"ok": False, "error": f"联网搜索 HTTP {e.code}: "
                f"{e.read().decode('utf-8', 'ignore')[:200]}"}
    except Exception as e:
        return {"ok": False, "error": f"联网搜索失败：{e!r}"[:200]}
    msg = (d.get("choices") or [{}])[0].get("message") or {}
    answer = (msg.get("content") or "").strip()
    if not answer:
        return {"ok": False, "error": "联网搜索返回空（可能被思考吃满，稍后再试）"}
    refs = []
    for k in ("citations", "references", "sources"):
        v = d.get(k) or msg.get(k)
        if isinstance(v, list):
            refs = [str(x) for x in v][:8]
            break
    return {"ok": True, "answer": answer, "refs": refs}


def _official_url(software: str) -> str:
    """问模型该软件的中国官网首页 URL（联网核实），返回空串表示不可用。"""
    cfg = dict(L.get("script").cfg)
    cfg["web_search"] = True
    r = L.LLM(cfg).chat([{"role": "user", "content":
        f"「{software}」的**中国大陆可访问的官方网站**首页完整 URL 是什么？"
        "只输出网址本身，不要解释。如果它没有官网（如纯 App）,"
        "给出其厂商官网里产品页的 URL。"}], temperature=0.1)
    m = re.search(r"https?://[^\s\"'<>）)]+", r.get("text") or "")
    return m.group(0).rstrip(".,；;、") if m else ""


def _verify_ui(paths, software, allow_site_show=False) -> tuple:
    """多模态判哪些路径是软件界面参考。

    两档（2026-11-27 实测：官网首屏常是营销页，但内嵌的软件展示图对
    「知道软件长啥样」已够用）：
      real_ui    真操作界面（软件窗口截图：菜单/面板/按钮/时间轴）
      site_show  官网营销页里嵌的软件界面/产品展示图
    allow_site_show=True 时两档都收；否则只收 real_ui。
    返回 (keep_paths, descs)。
    """
    import base64
    if not paths:
        return [], []
    lm = L.get("reverse")
    content = [{"type": "text", "text":
                f"下面 {len(paths)} 张图，逐张判断它和「{software}」软件界面的关系：\n"
                "- real_ui：软件真实操作界面截图（菜单栏/面板/按钮/时间轴/画布可见）\n"
                "- site_show：官网营销页里嵌入的软件界面展示图（能看到软件实际长相）\n"
                "- no：都不是（摄影作品/海报/图标/笔记等）\n"
                '严格只输出 JSON：{"verdicts": [{"i": 1, "level": "real_ui|site_show|no", '
                '"desc": "level 不为 no 时给 200 字界面结构描述，否则给 not_ui"}]}，'
                "i 按图片顺序从 1 开始。"}]
    for p in paths:
        b64 = base64.b64encode(open(p, "rb").read()).decode()
        content.append({"type": "image_url",
                        "image_url": {"url": f"data:image/png;base64,{b64}"}})
    try:
        rr = lm.chat([{"role": "user", "content": content}], json_mode=True)
        v = json.loads(re.sub(r"^```(?:json)?\s*|\s*```$", "",
                              (rr.get("text") or "").strip(), flags=re.S))
    except Exception:
        return [], []
    ok_levels = {"real_ui"} | ({"site_show"} if allow_site_show else set())
    keep, descs = [], []
    for vd in (v.get("verdicts") or []):
        if vd.get("level") in ok_levels and vd.get("desc") \
                and str(vd["desc"]) != "not_ui" and len(keep) < len(paths):
            i = int(vd.get("i", 0)) - 1
            if 0 <= i < len(paths):
                keep.append(paths[i])
                descs.append(str(vd["desc"])[:500])
    return keep, descs


def search_ui(software: str, project: str, n: int = 2) -> dict:
    """拿真实软件界面参考，降级链（2026-11-27）：

    ① 官网首屏截图（最稳：官网首页就是真实界面，playwright 现成基建）
    ② Bing 图搜多候选 + 多模态验证（Bing 网页图搜相关性差，实测常出图库图/笔记图）
    ③ 都失败 → 如实报错，不拿假界面凑数。
    返回 {ok, images:[本地路径], desc:[界面结构描述]}。
    """
    import base64
    from ai import fetch_media as FM
    name = str(software or "").strip()
    if not name:
        return {"ok": False, "error": "软件名为空"}
    dest_dir = os.path.join(project, "refs", "ui")
    os.makedirs(dest_dir, exist_ok=True)
    tag = re.sub(r"[^\w\u4e00-\u9fff]+", "_", name)[:12]

    # ① 官网首屏截图
    url = _official_url(name)
    if url:
        shot = os.path.join(dest_dir, f"site_{tag}.png")
        sr = FM.snap_page(url, shot, wait_ms=4000, width=1440, height=900)
        if sr.get("ok"):
            keep, descs = _verify_ui([shot], name, allow_site_show=True)
            if keep:
                return {"ok": True, "images": keep, "desc": descs,
                        "software": name, "via": "官网首屏截图 " + url}
            try:
                os.remove(shot)
            except OSError:
                pass

    # ② Bing 图搜多候选 + 验证
    QUERIES = [f"{name} 软件界面", f"{name} 电脑版 截图", f"{name} 使用教程 界面"]
    STOCK = ("699pic", "nipic", "stock", "dreamstime", "123rf", "shutterstock")
    GOOD = ("cnblogs", "juejin", "zhihu", "csdn", "163.com", "sohu", "qq.com",
            "baidu", "capcut", "bilibili", "official")
    cands, seen = [], set()
    for q in QUERIES:
        r = FM.image_search(q, limit=max(n * 4, 8))
        if not r.get("ok"):
            continue
        for it in r.get("results") or []:
            u = it.get("image") or ""
            if u and u not in seen:
                seen.add(u)
                cands.append(it)
        if len(cands) >= n * 6:
            break
    cands.sort(key=lambda it: 0 if any(g in (it.get("image") or "").lower()
                                       for g in GOOD) else
               (1 if any(s in (it.get("image") or "").lower()
                         for s in STOCK) else 0.5))
    got = []
    for it in cands:
        if len(got) >= n * 2 + 2:
            break
        u = it.get("image") or ""
        w, h = it.get("width") or 0, it.get("height") or 0
        if w and h and (w < 600 or h < 400):
            continue
        dest = os.path.join(dest_dir, f"cand_{tag}_{len(got) + 1}.png")
        if FM.download(u, dest, max_mb=15).get("ok"):
            got.append(dest)
    if got:
        keep, descs = _verify_ui(got, name)
        for p in got:
            if p not in keep:
                try:
                    os.remove(p)
                except OSError:
                    pass
        if keep:
            return {"ok": True, "images": keep, "desc": descs,
                    "software": name, "via": "图片搜索验证"}
    return {"ok": False, "error":
            f"官网截图和图搜两条路都没拿到「{name}」的真实界面（可重试或手动给图）"}


def describe_ui(image_paths: list) -> dict:
    """多模态读界面截图 → 界面结构描述（纯文本，给分镜/造零件用）。

    用 reverse 环节的模型（VISION_STAGES 白名单兜底，必能读图）。
    """
    if not image_paths:
        return {"ok": False, "error": "没有可读的界面图"}
    lm = L.get("reverse")
    content = [{"type": "text", "text":
                "这是软件界面截图。请客观描述它的界面结构：整体布局（分几栏/什么在什么位置）、"
                "主要面板和功能区、能看到的数据/文字内容、配色基调。"
                "只描述看到的，不要猜测没显示的功能。400 字以内。"}]
    for p in image_paths[:3]:
        b64 = __import__("base64").b64encode(open(p, "rb").read()).decode()
        content.append({"type": "image_url", "image_url":
                        {"url": f"data:image/png;base64,{b64}"}})
    r = lm.chat([{"role": "user", "content": content}])
    txt = (r.get("text") or "").strip()
    if not txt:
        return {"ok": False, "error": "界面描述为空"}
    return {"ok": True, "desc": txt[:1200]}


def detect_software(text: str) -> dict:
    """判断文案里提到哪些真实软件/App/网站（自动触发界面调研用）。

    返回 {ok, software:[名]}；没提到返回空数组。用 script 环节模型判断。
    """
    lm = L.get("script")
    prompt = (
        "判断下面口播文案里具体提到了哪些真实存在的软件/App/网站/工具的名字"
        "（如 微信、剪映、抖音、Excel、Notion）。只列**明确点了名**的，"
        "泛指（如「剪辑软件」「办公软件」）不算。"
        '严格只输出 JSON：{"software": ["名1", "名2"]}，没有就空数组。\n\n'
        f"文案：\n{text[:3000]}"
    )
    r = lm.chat([{"role": "user", "content": prompt}], json_mode=True)
    try:
        d = json.loads(re.sub(r"^```(?:json)?\s*|\s*```$", "",
                              (r.get("text") or "").strip(), flags=re.S))
        sw = [str(x) for x in (d.get("software") or []) if str(x).strip()][:4]
        return {"ok": True, "software": sw}
    except Exception as e:
        return {"ok": False, "error": f"软件名判断解析失败：{e}"}
