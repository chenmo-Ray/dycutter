"""desktop.py —— 把工作台包成真的 PC 桌面应用

为什么现在做（2026-11-23 11:30 用户决策）：
  之前的形态是「起本地服务 + 浏览器开个标签页」，用户看着不像产品。
  方向修正：先把桌面工作台搭出来 → 功能核对 → UI 交互优化 →
  用户拿真实业务跑，AI 同步监控优化。合成测试（_t/longtest）暂停。

实现：pywebview 起一个原生窗口（Windows 上是 Edge WebView2），
内部还是 workbench/server.py 那个 127.0.0.1 服务 —— 界面代码零改动，
「先服务后壳」的架构此时兑现价值。

用法：
    python desktop.py --project _t/longtest
    python desktop.py --project <你的项目目录>
"""

import argparse
import os
import subprocess
import sys
import threading
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)


def find_free_port(start=5200):
    import socket
    for p in range(start, start + 50):
        with socket.socket() as s:
            try:
                s.bind(("127.0.0.1", p))
                return p
            except OSError:
                continue
    return start


def main():
    ap = argparse.ArgumentParser(description="CutDesk 桌面工作台")
    ap.add_argument("--project", default=os.path.join(HERE, "_t", "longtest"),
                    help="项目目录（含 cut.json / cut_proxy.mp4）")
    a = ap.parse_args()

    proj = os.path.abspath(a.project)
    if not os.path.isdir(proj):
        raise SystemExit("项目目录不存在：" + proj)

    port = find_free_port()
    url = f"http://127.0.0.1:{port}/"

    # 后台起服务（子进程，窗口关了服务也退）
    server = subprocess.Popen(
        [sys.executable, "-m", "workbench.server",
         "--project", proj, "--port", str(port), "--no-open"],
        cwd=HERE,
    )

    # 等服务就绪（最多 10s）
    import urllib.request
    for _ in range(50):
        try:
            urllib.request.urlopen(url + "api/health", timeout=1)
            break
        except Exception:
            if server.poll() is not None:
                raise SystemExit("服务启动失败，退出码 " + str(server.returncode))
            time.sleep(0.2)

    import webview
    win = webview.create_window(
        "CutDesk · 口播剪辑工作台",
        url,
        width=1560, height=940,
        min_size=(1100, 700),
    )

    def on_closed():
        server.terminate()

    win.events.closed += on_closed
    webview.start()   # 阻塞，窗口关闭即退出


if __name__ == "__main__":
    main()
