# -*- coding: utf-8 -*-
"""ffbin.py —— ffmpeg / ffprobe 定位（包内优先，系统兜底）

为什么单独一个模块
------------------
开发机上 ffmpeg 躺在 PATH 里（C:\\ffmpeg\\bin），打包发给别人时对方没装，
软件会当场失败。这是「装完打不开」最常见的死法，所以定一条规矩：

    包内 bin/ffmpeg.exe   ← 第一优先
    系统 PATH 里的 ffmpeg  ← 第二优先（开发机 / 老用户兜底）
    都没有               ← 明确报错，说清楚该放哪

两种用法
--------
① 要绝对路径（推荐，报错更早更准）：
       from ffbin import ffmpeg_path, ffprobe_path

② 老代码一行不改（全项目几十处 ["ffmpeg", ...] 都靠这条兜住）：
       import ffbin; ffbin.ensure_path()
   把 bin/ 插到 PATH 最前面，subprocess 自然命中包内版本。

程序入口（desktop / server / dycut）各调一次 ensure_path() 即可；
子进程（如 capture 抓取）会继承父进程的 PATH，不用重复处理。
"""
import os
import shutil
import subprocess

ROOT = os.path.dirname(os.path.abspath(__file__))
_BIN_DIR = os.path.join(ROOT, "bin")
_EXE = ".exe" if os.name == "nt" else ""


def bin_dir():
    """包内二进制目录（可能不存在，调用方自己判断）。"""
    return _BIN_DIR


def _find(name):
    """包内优先，其次 PATH。返回 (路径, 来源)；都没有返回 (None, None)。"""
    local = os.path.join(_BIN_DIR, name + _EXE)
    if os.path.isfile(local):
        return local, "bundled"
    hit = shutil.which(name)
    if hit:
        return hit, "system"
    return None, None


def _need(name, hint=""):
    p, src = _find(name)
    if p:
        return p
    want = os.path.join(_BIN_DIR, name + _EXE)
    raise RuntimeError(
        f"找不到 {name}。\n"
        f"  放这里就行：{want}\n"
        f"  或者装一个 ffmpeg 并加进系统 PATH。{hint}"
    )


def ffmpeg_path():
    """ffmpeg 的绝对路径（包内优先）。找不到抛 RuntimeError，不静默降级。"""
    return _need("ffmpeg")


def ffprobe_path():
    """ffprobe 的绝对路径（包内优先）。"""
    return _need("ffprobe", "（ffprobe 和 ffmpeg 通常一起发行）")


def where():
    """自检用：报告两个二进制各自从哪来。"""
    f, fs = _find("ffmpeg")
    p, ps = _find("ffprobe")
    return {"ffmpeg": f or "", "ffmpegFrom": fs or "missing",
            "ffprobe": p or "", "ffprobeFrom": ps or "missing"}


def ensure_path():
    """把包内 bin/ 插到 PATH 最前面（幂等）。返回是否插入/已就位。

    这一步让所有既有的 subprocess.run(["ffmpeg", ...]) 自动用包内版本，
    不必逐个改调用点——这是改造面最小、又不漏的做法。
    """
    if not os.path.isdir(_BIN_DIR):
        return False
    cur = os.environ.get("PATH", "")
    parts = [x for x in cur.split(os.pathsep) if x]
    if parts and os.path.normcase(os.path.abspath(parts[0])) == os.path.normcase(_BIN_DIR):
        return True
    os.environ["PATH"] = _BIN_DIR + (os.pathsep + cur if cur else "")
    return True


def version():
    """自检用：返回 (ffmpeg 路径, 版本首行, 来源)。"""
    p, src = _find("ffmpeg")
    if not p:
        return "", "", "missing"
    try:
        r = subprocess.run([p, "-version"], capture_output=True, timeout=20,
                           text=True, errors="replace")
        first = (r.stdout or "").splitlines()[0] if r.stdout else ""
    except Exception as e:                      # noqa: BLE001 - 自检不该二次崩
        first = f"调用失败：{e}"
    return p, first, src


if __name__ == "__main__":
    print("bin 目录 :", _BIN_DIR, "存在" if os.path.isdir(_BIN_DIR) else "不存在")
    w = where()
    for k, v in w.items():
        print(f"{k:12}: {v}")
    p, first, src = version()
    print(f"版本       : {first}")
    print(f"来源       : {src}")
