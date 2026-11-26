"""ai/backdrop.py —— 背景素材（**只为人像形态服务**）

★★★ 用户定的边界（2026-11-23，原话）：「别错了 只有人像需要背景」
    这条必须理解对，否则整个视觉结构会错：
      ① 真人出镜 → 背景素材 + 人像 + 动效（三件套，缺背景就不成立）
      ② 只有音频 → **不需要**人像背景素材，画面由排版/动效自己撑
      ③ 只有文案 → 同上，**不需要**

    为什么无人像时不该套背景图：
      背景图的全部作用是「让人像站得住」——把人物和主屏内容分层。
      没有人像它就没有服务对象，只会变成一张抢戏的大图，文字压不住
      （实测：铺满条纹背景后正文几乎读不出来）。
      无人像的画面应由设计层（排版+动效）本身构成，不是靠一张底图。

  → 所以 resolve() **只对有人像的任务生效**，无人像一律返回 none。
    判据统一在这里给，调用方不许自己再猜一遍。

用户的使用方式（原话）：
  「不是我直接把背景素材放到本地文件夹，然后再对话里选用相关素材吗？」
  → 不新增上传路径，复用已有入口（📎 传文件 / 🖼 传图 / 素材页挂载），
    丢进 assets/ 或挂载目录，这里负责认出来。

识别规则（明确、可解释）：
  1. 任务 `task.json` 的 `backdrop` 字段显式指定（最高优先级）
  2. assets/ 下名字带 bg / backdrop / 背景 / 底图 的图片/视频
  3. assets/ 里**唯一**的一张图（没有更明确的候选时）
  4. 都没有 → 返回 None，渲染退回程序生成的深色网格（不报错、不空白）

**绝不静默吞掉**：返回的 `why` 一定写清「找到了哪个」或「为什么没找到」，
界面直接显示它。用户不该去猜「我丢进去的图到底用没用上」。
"""

import os

IMAGE_EXT = (".png", ".jpg", ".jpeg", ".webp", ".bmp")
VIDEO_EXT = (".mp4", ".mov", ".webm", ".mkv")

# 名字里带这些词的，基本可以确定是背景
_BG_HINTS = ("bg", "backdrop", "background", "背景", "底图", "底板", "bgimg", "back")
# 带这些的是内容素材（人物、产品、截图），别误当背景
_CONTENT_HINTS = ("人像", "人物", "portrait", "face", "logo", "二维码", "qr",
                  "截图", "screenshot", "产品", "product", "素材图")


def _score(name: str) -> int:
    n = name.lower()
    s = 0
    if any(h in n for h in _BG_HINTS):
        s += 30
    if any(h in n for h in _CONTENT_HINTS):
        s -= 25
    return s


def _list_media(root: str):
    out = []
    if not os.path.isdir(root):
        return out
    for f in os.listdir(root):
        e = os.path.splitext(f)[1].lower()
        if e in IMAGE_EXT or e in VIDEO_EXT:
            out.append((os.path.join(root, f), f, e))
    return out


def resolve(project: str):
    """返回 (路径 or None, 说明, 类型 image|video|none)。

    ★ 第一步就判「有没有人像」：无人像直接 none，连找都不找。
      这是用户定的边界（只有人像需要背景），不是优化 ——
      无人像片要是套了背景图，文字就压不住、画面也没人像可托，
      等于把一个错误的东西做得更精致。
    """
    if not project or not os.path.isdir(project):
        return None, "没有任务目录", "none"

    # 边界判断：这一期有没有真人画面
    try:
        from ai.track import has_person
        if not has_person(project):
            return None, "这一期没有真人画面 → 不用人像背景素材（用户定的规矩）", "none"
    except Exception:
        pass

    # ① 显式指定
    tj = os.path.join(project, "task.json")
    explicit = ""
    if os.path.exists(tj):
        try:
            import json
            m = json.load(open(tj, encoding="utf-8"))
            explicit = (m.get("backdrop") or "").strip()
        except Exception:
            explicit = ""

    if explicit and explicit not in ("auto", "none"):
        cand = explicit if os.path.isabs(explicit) else os.path.join(project, explicit)
        if os.path.exists(cand):
            e = os.path.splitext(cand)[1].lower()
            return cand, "显式指定：" + explicit, ("video" if e in VIDEO_EXT else "image")
        # 指定了却找不到：如实说，不假装成功
        return None, f"指定的背景 {explicit} 不存在，退回默认底", "none"

    if explicit == "none":
        return None, "已设为不用背景素材（用程序默认底）", "none"

    # ② 从 assets/ 找（挂载目录的文件被「领用」后会进 assets/）
    cands = []
    for p, f, e in _list_media(os.path.join(project, "assets")):
        kind = "video" if e in VIDEO_EXT else "image"
        cands.append((_score(f), kind, p, f))

    if not cands:
        return None, "assets/ 里没有图片或视频（把背景丢进 assets/ 或挂载目录即可）", "none"

    cands.sort(key=lambda x: (-x[0], x[3]))
    best = cands[0]

    # ③ 名字没线索、但有且只有一张图 → 就认它
    #    （用户丢一张图进来，几乎必然是背景；要他改名是多余的要求）
    if best[0] == 0:
        imgs = [c for c in cands if c[1] == "image"]
        if len(imgs) == 1 and len(cands) == 1:
            return best[2], f"assets/ 里唯一一张图，自动当背景：{best[3]}", "image"
        if best[0] <= 0 and len(imgs) > 1:
            return None, (f"assets/ 里有 {len(imgs)} 张图但名字没线索，"
                          "不确定哪张是背景。把背景命名为 bg_xxx.png 或在任务里指定"), "none"
        if not imgs:
            return None, "assets/ 里只有视频没图片，且名字没线索；要当背景请命名 bg_xxx.mp4", "none"

    return best[2], f"{'视频' if best[1]=='video' else '图片'}背景：assets/{best[3]}", best[1]


def make_still(path: str, w: int, h: int, mode: str = "cover") -> str:
    """把图片背景处理成精确 w×h 的静态 PNG，返回新文件路径。

    cover：按短边放大填满，多出来的裁掉 —— 绝不露黑边。
    blur ：可选虚化（背景抢戏时用），留参数位，现在不默认开。
    """
    from PIL import Image, ImageFilter, ImageEnhance

    src = Image.open(path).convert("RGB")
    sw, sh = src.size
    sc = max(w / sw, h / sh)               # cover：取「放大到能盖满」的最小比例
    nw, nh = max(w, int(round(sw * sc))), max(h, int(round(sh * sc)))
    src = src.resize((nw, nh), Image.LANCZOS)
    x0 = (nw - w) // 2
    y0 = (nh - h) // 2
    src = src.crop((x0, y0, x0 + w, y0 + h))

    # 背景压暗一点：文字和人像在上面，背景太亮会抢戏，这是排版常识不是审美偏好
    src = ImageEnhance.Brightness(src).enhance(0.82)

    out = path.rsplit(".", 1)[0] + "_bg1080.png"
    src.save(out, compress_level=2)
    return out
