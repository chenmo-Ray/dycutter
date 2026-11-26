# 落剪 LuoJian · 对外部署打包清单

> 生成时间：2026-11-23 20:20 ｜ 由 `python -m workbench.build_manifest` 自动导出
> 原则：所有版本号来自**实测**（pip list / package.json），不是手写。

## 一、目标

打成一个能装到别人机器上、**功能与开发机完全一致**的安装包（EXE 安装器或 Docker 镜像）。
装完打开就能：口播转写 → 蒸馏文案 → 风格编排 → 渲染成片 → 自检 → 打包发布。

## 二、必须随包的资源

| 资源 | 打包位置 | 体积 | 为什么必需 |
|---|---|---|---|
| Python 解释器 + 全部依赖 | `venv/ 或 PyInstaller 冻结` | — | 必需：没有它程序起不来 |
| ffmpeg 二进制 | `系统 PATH 或随包 bin/ffmpeg.exe` | — | 必需：渲染、转码、抽帧全靠它 |
| library_code/node_modules | `node_modules/` | 1.0G | 必需：Remotion/Revideo 渲染视觉动效 |
| library_templates | `library_templates/` | 10.5M | 必需：基础风格模板库（AI 抄现成组件用） |
| whisper 模型 | `models/faster-whisper-small/` | — | 必需：语音转文字。也可部署后首次运行自动下载（约 464M） |
| workbench/data/*.json | `data/` | 34.8K | 必需：零件库/风格库/文案规则/渠道配置 |
| workbench/web 前端 | `workbench/web/` | 625.8K | 必需：整个界面 |
| config/ | `config/` | 3.1K | 必需：ai.json（渠道与阶段模型）。**key 不要打进公开镜像** |
| scene.js / film.js + design/ | `原样` | 16.2K | 必需：版式唯一来源，缺了渲染不出画面 |

## 三、明确不打包（附原因）

| 不打包的东西 | 原因 |
|---|---|
| library_code/node_modules 里的 dev 依赖 | 打之前跑 npm prune --production 减体积 |
| C:/Users/.../.cache/huggingface | 模型缓存别整目录搬，只搬要用的那一个模型 |
| _t/ 测试素材 | 保温杯素材已废弃，不随包发 |
| _tasks/ 任务产物 | 用户自己的片子，不进安装包 |
| _ui_shots/ 截图 | 调试留档，不随包 |
| config/keys/*.key | **用户的 key 绝不能打进分发包**，部署后由用户自己填 |

## 四、实测体积

| 目录 | 体积 |
|---|---|
| `library_code/node_modules` | 1.0G |
| `library_templates` | 10.5M |
| `library_templates/文件数` | 0.0B |
| `design` | 142.0K |
| `workbench` | 1013.9K |
| `workbench/data` | 34.8K |
| `workbench/web` | 625.8K |
| `config` | 3.1K |
| `scene.js+film.js` | 16.2K |
| `library_templates` 文件数 | 204 个 |
| Python 依赖 | 133 个包 |
| npm 依赖 | 10 个核心包 |

## 五、核心依赖（剔掉传递依赖后的真实必需项）

| 包 | 版本 | 干什么 |
|---|---|---|
| `pywebview` | 6.2.1 | 桌面窗口壳（本机 Python 3.13 自带可用的唯一 GUI 方案） |
| `torch` | 2.15.0+cpu | FunASR 推理底座（CPU 版，GPU 版换索引） |
| `funasr` | 1.4.28 | 中文语音识别（口播转写主力，比 Whisper 中文更准） |
| `faster-whisper` | 1.2.1 | Whisper CTranslate2 加速版（多语种 + 词级时间戳） |
| `librosa` | 1.0.1 | 节拍分析（卡点靠它出节拍表） |
| `soundfile` | 0.14.0 | 音频读写（librosa 的 IO 层） |
| `manim` | 0.22.1 | 数学/公式动画引擎（公式逐步出现） |
| `auto-editor` | 29.3.1 | 静音裁剪（去气口/去静默，命令行直调） |
| `av` | 19.0.2 | PyAV，视频解码（抽帧与元数据） |
| `numpy` | 2.5.5 | 数值计算底座 |
| `pillow` | 13.0.0 | 图像处理（缩略图/自检截图） |
| `onnxruntime` | 1.32.0 | ONNX 推理运行时 |

## 六、打包步骤（PyInstaller 路线）

```bash
# 1. 建干净环境并按锁文件装依赖
python -m venv build_venv
build_venv\Scripts\pip install -r deploy/requirements.lock.txt

# 2. 前端依赖（只留运行时，减体积）
cd library_code && npm ci && npm prune --production && cd ..

# 3. 打主程序（onedir 比 onefile 启动快，且 node_modules 要随包）
build_venv\Scripts\pyinstaller --noconfirm --onedir \
  --add-data "workbench/web;workbench/web" \
  --add-data "library_templates;library_templates" \
  --add-data "library_code;library_code" \
  --add-data "design;design" \
  --add-binary "ffmpeg.exe;." \
  --name LuoJian workbench/desktop.py
```

## 七、镜像路线（Docker，体积更可控）

```dockerfile
FROM python:3.13-slim
RUN apt-get update && apt-get install -y ffmpeg nodejs npm && rm -rf /var/lib/apt/lists/*
COPY deploy/requirements.lock.txt /tmp/
RUN pip install -r /tmp/requirements.lock.txt
WORKDIR /app
COPY . .
RUN cd library_code && npm ci && npm prune --production
# 桌面壳在容器里跑不了（没有显示器）；镜像路线只跑 server + 浏览器访问
CMD ["python", "-m", "workbench.server", "--port", "5190", "--host", "0.0.0.0"]
```

## 八、部署后用户要自己做的三件事

1. **填 key**：打开「模型·Key」→ 选渠道 → 粘 key → 测连通（七个渠道任选，key 不进安装包）
2. **挂素材目录**：素材页「＋挂载文件夹」选自己的素材库（只读引用，不进包）
3. **首次转写会下模型**：whisper small 约 464M，可提前放进 `models/` 随包发

## 九、部署后的自检清单

| 检查项 | 怎么验 |
|---|---|
| 桌面窗口能开 | 双击 exe，1560×940 窗口出现、无小黑框 |
| ffmpeg 在 | 工作页面点「直接渲染」，能出 mp4 |
| 模型通道通 | 模型·Key 点「测连通」，返回「收到」 |
| 语音转写能跑 | 传一段音频，转写产出带时间戳文本 |
| 视觉渲染能跑 | library_code 里 npx remotion render 出一帧 |
| 模板库在 | 规则·库 → 模板库 tab，10 个模板、能读源码 |
| 数据落盘 | 建个任务，workbench/data/tasks.json 有记录 |
