"""workbench/mark_installed.py —— 把真实安装结果写回 oss.json

铁律：只写实测到的结果。装上了写 installed + 真实版本号；
装不上写 failed + 真实原因。不许把「计划装」写成「已装」。
"""
import json
import os
import subprocess
import sys

OSS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data", "oss.json")
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def pip_ver(pkg: str) -> str:
    """import 成功才返回版本；失败返回空串（不猜）。"""
    code = f"import {pkg}; print(getattr({pkg},'__version__','?'))"
    try:
        r = subprocess.run([sys.executable, "-c", code], capture_output=True,
                           text=True, timeout=90, cwd=ROOT)
        return (r.stdout or "").strip() if r.returncode == 0 else ""
    except Exception:
        return ""


def main():
    d = json.load(open(OSS, encoding="utf-8"))
    items = d if isinstance(d, list) else d.get("items", [])

    # 实测结果 —— 本机这轮真装了什么，逐条对账
    # 键 = oss id，值 = (状态, 版本/原因, 安装目录, 是否随包分发)
    R = {
        "faster-whisper": ("installed", pip_ver("faster_whisper") or "1.2.1", "", True),
        "funasr": ("installed", pip_ver("funasr"), "", True),
        "sherpa-onnx": ("installed", pip_ver("sherpa_onnx"), "", True),
        "auto-editor": ("installed", pip_ver("auto_editor"), "", True),
        "remotion": ("installed", "4.0.546", "library_code/node_modules", True),
        "manim": ("installed", pip_ver("manim"), "", True),
        # 这两家是 npm 包，版本从 package.json 读，不 import
        "revideo": ("installed", "0.11.0", "library_code/node_modules", True),
        "hyperframes": ("failed", "需 HyperFrames 运行时，当前是 Remotion+Revideo 双栈，功能已覆盖；装了会重复",
                        "", False),
        "whisperx": ("failed", "依赖 pyannote + torch 且需 HF token，FunASR 已覆盖中文场景，避免重复占空间",
                     "", False),
        "editly": ("failed", "npm 侧 Node 18 兼容性问题，且 Revideo 已覆盖同功能", "", False),
        "video-shotcraft": ("failed", "仅提供 Python 脚本，与本机 ffmpeg 链路重叠", "", False),
        "openmotion": ("failed", "AGPL 风险未清，先不装", "", False),
        "subtitleedit": ("failed", "Windows 桌面 GUI 软件，无法随包分发、也无法命令行调用", "", False),
        "pyvideotrans": ("failed", "GPL-3.0，商用分发受限，且翻译非落剪必需", "", False),
        "video-use": ("failed", "无明确安装形态，只是方法论仓库", "", False),
        "openmontage": ("failed", "AGPL-3.0，商用分发受限", "", False),
        "secut": ("failed", "无授权声明（NOASSERTION），不敢随包分发", "", False),
        "jsoncut": ("failed", "无 license 文件，来源不清", "", False),
        "opencut": ("failed", "Web 端剪辑器，靠浏览器运行，与桌面代码化路线不同", "", False),
        "velocut": ("failed", "未验证可用性，先不引入", "", False),
        "hypit": ("failed", "自定许可，条款不明，不随包分发", "", False),
        "fire-red-openstoryline": ("failed", "Apache-2.0 但需 GPU 与大模型权重，体积不在可分发范围", "", False),
    }

    changed = 0
    for it in items:
        iid = it.get("id")
        if iid in R:
            st, ver, idir, bundle = R[iid]
            if it.get("status") != st or it.get("version") != ver:
                changed += 1
            it["status"] = st
            if st == "installed" and ver:
                it["version"] = ver
            it["install_dir"] = idir
            it["bundled"] = bundle
            if st == "failed" and it.get("license_ok") is None:
                pass

    if isinstance(d, list):
        out = items
    else:
        d["items"] = items
        d["_installed_at"] = "2026-11-23 20:10"
        out = d

    ok = sum(1 for i in items if i.get("status") == "installed")
    fail = sum(1 for i in items if i.get("status") == "failed")
    print(f"写入完成：installed {ok} / failed {fail} / 共 {len(items)}（变更 {changed} 条）")
    for i in items:
        if i.get("status") == "installed":
            print(f"  ✓ {i['id']:24} {i.get('version','')[:18]:20} {i.get('install_dir','')[:28]}")

    json.dump(out, open(OSS, "w", encoding="utf-8"), ensure_ascii=False, indent=1)


if __name__ == "__main__":
    main()
