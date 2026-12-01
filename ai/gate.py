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


# ═══════════════ S9 VLM 终检（2026-12-01）═══════════════
# 方案 VLM 位置③：成片终检——抽帧 vs 编排表+卡承诺核对。
# 与 film_gate 的分工：film_gate=机械量（帧运动/空屏/配色），本函数=VLM 看图
# 判内容（帧归属哪镜/承诺动效在不在/硬伤：空底破版占位框素材缺失字样）。

def final_check(mp4: str, proj: str, lm=None, n_frames: int = 6) -> dict:
    """全片终检：均匀抽 n 帧 + 编排表摘要 → reverse 岗 VLM 一次调用。

    失败只返回 dict 不抛异常（门禁纪律：量不了不拦渲染）。"""
    import base64 as _b64mod
    from ai import llm as L
    from ai import pagegen as PG
    try:
        resolved = PG.load_resolved(proj)
        dur = float(subprocess.run(
            ["ffprobe", "-v", "error", "-show_entries", "format=duration",
             "-of", "csv=p=0", mp4], capture_output=True, text=True).stdout.strip() or 0)
        if not resolved or dur <= 0:
            return {"ok": False, "error": "编排表或成片不在场，终检不适用"}
        lm = lm or L.get("reverse")

        # 编排表摘要：每镜一行（文案+动效+配方）
        lines = []
        for sh in resolved.get("shots") or []:
            acts = "；".join((a.get("动效") or a.get("motion") or "")[:40]
                             for a in (sh.get("actions") or [])[:3])
            rec = (sh.get("recipe") or {})
            lines.append("镜%s [%s-%ss] 文案「%s」动效：%s 配方：%s" % (
                sh.get("no"), round(sh.get("t_in") or 0, 1),
                round(sh.get("t_out") or 0, 1),
                (sh.get("text") or "")[:30], acts,
                (rec.get("卡名") or rec.get("name") or "")))
        digest = "\n".join(lines)

        # 均匀抽帧
        tmp = os.path.join(proj, "_finalchk")
        os.makedirs(tmp, exist_ok=True)
        frames = []
        for k in range(n_frames):
            at = dur * (k + 0.5) / n_frames
            fp = os.path.join(tmp, "f%d.jpg" % k)
            subprocess.run(["ffmpeg", "-y", "-v", "error", "-ss", "%.2f" % at,
                            "-i", mp4, "-frames:v", "1", "-q:v", "4", fp],
                           capture_output=True, timeout=60)
            if os.path.isfile(fp):
                frames.append((round(at, 2), fp))
        if not frames:
            return {"ok": False, "error": "抽帧失败"}

        prompt = (
            "这是口播短视频成片的 %d 张均匀抽帧（按时间顺序）。编排表如下：\n%s\n\n"
            "逐帧核对三件事：①这帧最像哪一镜（报镜号）；②该镜承诺的画面内容有没有呈现"
            "（空白/只有底色/图文缺失=硬伤）；③有没有硬伤：素材缺失字样占位框、"
            "花屏半渲染色块、文字截断溢出、蓝紫 AI slop 配色。\n"
            "只输出 JSON：{\"verdict\":\"pass|warn|fail\","
            "\"frames\":[{\"no\":帧序号,\"shot\":镜号,\"ok\":true|false,\"why\":\"一句\"}],"
            "\"issues\":[\"跨帧硬伤汇总\"]}" % (len(frames), digest))
        content = [{"type": "text", "text": prompt}]
        for _t, fp in frames:
            content.append({"type": "image_url", "image_url": {
                "url": "data:image/jpeg;base64," + _b64mod.b64encode(
                    open(fp, "rb").read()).decode()}})
        out = lm.chat([{"role": "user", "content": content}],
                      json_mode=True, temperature=0.2)
        txt = out.get("text") if isinstance(out, dict) else out
        m = re.search(r"\{.*\}", txt or "", re.S)
        d = json.loads(m.group(0)) if m else {}
        d.setdefault("verdict", "warn")
        d.setdefault("issues", [])
        d["ok"] = True
        d["n_frames"] = len(frames)
        return d
    except Exception as e:
        return {"ok": False, "error": "终检异常：%s" % str(e)[:150]}
