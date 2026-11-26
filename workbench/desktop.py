# -*- coding: utf-8 -*-
"""
desktop.py —— 落剪 LuoJian 桌面启动器

不再用浏览器开 localhost 链接，直接拉起一个 PC 桌面窗口（pywebview 壳）：
  python -m workbench.desktop                # 默认端口
  python -m workbench.desktop --port 5190  # 指定端口
  python -m workbench.desktop --project <dir>

依赖：pywebview（本机 Python 3.13 自带，无需额外安装）。
内部仍起 workbench.server 的 HTTP 服务，但窗口关 = 全退，不残留后台进程。
"""
import argparse
import os
import sys
import threading
import time
import webview

# 桌面壳是最外层入口：先把包内 bin/ 挂到 PATH 最前，再拉服务。
# （server 自己也会挂一次，幂等；这里挂是为了 shell 里任何早调也安全）
_HERE = os.path.dirname(os.path.abspath(__file__))
_ROOT = os.path.dirname(_HERE)
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)
try:
    import ffbin
    ffbin.ensure_path()
except Exception:                                  # noqa: BLE001
    pass


def main():
    from workbench import server

    ap = argparse.ArgumentParser(description="落剪 LuoJian 桌面窗口")
    ap.add_argument("--project", default="", help="任务目录（不传则用最近任务或新建）")
    ap.add_argument("--port", type=int, default=5190)
    ap.add_argument("--debug", action="store_true",
                    help="开 pywebview 调试面板（会弹小黑框，平时别开）")
    a = ap.parse_args()

    # 1) 后台起 HTTP 服务（复用 server.main 的项目解析逻辑，但不自动开浏览器）
    port = a.port
    url = f"http://127.0.0.1:{port}/"

    # server.main() 会阻塞在 serve_forever，先在子线程里跑（--no-open 不开浏览器）
    t = threading.Thread(target=_run_server, args=(a.project, port), daemon=True)
    t.start()

    # 2) 等服务就绪（最长 8s）
    import urllib.request
    deadline = time.time() + 8
    while time.time() < deadline:
        try:
            urllib.request.urlopen(url, timeout=1).read()
            break
        except Exception:
            time.sleep(0.2)
    else:
        raise SystemExit("服务 8 秒内未就绪，放弃开窗")

    # 3) 拉起桌面窗口
    # 窗口图标：任务栏和标题栏都用落剪 logo（Windows 认 .ico 最稳）
    ico = os.path.join(os.path.dirname(os.path.abspath(__file__)), "web", "logo.ico")
    png = os.path.join(os.path.dirname(os.path.abspath(__file__)), "web", "logo.png")
    icon = ico if os.path.exists(ico) else (png if os.path.exists(png) else None)

    win = webview.create_window(
        title="落剪 LuoJian · 口播剪辑工作台",
        url=url,
        width=1560,
        height=940,
        min_size=(1200, 760),
        js_api=Native(),
    )
    # pywebview 的窗口图标在 start() 里传（Windows 上必须给 .ico）
    # debug=False 关键：pywebview 在 debug 模式下，按右键/某些组合键会弹出
    # 一个黑色的小调试面板（Python 解释器 + 日志）。用户点到它会以为软件坏了。
    # 所以必须显式关掉。真需要调试时用 --debug 参数开。
    try:
        webview.start(icon=icon, debug=bool(getattr(a, "debug", False)) if icon else False)
    except TypeError:
        try:
            webview.start(debug=bool(getattr(a, "debug", False)))
        except TypeError:
            # 老版本 pywebview 不认这些参数，退化为默认
            webview.start()
    print("落剪窗口已关闭，进程退出。")


class Native:
    """暴露给前端 window.pywebview.api 的原生能力。

    只做一件事：让前端能调起系统的「选文件夹」对话框。
    浏览器里跑的时候这个对象不存在，前端必须降级为手填路径。
    """

    def pick_folder(self):
        """弹系统选文件夹对话框，返回绝对路径；用户取消返回空串。"""
        try:
            w = webview.active_window()
            r = w.create_file_dialog(webview.FOLDER_DIALOG)
            if not r:
                return ""
            # pywebview 不同平台返回 tuple 或 str
            return r[0] if isinstance(r, (list, tuple)) else r
        except Exception:
            return ""

    def pick_files(self):
        """弹系统选多文件对话框（备用，上传用）。"""
        try:
            w = webview.active_window()
            r = w.create_file_dialog(webview.OPEN_DIALOG, allow_multiple=True)
            return list(r) if r else []
        except Exception:
            return []

    def open_url(self, url):
        """用系统默认浏览器打开外部链接（发布后台等）。

        桌面壳里直接 window.open 会开在壳内部窗口里，登不进抖音/视频号，
        必须交给系统浏览器。
        """
        import webbrowser
        try:
            if not url or not str(url).startswith(("http://", "https://")):
                return False
            webbrowser.open(str(url))
            return True
        except Exception:
            return False


def _run_server(project, port):
    import sys
    sys.argv = [
        "server",
        "--port", str(port),
        "--no-open",
    ] + (["--project", project] if project else [])
    from workbench import server
    server.main()


if __name__ == "__main__":
    main()
