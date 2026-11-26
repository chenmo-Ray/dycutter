"""workbench/build_manifest.py —— 生成「对外部署打包清单」

为什么要有这个：
  用户的要求是「打包成 EXE 或镜像时，这些都要打到包里，保证部署后功能完整」。
  但打包之前必须先有一份**基于实测版本**的清单，否则别人在另一台机器上
  复现出来的环境跟你不是同一个。

这份脚本干三件事：
  1. 导出 pip 真实版本 → requirements.lock.txt（可精确复现）
  2. 导出 npm 真实版本 → package.lock.json
  3. 生成 manifest.md，写清楚：要打什么、多大、哪些不打包、怎么装

铁律：所有版本号来自实测（pip list / package.json），不手写。
"""
import json
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
DATA = os.path.join(HERE, "data")
OUT = os.path.join(ROOT, "deploy")


def pip_freeze() -> list:
    r = subprocess.run([sys.executable, "-m", "pip", "list", "--format=freeze"],
                       capture_output=True, text=True, timeout=180)
    return [ln for ln in (r.stdout or "").splitlines() if "==" in ln]


def npm_deps() -> dict:
    p = os.path.join(ROOT, "library_code", "package.json")
    if not os.path.exists(p):
        return {}
    return json.load(open(p, encoding="utf-8")).get("dependencies", {})


def dir_size(p: str) -> int:
    if not os.path.isdir(p):
        return 0
    total = 0
    for dp, _, fns in os.walk(p):
        for fn in fns:
            try:
                total += os.path.getsize(os.path.join(dp, fn))
            except OSError:
                pass
    return total


def human(n: int) -> str:
    for unit in ("B", "K", "M", "G"):
        if n < 1024:
            return f"{n:.1f}{unit}"
        n /= 1024
    return f"{n:.1f}T"


# 必须随包分发的资源（缺一样，部署后功能就不完整）
# 第三列写死对应的体积键，避免字符串模糊匹配错位
RESOURCES = [
    ("Python 解释器 + 全部依赖", "venv/ 或 PyInstaller 冻结", "", "必需：没有它程序起不来"),
    ("ffmpeg 二进制", "系统 PATH 或随包 bin/ffmpeg.exe", "", "必需：渲染、转码、抽帧全靠它"),
    ("library_code/node_modules", "node_modules/", "library_code/node_modules",
     "必需：Remotion/Revideo 渲染视觉动效"),
    ("library_templates", "library_templates/", "library_templates",
     "必需：基础风格模板库（AI 抄现成组件用）"),
    ("whisper 模型", "models/faster-whisper-small/", "",
     "必需：语音转文字。也可部署后首次运行自动下载（约 464M）"),
    ("workbench/data/*.json", "data/", "workbench/data",
     "必需：零件库/风格库/文案规则/渠道配置"),
    ("workbench/web 前端", "workbench/web/", "workbench/web",
     "必需：整个界面"),
    ("config/", "config/", "config",
     "必需：ai.json（渠道与阶段模型）。**key 不要打进公开镜像**"),
    ("scene.js / film.js + design/", "原样", "scene.js+film.js",
     "必需：版式唯一来源，缺了渲染不出画面"),
]

# 明确不打包（写了原因，避免下次重复纠结）
EXCLUDE = [
    ("library_code/node_modules 里的 dev 依赖", "打之前跑 npm prune --production 减体积"),
    ("C:/Users/.../.cache/huggingface", "模型缓存别整目录搬，只搬要用的那一个模型"),
    ("_t/ 测试素材", "保温杯素材已废弃，不随包发"),
    ("_tasks/ 任务产物", "用户自己的片子，不进安装包"),
    ("_ui_shots/ 截图", "调试留档，不随包"),
    ("config/keys/*.key", "**用户的 key 绝不能打进分发包**，部署后由用户自己填"),
]


def main():
    os.makedirs(OUT, exist_ok=True)

    # ── ① pip 锁
    pk = pip_freeze()
    with open(os.path.join(OUT, "requirements.lock.txt"), "w", encoding="utf-8") as f:
        f.write("# 落剪 LuoJian · Python 依赖锁（实测导出，2026-11-23）\n")
        f.write("# 复现：pip install -r requirements.lock.txt\n")
        f.write("# 注意 torch 是 CPU 版；GPU 版要换索引 https://download.pytorch.org/whl/cu121\n\n")
        f.write("\n".join(pk) + "\n")

    # ── ② 核心依赖单独列（区分「必需」和「传递依赖」）
    CORE = {
        "pywebview": "桌面窗口壳（本机 Python 3.13 自带可用的唯一 GUI 方案）",
        "torch": "FunASR 推理底座（CPU 版，GPU 版换索引）",
        "funasr": "中文语音识别（口播转写主力，比 Whisper 中文更准）",
        "faster-whisper": "Whisper CTranslate2 加速版（多语种 + 词级时间戳）",
        "sherpa-onnx": "纯 ONNX 轻量推理，做可分发包时不依赖 torch",
        "librosa": "节拍分析（卡点靠它出节拍表）",
        "soundfile": "音频读写（librosa 的 IO 层）",
        "manim": "数学/公式动画引擎（公式逐步出现）",
        "auto-editor": "静音裁剪（去气口/去静默，命令行直调）",
        "av": "PyAV，视频解码（抽帧与元数据）",
        "numpy": "数值计算底座",
        "pillow": "图像处理（缩略图/自检截图）",
        "onnxruntime": "ONNX 推理运行时",
    }
    core_lines = []
    for pkg, why in CORE.items():
        hit = next((x for x in pk if x.lower().startswith(pkg.lower() + "==")), "")
        if hit:
            core_lines.append((hit, why))
    with open(os.path.join(OUT, "requirements.core.txt"), "w", encoding="utf-8") as f:
        f.write("# 落剪核心依赖（其余都是这几个的传递依赖）\n")
        for hit, why in core_lines:
            f.write(f"{hit:40} # {why}\n")

    # ── ③ npm 锁
    nd = npm_deps()
    with open(os.path.join(OUT, "package.lock.json"), "w", encoding="utf-8") as f:
        json.dump({"_note": "library_code 的真实依赖（实测），复现：cd library_code && npm install",
                   "dependencies": nd}, f, ensure_ascii=False, indent=2)

    # ── ④ manifest.md
    sizes = {
        "library_code/node_modules": dir_size(os.path.join(ROOT, "library_code", "node_modules")),
        "library_templates": dir_size(os.path.join(ROOT, "library_templates")),
        "library_templates/文件数": 0,
        "design": dir_size(os.path.join(ROOT, "design")),
        "workbench": dir_size(os.path.join(ROOT, "workbench")),
        "workbench/data": dir_size(os.path.join(ROOT, "workbench", "data")),
        "workbench/web": dir_size(os.path.join(ROOT, "workbench", "web")),
        "config": dir_size(os.path.join(ROOT, "config")),
        "scene.js+film.js": sum(
            os.path.getsize(os.path.join(ROOT, "workbench", "web", f))
            for f in ("scene.js", "film.js")
            if os.path.exists(os.path.join(ROOT, "workbench", "web", f))),
    }
    tpl_n = 0
    tdir = os.path.join(ROOT, "library_templates")
    if os.path.isdir(tdir):
        for dp, _, fns in os.walk(tdir):
            tpl_n += len(fns)

    L = []
    L.append("# 落剪 LuoJian · 对外部署打包清单")
    L.append("")
    L.append("> 生成时间：2026-11-23 20:20 ｜ 由 `python -m workbench.build_manifest` 自动导出")
    L.append("> 原则：所有版本号来自**实测**（pip list / package.json），不是手写。")
    L.append("")
    L.append("## 一、目标")
    L.append("")
    L.append("打成一个能装到别人机器上、**功能与开发机完全一致**的安装包（EXE 安装器或 Docker 镜像）。")
    L.append("装完打开就能：口播转写 → 蒸馏文案 → 风格编排 → 渲染成片 → 自检 → 打包发布。")
    L.append("")
    L.append("## 二、必须随包的资源")
    L.append("")
    L.append("| 资源 | 打包位置 | 体积 | 为什么必需 |")
    L.append("|---|---|---|---|")
    for name, where, size_key, why in RESOURCES:
        sz = human(sizes[size_key]) if size_key and size_key in sizes else "—"
        L.append(f"| {name} | `{where}` | {sz} | {why} |")
    L.append("")
    L.append("## 三、明确不打包（附原因）")
    L.append("")
    L.append("| 不打包的东西 | 原因 |")
    L.append("|---|---|")
    for a, b in EXCLUDE:
        L.append(f"| {a} | {b} |")
    L.append("")
    L.append("## 四、实测体积")
    L.append("")
    L.append("| 目录 | 体积 |")
    L.append("|---|---|")
    for k, v in sizes.items():
        L.append(f"| `{k}` | {human(v)} |")
    L.append(f"| `library_templates` 文件数 | {tpl_n} 个 |")
    L.append(f"| Python 依赖 | {len(pk)} 个包 |")
    L.append(f"| npm 依赖 | {len(nd)} 个核心包 |")
    L.append("")
    L.append("## 五、核心依赖（剔掉传递依赖后的真实必需项）")
    L.append("")
    L.append("| 包 | 版本 | 干什么 |")
    L.append("|---|---|---|")
    for hit, why in core_lines:
        nm, ver = hit.split("==", 1)
        L.append(f"| `{nm}` | {ver} | {why} |")
    L.append("")
    L.append("## 六、打包步骤（PyInstaller 路线）")
    L.append("")
    L.append("```bash")
    L.append("# 1. 建干净环境并按锁文件装依赖")
    L.append("python -m venv build_venv")
    L.append("build_venv\\Scripts\\pip install -r deploy/requirements.lock.txt")
    L.append("")
    L.append("# 2. 前端依赖（只留运行时，减体积）")
    L.append("cd library_code && npm ci && npm prune --production && cd ..")
    L.append("")
    L.append("# 3. 打主程序（onedir 比 onefile 启动快，且 node_modules 要随包）")
    L.append("build_venv\\Scripts\\pyinstaller --noconfirm --onedir \\")
    L.append("  --add-data \"workbench/web;workbench/web\" \\")
    L.append("  --add-data \"library_templates;library_templates\" \\")
    L.append("  --add-data \"library_code;library_code\" \\")
    L.append("  --add-data \"design;design\" \\")
    L.append("  --add-binary \"ffmpeg.exe;.\" \\")
    L.append("  --name LuoJian workbench/desktop.py")
    L.append("```")
    L.append("")
    L.append("## 七、镜像路线（Docker，体积更可控）")
    L.append("")
    L.append("```dockerfile")
    L.append("FROM python:3.13-slim")
    L.append("RUN apt-get update && apt-get install -y ffmpeg nodejs npm && rm -rf /var/lib/apt/lists/*")
    L.append("COPY deploy/requirements.lock.txt /tmp/")
    L.append("RUN pip install -r /tmp/requirements.lock.txt")
    L.append("WORKDIR /app")
    L.append("COPY . .")
    L.append("RUN cd library_code && npm ci && npm prune --production")
    L.append("# 桌面壳在容器里跑不了（没有显示器）；镜像路线只跑 server + 浏览器访问")
    L.append("CMD [\"python\", \"-m\", \"workbench.server\", \"--port\", \"5190\", \"--host\", \"0.0.0.0\"]")
    L.append("```")
    L.append("")
    L.append("## 八、部署后用户要自己做的三件事")
    L.append("")
    L.append("1. **填 key**：打开「模型·Key」→ 选渠道 → 粘 key → 测连通（七个渠道任选，key 不进安装包）")
    L.append("2. **挂素材目录**：素材页「＋挂载文件夹」选自己的素材库（只读引用，不进包）")
    L.append("3. **首次转写会下模型**：whisper small 约 464M，可提前放进 `models/` 随包发")
    L.append("")
    L.append("## 九、部署后的自检清单")
    L.append("")
    L.append("| 检查项 | 怎么验 |")
    L.append("|---|---|")
    L.append("| 桌面窗口能开 | 双击 exe，1560×940 窗口出现、无小黑框 |")
    L.append("| ffmpeg 在 | 工作页面点「直接渲染」，能出 mp4 |")
    L.append("| 模型通道通 | 模型·Key 点「测连通」，返回「收到」 |")
    L.append("| 语音转写能跑 | 传一段音频，转写产出带时间戳文本 |")
    L.append("| 视觉渲染能跑 | library_code 里 npx remotion render 出一帧 |")
    L.append("| 模板库在 | 规则·库 → 模板库 tab，10 个模板、能读源码 |")
    L.append("| 数据落盘 | 建个任务，workbench/data/tasks.json 有记录 |")
    L.append("")

    with open(os.path.join(OUT, "manifest.md"), "w", encoding="utf-8") as f:
        f.write("\n".join(L))

    print(f"已生成 {OUT}/")
    print(f"  requirements.lock.txt  {len(pk)} 个包")
    print(f"  requirements.core.txt  {len(core_lines)} 个核心包")
    print(f"  package.lock.json      {len(nd)} 个 npm 依赖")
    print(f"  manifest.md            {len(L)} 行")
    print("\n实测体积：")
    for k, v in sizes.items():
        print(f"  {k:30} {human(v)}")


if __name__ == "__main__":
    main()
