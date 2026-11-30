"""门禁：把 _ref/huashu-art-motion 的验收脚本接进落剪的交付链路。

为什么单独一层（2026-11-29）：
  这些脚本一直在 _ref/ 里躺着，ai/ 层零引用 —— 有工具不等于会用。
  必须有一个统一执行入口，结果要能被 render / check_cut / 经验账本消费。

三个门禁：
  film_gate   成片 mp4 → 「翻页式 PPT 感」（快速运动帧占比 / 空画面 / 蓝紫 AI slop 配色）
  font_subset 文本 → woff 子集（中文字体，逐帧渲染的前提，全量字体必崩）
  storyboard_lint 分镜 md → 结构校验

设计纪律：
  - 任何门禁失败都只返回 dict，不抛异常打断主链路（渲染不能因为量不了而失败）
  - 红灯不拦交付，只如实报告 —— 拦不拦是策略层的事，不是门禁层的事
"""

import json
import os
import re
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
HUASHU = os.path.join(ROOT, "_ref", "huashu-art-motion")
SCRIPTS = os.path.join(HUASHU, "scripts")


def available() -> dict:
    """门禁是否可用：脚本在不在、依赖够不够。UI 和文档都该读这个，别各判各的。"""
    def _has(name):
        return os.path.isfile(os.path.join(SCRIPTS, name))

    info = {
        "root": HUASHU,
        "exists": os.path.isdir(HUASHU),
        "film_gate": _has("film_gate.py"),
        "font_subset": _has("font_subset.py"),
        "storyboard_lint": _has("storyboard_lint.py"),
        "clip_lint": _has("clip_lint.py"),
    }
    try:
        import cv2  # noqa: F401
        import numpy  # noqa: F401
        info["deps_film_gate"] = True
    except Exception:
        info["deps_film_gate"] = False
    try:
        import fontTools  # noqa: F401
        info["deps_fonttools"] = True
    except Exception:
        info["deps_fonttools"] = False
    return info


def _env():
    """ffmpeg 可能只在 dycutter/bin 里，补进 PATH，别让门禁因为找不到 ffmpeg 静默失败。"""
    e = dict(os.environ)
    binp = os.path.join(ROOT, "bin")
    if os.path.isdir(binp):
        e["PATH"] = binp + os.pathsep + e.get("PATH", "")
    return e


def _parse_json(text: str):
    """脚本可能先打日志再出 JSON，取最后一个完整对象。"""
    text = (text or "").strip()
    if not text:
        return None
    try:
        return json.loads(text)
    except Exception:
        pass
    starts = [m.start() for m in re.finditer(r"\{", text)]
    for s in reversed(starts):
        frag = text[s:]
        try:
            return json.loads(frag)
        except Exception:
            continue
    return None


def _run(script: str, args, timeout: int = 300):
    path = os.path.join(SCRIPTS, script)
    if not os.path.isfile(path):
        return {"ok": False, "error": "脚本不存在：" + path}
    cmd = [sys.executable, path] + [str(a) for a in args]
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout,
                           encoding="utf-8", errors="replace", env=_env(),
                           cwd=HUASHU)
    except subprocess.TimeoutExpired:
        return {"ok": False, "error": f"{script} 超时（{timeout}s）"}
    except Exception as e:
        return {"ok": False, "error": f"{script} 启动失败：{e!r}"}
    out = (p.stdout or "") + "\n" + (p.stderr or "")
    data = _parse_json(p.stdout or "")
    if data is None:
        data = _parse_json(out)
    return {"ok": p.returncode in (0, 2), "rc": p.returncode,
            "data": data, "raw_tail": out[-1200:]}


# ───────────────────────── film_gate ─────────────────────────

def film_gate(mp4: str, template: str = None, allow_blue_purple: str = None) -> dict:
    """量成片「翻页式 PPT 感」。返回 {ok, verdict, light, summary, why, look, fix}。

    退出码：2 红灯 / 0 黄或绿 / 1 读不了文件。红灯不代表出错，ok 仍为 True。
    """
    if not mp4 or not os.path.isfile(mp4):
        return {"ok": False, "error": "文件不存在：" + str(mp4)}
    # ★ 必须绝对路径：_run 里 cwd 设成了 huashu 根目录，
    #   相对路径会在那边解析（实测第一版就栽在这，报 m_0_90.mp4 不存在）
    mp4 = os.path.abspath(mp4)
    args = [mp4, "--json"]
    if template:
        args += ["--template", os.path.abspath(template)]
    if allow_blue_purple:
        args += ["--allow-blue-purple", allow_blue_purple]
    r = _run("film_gate.py", args, timeout=600)
    d = (r.get("data") or {}) if isinstance(r.get("data"), dict) else {}
    ex = d.get("explain") or {}
    return {
        "ok": bool(d) or r.get("ok"),
        "verdict": d.get("verdict") or "",
        "light": d.get("gate_light") or "",
        "summary": ex.get("summary") or "",
        "why": ex.get("why") or [],
        "look": ex.get("look") or [],
        "fix": (ex.get("fix") or "")[:600],
        "raw": d if not d else None,
        "error": "" if d else (r.get("error") or r.get("raw_tail", "")[-300:]),
    }


def film_gate_text(g: dict) -> str:
    """给对话流用的一行摘要，别把人话淹没在 JSON 里。"""
    if not g or not g.get("ok"):
        return "成片门禁没跑成：" + str(g.get("error") or "")[:80]
    light = {"red": "红灯", "amber": "黄灯", "green": "绿灯", "yellow": "黄灯"}.get(
        g.get("light") or "", g.get("light") or "")
    s = f"{light} · {g.get('summary') or ''}"
    if g.get("why"):
        s += "；" + "；".join(g["why"][:3])
    return s


# ─────────────────────── font_subset ───────────────────────

def font_subset(text: str, out_path: str, font: str = None,
                gb2312: bool = False, scan_dir: str = None) -> dict:
    """把这段文本用到的中文抽成 woff 子集。逐帧渲染前必须做，否则字体加载拖死。"""
    if not text and not gb2312 and not scan_dir:
        return {"ok": False, "error": "没有文本可子集化"}
    args = []
    if font:
        args += ["--font", font]
    if out_path:
        args += ["--out", out_path]
    if gb2312:
        args += ["--gb2312"]
    if scan_dir:
        args += ["--scan", scan_dir]
    if text:
        args += ["--text", text]
    r = _run("font_subset.py", args, timeout=300)
    return {"ok": r.get("ok"), "out": out_path,
            "error": "" if r.get("ok") else (r.get("error") or r.get("raw_tail", "")[-300:])}


# ───────────────────── storyboard_lint ─────────────────────

def storyboard_lint(path: str) -> dict:
    """分镜 md 结构校验：镜头行是否齐、动效列有没有「持续/停留」。"""
    if not path or not os.path.isfile(path):
        return {"ok": False, "error": "文件不存在：" + str(path)}
    r = _run("storyboard_lint.py", [path], timeout=120)
    return {"ok": r.get("ok"), "data": r.get("data"),
            "error": "" if r.get("ok") else (r.get("error") or r.get("raw_tail", "")[-300:])}


def main(argv):
    """CLI：python -m ai.gate <mp4>  直接量一条成片。"""
    if len(argv) < 2:
        print(json.dumps(available(), ensure_ascii=False, indent=1))
        return 0
    g = film_gate(argv[1])
    print(json.dumps(g, ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
