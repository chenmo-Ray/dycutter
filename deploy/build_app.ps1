# ============================================================================
#  落剪 LuoJian · 生成安装包用的 dist 目录
#  ---------------------------------------------------------------------------
#  用法（在项目根打开 PowerShell）：
#      powershell -ExecutionPolicy Bypass -File deploy\build_app.ps1
#  产出：
#      dist\LuoJian\        ← 可直接运行的便携目录（双击 启动落剪.cmd 就能开）
#  然后：
#      ISCC.exe deploy\installer.iss     ← 打成安装包
#
#  设计取舍：不跑 PyInstaller，直接把「解释器 + site-packages」原样搬。
#  原因见 installer.iss 顶部注释：torch/funasr 这类 C 扩展靠静态分析必漏。
# ============================================================================
param(
  [string]$OutDir = "",
  [string]$PythonDir = "",      # 解释器目录。不传就取 PATH 里的 python；
                                # 本机 PATH 里可能是别的 Python（没装依赖），这时必须显式传
  [switch]$SkipRuntime,        # 依赖没变时可跳过 2G 的复制，省时间
  [switch]$KeepDist
)

$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent (Split-Path -Parent $MyInvocation.MyCommand.Path)
Set-Location $Root

if (-not $OutDir) { $OutDir = Join-Path $Root "dist\LuoJian" }

function Step($t) { Write-Host ""; Write-Host "== $t" -ForegroundColor Cyan }
function Info($t) { Write-Host "   $t" -ForegroundColor DarkGray }

# robocopy 的退出码 0-7 都算成功（1=有复制，2=有额外文件，3=两者）
function RC($code) {
  if ($code -ge 8) { throw "robocopy 失败，退出码 $code" }
}

function SizeBytes($p) {
  if (-not (Test-Path $p)) { return 0 }
  $b = (Get-ChildItem $p -Recurse -File -Force -ErrorAction SilentlyContinue |
        Measure-Object -Property Length -Sum).Sum
  if (-not $b) { return 0 }
  return [int64]$b
}
# 注意：别在这里先换成 GB 再返回 —— 1.1M 的目录会被 round 成 0.00 GB，
# 后面再乘 1024 得到 0 MB，看着像「没复制进去」，白查半天。
function MB($p) { return [math]::Round((SizeBytes $p) / 1MB, 1) }
function GB($p) { return [math]::Round((SizeBytes $p) / 1GB, 2) }

# ── 0. 前置检查 ────────────────────────────────────────────────────────────
Step "0. 环境检查"
if (-not $PythonDir) { $PythonDir = (& python -c "import sys;print(sys.prefix)").Trim() }
$PyDir = $PythonDir
$PyExe = Join-Path $PyDir "python.exe"
$PyW = Join-Path $PyDir "pythonw.exe"
if (-not (Test-Path $PyW)) { throw "找不到 pythonw.exe：$PyW（用 -PythonDir 指定解释器目录）" }
Info "解释器：$PyDir"

foreach ($need in @("torch", "funasr", "webview", "av", "librosa", "soundfile")) {
  # *> $null 把 stderr 一起吞掉：PowerShell 会把原生命令的 stderr 当错误记录抛出来，
  # 不加这句，正常失败也会红一片，看不出真正原因
  & $PyExe -c "import $need" *> $null
  if ($LASTEXITCODE -ne 0) { throw "这个解释器里缺依赖：$need（用 -PythonDir 指向装好依赖的那个）" }
}
Info "关键依赖齐全：torch / funasr / webview / av / librosa / soundfile"

if (-not (Test-Path (Join-Path $Root "bin\ffmpeg.exe"))) {
  throw "缺 bin\ffmpeg.exe。把 ffmpeg.exe 和 ffprobe.exe 放进 bin\ 再跑。"
}
Info "包内 ffmpeg：$((Get-Item (Join-Path $Root 'bin\ffmpeg.exe')).Length / 1MB) MB"

# ── 1. 清空输出目录 ────────────────────────────────────────────────────────
Step "1. 清理输出目录"
if ((Test-Path $OutDir) -and (-not $KeepDist)) {
  Remove-Item $OutDir -Recurse -Force
  Info "已删除旧的 $OutDir"
}
New-Item -ItemType Directory -Force -Path $OutDir | Out-Null

# ── 2. 便携解释器（含 site-packages，约 2.3G）──────────────────────────────
if ($SkipRuntime) {
  Step "2. 跳过 runtime（-SkipRuntime）"
} else {
  Step "2. 复制便携 Python 运行时（这一步最慢，2G+，耐心等）"
  $rt = Join-Path $OutDir "runtime"
  # 排除：缓存、测试、tk 演示、头文件、静态库、Scripts 里的 pip 缓存
  # 保留：Lib\site-packages 全部 —— 依赖一个都不能少
  $null = robocopy $PyDir $rt /E /NFL /NDL /NJH /NJS /NP /MT:8 `
    /XD "__pycache__" "test" "tests" "idlelib" "turtledemo" "include" "libs" `
    /XF "*.pyc" "*.pyo" "python3.cmd"
  RC $LASTEXITCODE
  Info "runtime 完成：$(GB $rt) GB"
}

# ── 3. 业务代码（白名单，绝不整目录搬）────────────────────────────────────
Step "3. 复制业务代码"
# 只搬这些 —— 根目录里全是 _check_*.js / _shot*.js 调试文件，整搬会带进包
$dirs = @("workbench", "design", "ai", "capture", "engine", "config",
          "library_templates", "rules")
# 排除：用户产物、调试探针、缩略图、快照、key、缓存、日志
$xd = @("__pycache__", "_trash", "_prof_seek", "_snapshots", "thumbnails",
        "keys", "node_modules", ".git", "_out")
$xf = @("*.pyc", "*.pyo", "*.log", "*.key", ".DS_Store")

foreach ($d in $dirs) {
  $src = Join-Path $Root $d
  if (-not (Test-Path $src)) { Info "跳过（不存在）：$d"; continue }
  # 注意：/XD /XF 后面直接跟数组变量，PowerShell 会展开成多个参数；
  # 写成 @xd 是 splatting 语法，对原生命令会当字面量，导致排除失效。
  $null = robocopy $src (Join-Path $OutDir $d) /E /NFL /NDL /NJH /NJS /NP /MT:4 /XD $xd /XF $xf
  RC $LASTEXITCODE
  Info ("{0,-18} {1} MB" -f $d, (MB (Join-Path $OutDir $d)))
}

# 根目录的单文件（CLI 入口 + ffmpeg 定位）
# 注意：scene.js / film.js 在 workbench\web\ 里，已经随 workbench 复制过去了，
#       不要在根目录找 —— 那是版本演化留下的错误印象，在这找只会误报「缺失」。
Step "4. 复制根目录文件"
$files = @("dycut.py", "ffbin.py", "skeleton.py", "structure.py", "subtitle.py")
foreach ($f in $files) {
  $p = Join-Path $Root $f
  if (Test-Path $p) { Copy-Item $p (Join-Path $OutDir $f) -Force; Info "√ $f" }
  else { Info "缺（跳过）：$f" }
}

# 版式唯一来源必须存在，缺了渲染就出不了画面，这里硬校验
$musts = @(
  "workbench\web\scene.js",
  "workbench\web\film.js",
  "workbench\web\index.html",
  "workbench\server.py",
  "workbench\desktop.py",
  "design\render.py",
  "ffbin.py"
)
foreach ($m in $musts) {
  if (-not (Test-Path (Join-Path $OutDir $m))) { throw "打包缺关键文件：$m（渲染会失败，必须修）" }
}
Info "关键文件校验通过（scene.js / film.js / server.py / render.py …）"

# bin（ffmpeg/ffprobe）
$null = robocopy (Join-Path $Root "bin") (Join-Path $OutDir "bin") /E /NFL /NDL /NJH /NJS /NP
RC $LASTEXITCODE
Info "bin: $(GB (Join-Path $OutDir 'bin')) GB"

# ── 5. 清掉 data 里属于开发机的东西 ────────────────────────────────────────
# 这一段是「测试数据会不会进安装包」的答案所在：
# 凡是带开发机绝对路径、带我自己片子记录的，一律清掉或重置成空壳。
Step "5. 清理开发机残留"
$dataDst = Join-Path $OutDir "workbench\data"

# 5.1 直接删的
foreach ($junk in @("thumbnails", "_snapshots", "_cfg_backup", "runtime.log")) {
  $p = Join-Path $dataDst $junk
  if (Test-Path $p) { Remove-Item $p -Recurse -Force; Info "删除 data\$junk" }
}

# 5.2 settings.json：必须删掉 storage_root
#     它存的是 D:\WorkBuddy工作空间\...\_tasks 这种开发机绝对路径，
#     带进包后用户装完会看到一堆指向别人电脑的任务，甚至能点到不存在的目录。
$sp = Join-Path $dataDst "settings.json"
if (Test-Path $sp) {
  try {
    $s = Get-Content $sp -Raw -Encoding UTF8 | ConvertFrom-Json
    $s.PSObject.Properties.Remove("storage_root")
    ($s | ConvertTo-Json -Depth 6) | Set-Content $sp -Encoding UTF8
    Info "settings.json：已移除开发机 storage_root（改用安装时选的项目目录）"
  } catch {
    Remove-Item $sp -Force
    Info "settings.json：解析失败，直接删除（启动时按默认生成）"
  }
}

# 5.3 用户运行数据重置成空壳（注意各自的真实结构，不能一律写空数组）
$resets = @{
  "tasks.json"   = "[]"              # 是数组，不是 {tasks:[]}
  "mounts.json"  = "[]"
  "publish.json" = '{"items":[]}'    # 发布台账
  "plan.json"    = '{"daily":{}}'    # 每日计划
}
foreach ($k in $resets.Keys) {
  $p = Join-Path $dataDst $k
  Set-Content $p $resets[$k] -Encoding UTF8
  Info "重置 data\$k → $($resets[$k])"
}

# 5.4 进化层待确认池：里面有开发机攒的规律，别带给用户
$evo = Join-Path $dataDst "evolution"
if (Test-Path $evo) {
  Remove-Item $evo -Recurse -Force
  Info "删除 data\evolution（进化层待确认池）"
}

# 5.4b 能力清单：记的是开发机的 skills 目录（C:\Users\...\.workbuddy\skills\...），
#       用户机器上根本不存在，带过去会在界面上显示一堆点不开的死路径。
$cp = Join-Path $dataDst "capabilities.json"
if (Test-Path $cp) {
  try {
    $c = Get-Content $cp -Raw -Encoding UTF8 | ConvertFrom-Json
    $c.skills = @()
    ($c | ConvertTo-Json -Depth 6) | Set-Content $cp -Encoding UTF8
    Info "capabilities.json：已清空开发机 skills 清单"
  } catch {
    Set-Content $cp '{"skills":[],"mcps":[],"apis":[],"containers":[]}' -Encoding UTF8
    Info "capabilities.json：解析失败，重置为空壳"
  }
}

# 5.5 硬校验：清理完不许还有开发机路径漏进来
$leak = Select-String -Path (Join-Path $dataDst "*.json") -Pattern "WorkBuddy工作空间|Administrator\\\\" -SimpleMatch:$false -ErrorAction SilentlyContinue
if ($leak) {
  Info "警告：以下文件仍含本机路径，请人工确认"
  $leak | ForEach-Object { Info ("  {0}:{1}" -f $_.Filename, $_.LineNumber) }
} else {
  Info "路径泄漏检查：干净"
}

# ── 6. 便携启动脚本 + 首次使用说明 ────────────────────────────────────────
Step "6. 写启动脚本与说明"
$cmd = @'
@echo off
cd /d "%~dp0"
start "" "runtime\pythonw.exe" -m workbench.desktop --port 5190
'@
Set-Content (Join-Path $OutDir "启动落剪.cmd") $cmd -Encoding Default
Info "启动落剪.cmd"

# 首次使用说明：安装包里读它，便携版也读它
$readme = Join-Path $Root "deploy\README_首次使用.txt"
if (Test-Path $readme) { Copy-Item $readme (Join-Path $OutDir "README_首次使用.txt") -Force; Info "README_首次使用.txt" }

# ── 7. 自检：产物能否真的起来 ─────────────────────────────────────────────
Step "7. 冒烟测试（用打包后的解释器跑一次）"
$pywOut = Join-Path $OutDir "runtime\python.exe"
$check = & $pywOut -c @"
import sys, os
sys.path.insert(0, r'$OutDir')
import ffbin
p, first, src = ffbin.version()
print('ffmpeg:', src, p)
print('ver:', first[:60])
import webview, av, librosa
print('deps: ok')
"@
$check | ForEach-Object { Info $_ }

# ── 8. 汇总 ───────────────────────────────────────────────────────────────
Step "8. 完成"
$total = GB $OutDir
Write-Host ("   dist 总大小：{0} GB" -f $total) -ForegroundColor Green
Write-Host ("   位置：{0}" -f $OutDir) -ForegroundColor Green
Write-Host ""
Write-Host "   下一步：编译安装包" -ForegroundColor Yellow
Write-Host "     ISCC.exe deploy\installer.iss"
Write-Host "   或先直接双击试跑：$OutDir\启动落剪.cmd"
Write-Host ""
if ($total -gt 2) {
  Write-Host "   注意：Inno Setup 单包上限 2GB，dist 已超过。" -ForegroundColor Yellow
  Write-Host "   如果编译报『文件太大』，把 installer.iss 里的 DiskSpanning 打开分卷。" -ForegroundColor Yellow
}
