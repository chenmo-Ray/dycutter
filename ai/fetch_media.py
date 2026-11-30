# -*- coding: utf-8 -*-
"""fetch_media——落剪的联网找料能力（2026-11-27 他拍板的联网检索需求）。

解决的问题：库里没有的料（真实品牌图标/网络图片），总调度自己上网找、
下载、落盘进任务素材区，编排当图层引用。例：视频里要放豆包/企微/Codex
的真图标，库里没有 → 走这里。

原则（2026-11-27 拍板「能走线上走线上」）：检索和下载全是线上 API，
本地只做落盘和轻处理，不加本地重依赖。

三级来源（都不需要 key）：
1. icon  —— Iconify 全网图标聚合（simple-icons/thesvg/tdesign 等集合，
            4000+ 品牌 logo + 20 万通用图标），SVG 直下。
2. image —— DuckDuckGo 图片搜索（免 key 非官方接口，有容错）。
3. source—— 信源检索（后续接方舟 web-search 插件，按次付费，未开——
            涉及 API 花费先问用户）。

SVG 直接入渲染管线：落剪渲染端是 HTML→截图，<img src=xx.svg> 直接吃，
不必转 PNG；确需 PNG 时走 engine/ 的 playwright 转换（开发层补）。
"""
import json
import os
import re
import urllib.parse
import urllib.request

ROOT_E = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/126.0 Safari/537.36")
ICONIFY = "https://api.iconify.design"
# Iconify 官方备用域名（主站限流时换道，2026-11-27 实测主站连打会 403）
ICONIFY_MIRRORS = ("https://api.simplesvg.com", "https://api.unisvg.com")
ALLOW_EXT = (".png", ".jpg", ".jpeg", ".webp", ".gif", ".svg")


def _get(url, timeout=15, as_json=False, retries=2):
    req_hdrs = {
        "User-Agent": UA,
        "Accept": "application/json" if as_json else "*/*",
    }
    last = None
    urls = [url]
    # Iconify 主站限流时自动换备用域名（只对 iconify URL 生效）
    if url.startswith(ICONIFY):
        urls += [m + url[len(ICONIFY):] for m in ICONIFY_MIRRORS]
    for i, u in enumerate(urls * (retries + 1) and urls):
        for attempt in range(retries + 1):
            try:
                req = urllib.request.Request(u, headers=req_hdrs)
                with urllib.request.urlopen(req, timeout=timeout) as r:
                    data = r.read()
                return (json.loads(data.decode("utf-8", "replace"))
                        if as_json else data)
            except urllib.error.HTTPError as e:
                last = e
                if e.code in (429, 403):     # 限流：退避后重试/换域名
                    import time as _t
                    _t.sleep(1.5 * (attempt + 1))
                    continue
                raise
            except Exception as e:
                last = e
                break
    raise last if last else RuntimeError("下载失败")


# ──────────────── 1. 图标（Iconify） ────────────────
def icon_search(query, limit=12):
    """全网搜图标，返回 [{id, 集合}]。id 形如 thesvg-color:workbuddy。"""
    q = urllib.parse.quote(str(query or "").strip())
    try:
        r = _get("%s/search?query=%s&limit=%d" % (ICONIFY, q, limit), as_json=True)
    except Exception as e:
        return {"ok": False, "error": "图标搜索失败：%r" % e}
    ids = r.get("icons") or []
    # total 字段有的响应没有，容错
    return {"ok": True, "total": r.get("total", len(ids)), "icons": ids}


def icon_download(icon_id, dest_path, height=256, color=None):
    """下载单个图标 SVG。icon_id 形如 "thesvg-color:workbuddy"。
    🔴 URL 是斜杠格式 /{集合}/{名}.svg，不是冒号（冒号 404，实测踩过）。"""
    q = {"height": height}
    if color:
        q["color"] = color
    prefix, _, name = str(icon_id).partition(":")
    if not name:
        return {"ok": False, "error": "图标 id 要带集合前缀（如 thesvg:doubao）"}
    url = "%s/%s/%s.svg?%s" % (ICONIFY, prefix, name,
                               urllib.parse.urlencode(q))
    data = _get(url)
    if not data or b"<svg" not in data[:200]:
        return {"ok": False, "error": "下载的不是有效 SVG"}
    _ensure_dir(dest_path)
    with open(dest_path, "wb") as f:
        f.write(data)
    return {"ok": True, "path": dest_path, "bytes": len(data), "url": url}


# ──────────────── 2. 网络图片（Bing 主路 + DuckDuckGo 备胎） ────────────────
def _bing_image_search(query, limit=10):
    """Bing 图搜（cn.bing.com 国内可达，2026-11-27 实测通）。
    直接抓 HTML 抽 murl（原图地址）。"""
    q = urllib.parse.quote(str(query or "").strip())
    url = ("https://cn.bing.com/images/search?q=%s&form=HDRSC2&first=1" % q)
    req = urllib.request.Request(url, headers={
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                      "AppleWebKit/537.36 Chrome/120.0 Safari/537.36"})
    with urllib.request.urlopen(req, timeout=20) as r:
        html = r.read().decode("utf-8", "ignore")
    murls = re.findall(r'murl&quot;:&quot;(.*?)&quot;', html)
    out = []
    for u in murls[:max(limit * 2, 16)]:
        out.append({"title": "", "image": u, "width": None, "height": None,
                    "source": "bing"})
    return {"ok": bool(out), "results": out,
            "error": "" if out else "Bing 没抽到图（页面结构可能改版）"}


def image_search(query, limit=10):
    """全网搜图。主路 Bing（国内可达），失败降级 DuckDuckGo i.js
    非官方接口（先拿 vqd token 再查）。都失败时报错给上层，别静默。"""
    err = []
    try:
        r = _bing_image_search(query, limit)
        if r.get("ok"):
            return r
        err.append("bing: " + r.get("error", "?"))
    except Exception as e:
        err.append("bing: %r" % e)
    q = urllib.parse.quote(str(query or "").strip())
    try:
        # 第一步：拿 vqd
        html = _get("https://duckduckgo.com/?q=%s&iax=images&ia=images" % q,
                    timeout=15).decode("utf-8", "replace")
        m = re.search(r'vqd="([\d-]+)"', html) or re.search(r"vqd=([\d-]+)&", html)
        if not m:
            err.append("ddg: 拿不到搜索令牌")
            return {"ok": False, "error": "；".join(err)}
        vqd = m.group(1)
        # 第二步：查图片 JSON
        u = ("https://duckduckgo.com/i.js?l=zh-cn&o=json&q=%s&vqd=%s"
             "&f=,,,&p=1" % (q, vqd))
        r = json.loads(_get(u, timeout=15,
                            as_json=False).decode("utf-8", "replace"))
        out = []
        for it in (r.get("results") or [])[:limit]:
            out.append({"title": it.get("title", ""),
                        "image": it.get("image", ""),
                        "width": it.get("width"), "height": it.get("height"),
                        "source": it.get("url", "")})
        return {"ok": True, "results": out}
    except Exception as e:
        err.append("ddg: %r" % e)
        return {"ok": False, "error": "；".join(err)}


def download(url, dest_path, max_mb=20):
    """下载网络文件落盘。校验扩展名和大小，防垃圾进素材区。"""
    if not url or not url.lower().startswith(("http://", "https://")):
        return {"ok": False, "error": "URL 不合法"}
    ext = os.path.splitext(urllib.parse.urlparse(url).path)[1].lower()
    if ext not in ALLOW_EXT:
        # 无扩展名的图片 URL 常见，放行但按响应头猜；先按 .png 试探
        ext = ".png"
    try:
        data = _get(url, timeout=30)
    except Exception as e:
        return {"ok": False, "error": "下载失败：%r" % e}
    if len(data) > max_mb * 1024 * 1024:
        return {"ok": False, "error": "超过 %dMB 上限" % max_mb}
    if len(data) < 500:
        return {"ok": False, "error": "文件太小，多半是防盗链占位图"}
    _ensure_dir(dest_path)
    with open(dest_path, "wb") as f:
        f.write(data)
    return {"ok": True, "path": dest_path, "bytes": len(data),
            "ext": ext, "url": url}


# ──────────────── 降级链（2026-11-27 他拍板）：下载 → 截图 → 抠图 ────────────────
def snap_page(url, dest_path, selector="", wait_ms=2500, width=1280, height=800):
    """下载不了就截图：headless chrome 打开页面截全页/指定元素。
    走 engine/ 已有的 node playwright（不新装东西）。"""
    snap_js = os.path.join(ROOT_E, "engine", "snap_logo.js")
    if not os.path.isfile(snap_js):
        return {"ok": False, "error": "缺 engine/snap_logo.js"}
    import subprocess
    _ensure_dir(dest_path)
    cmd = ["node", snap_js, url, dest_path]
    if selector:
        cmd += ["--selector", selector]
    cmd += ["--wait", str(wait_ms), "--w", str(width), "--h", str(height)]
    r = subprocess.run(cmd, cwd=ROOT_E, capture_output=True, text=True,
                       timeout=60)
    if os.path.isfile(dest_path):
        return {"ok": True, "path": dest_path, "mode": "screenshot"}
    return {"ok": False, "error": ("截图失败: %s" % (r.stderr or r.stdout))[-300:]}


def remove_white_bg(path, tol=32, out_path=""):
    """截图后抠图：白底转透明（PIL，四角采样底色→颜色距离转 alpha）。
    只适合干净底色的 logo/图标截图；复杂背景要人像抠像那套（design/matte）。"""
    try:
        from PIL import Image
    except ImportError:
        return {"ok": False, "error": "缺 Pillow"}
    img = Image.open(path).convert("RGBA")
    px = img.load()
    w, h = img.size
    # 四角采样底色（取最亮的一角当底色）
    corners = [px[0, 0], px[w-1, 0], px[0, h-1], px[w-1, h-1]]
    bg = max(corners, key=lambda c: c[0]+c[1]+c[2])[:3]
    for y in range(h):
        for x in range(w):
            r, g, b, a = px[x, y]
            if abs(r-bg[0]) + abs(g-bg[1]) + abs(b-bg[2]) <= tol * 3:
                px[x, y] = (r, g, b, 0)
    out = out_path or (os.path.splitext(path)[0] + "_nobg.png")
    _ensure_dir(out)
    img.save(out)
    return {"ok": True, "path": out, "bg": list(bg)}


def fetch_with_fallback(query, dest_dir="", save_name="", color=None,
                        page_url="", selector=""):
    """三级降级总入口：①Iconify 下载 → ②截图页面 → ③抠白底。
    下载成功直接 SVG；失败则截 page_url（如官网/品牌页），再抠底转透明。"""
    dest_dir = dest_dir or "."
    os.makedirs(dest_dir, exist_ok=True)
    name = safe_name(save_name or query)
    # ① 下载路
    s = icon_search(query, limit=6)
    if s.get("ok") and s.get("icons"):
        for iid in s["icons"]:
            if any(k in iid for k in ("simple-icons", "thesvg", "tdesign",
                                      "logos", "devicon", "arcticons")):
                path = os.path.join(dest_dir, name + ".svg")
                r = icon_download(iid, path, color=color)
                if r.get("ok"):
                    r["via"] = "download:" + iid
                    return r
    # ② 截图路（要给 page_url 才能走）
    if page_url:
        shot = os.path.join(dest_dir, name + "_shot.png")
        r = snap_page(page_url, shot, selector=selector)
        if r.get("ok"):
            # ③ 抠图路
            m = remove_white_bg(shot)
            if m.get("ok"):
                m["via"] = "screenshot+matte"
                return m
            r["matte_error"] = m.get("error")
            r["via"] = "screenshot(未抠)"
            return r
        return {"ok": False,
                "error": "下载(%s)和截图(%s)都失败" % (s.get("error", "无候选"),
                                                     r.get("error", ""))[:200]}
    return {"ok": False, "error": "图标源没找到合适候选（%s），且未给 page_url 无法截图"
            % (", ".join(s.get("icons") or []) or s.get("error", ""))[:150]}


# ──────────────── 总入口 ────────────────
def _ensure_dir(p):
    d = os.path.dirname(os.path.abspath(p))
    if d:
        os.makedirs(d, exist_ok=True)


def safe_name(s, default="asset"):
    s = re.sub(r"[^\w\u4e00-\u9fff-]+", "_", str(s or "").strip())
    return (s or default)[:40]


def fetch(query, kind="icon", dest_dir="", save_name="",
          color=None, height=256, limit=8, pick=None):
    """总入口。kind:
    - icon  : 搜+下载一步走。pick=图标 id（如 "thesvg:doubao"）就直下该枚；
              否则返回候选清单让总调度选语境最合的再调一次（pick 传入）。
    - image : 全网搜图，pick=图片 URL 就下载落盘；否则返回候选清单。
    产物落 dest_dir（任务 assets_web/），编排用相对路径引用。"""
    dest_dir = dest_dir or "."
    os.makedirs(dest_dir, exist_ok=True)
    name = safe_name(save_name or query)
    if kind == "icon":
        if pick:
            path = os.path.join(dest_dir, name + ".svg")
            return icon_download(pick, path, height=height, color=color)
        return icon_search(query, limit=limit)
    if kind == "image":
        if pick:
            ext = os.path.splitext(urllib.parse.urlparse(pick).path)[1].lower() \
                  or ".png"
            if ext not in ALLOW_EXT:
                ext = ".png"
            path = os.path.join(dest_dir, name + ext)
            return download(pick, path)
        return image_search(query, limit=limit)
    return {"ok": False, "error": "kind 只支持 icon/image（source 信源路未开通）"}


if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser(description="联网找料（图标/图片）")
    ap.add_argument("--query", required=True)
    ap.add_argument("--kind", default="icon", choices=["icon", "image"])
    ap.add_argument("--pick", default="")
    ap.add_argument("--dest", default="./_fetch_test")
    a = ap.parse_args()
    r = fetch(a.query, a.kind, a.dest, pick=a.pick)
    print(json.dumps(r, ensure_ascii=False, indent=1)[:2000])
