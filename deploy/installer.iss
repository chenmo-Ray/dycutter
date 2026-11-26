; ============================================================================
;  落剪 LuoJian · Inno Setup 安装向导
;  ---------------------------------------------------------------------------
;  编译：用 Inno Setup 6（ISCC.exe install.iss）
;  前置：先跑 deploy\build_app.ps1，生成 ..\dist\LuoJian\ 目录
;
;  为什么不用 PyInstaller 单 exe：
;    本项目的重依赖（torch / funasr / onnxruntime / av / librosa）全是 C 扩展，
;    PyInstaller 靠静态分析猜 import，漏一个就是「装完双击没反应」。
;    这里改成把「解释器 + site-packages」原样搬走，一个都不可能漏。
;    代价是体积大（约 2.6G 解压后），换的是「装上一定能跑」。
;
;  安装后目录：
;    {app}\runtime\pythonw.exe        便携解释器（无控制台窗口）
;    {app}\workbench\web\             整个界面
;    {app}\bin\ffmpeg.exe             内置 ffmpeg（用户不用自己装）
;    {app}\config\                    渠道与阶段模型（不含 key）
;    {userdocs}\落剪项目\              用户数据：任务/素材/成片（卸载不删）
; ============================================================================

#define AppName        "落剪"
#define AppNameFull    "落剪 LuoJian"
#define AppNameSub     "口播剪辑工作台"
#define AppVer         "0.1.0"
#define AppPub         "落剪工作室"
#define AppExe         "runtime\pythonw.exe"
#define AppArgs        "-m workbench.desktop --port 5190"
#define AppIcon        "..\workbench\web\logo.ico"
#define DistDir        "..\dist\LuoJian"

[Setup]
; AppId 一旦发布就不能再改，否则升级会变成「装了两份」
AppId={{A7C31E52-9D4B-4F6A-8C21-3B5E7D904F18}
AppName={#AppNameFull}
AppVersion={#AppVer}
AppVerName={#AppNameFull} {#AppVer}
AppPublisher={#AppPub}
AppComments={#AppNameSub}
VersionInfoVersion={#AppVer}

; 装到用户目录 + 不要管理员权限：UAC 弹窗是流失率最高的一步
DefaultDirName={localappdata}\LuoJian
DefaultGroupName={#AppName}
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog

; 向导外观
WizardStyle=modern
WizardSizePercent=110
DisableProgramGroupPage=yes
DisableWelcomePage=no
ShowLanguageDialog=no

; 输出
OutputDir=out
OutputBaseFilename=落剪_安装包_{#AppVer}
SetupIconFile={#AppIcon}
UninstallDisplayIcon={app}\workbench\web\logo.ico
UninstallDisplayName={#AppNameFull}

; 压缩：包里有 2G+ 的 .pyd/.dll，lzma2/max 会把编译时间拉到半小时以上，
; 实际收益只有几个百分点，所以用 normal。
; SolidCompression 必须关：整包连续压缩时 ISCC 会吃掉 4G+ 内存，
; 在 16G 的机器上容易直接崩掉。
; 注意：Inno Setup 上限是「压缩后的安装包」2GB（exe 格式限制），
;       本项目 dist 约 2.6G，压完约 1.2–1.5G，够用。
;       万一超了，把下面的 DiskSpanning 打开分卷。
Compression=lzma2/normal
SolidCompression=no
; DiskSpanning=yes
; DiskSliceSize=2000000000

; 只支持 64 位（依赖里 torch 是 x64 的）
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible

; 卸载时如果软件还开着，让它先关（否则 .pyd 被占用删不掉）
CloseApplications=yes
RestartApplications=no

[Languages]
; Inno 内置没有简体中文，用英文语言包 + 下面 [Messages] 全量覆盖中文。
; 好处：不用随包分发第三方 .isl，也不会因 .isl 版本不匹配而报错。
Name: "en"; MessagesFile: "compiler:Default.isl"

[Messages]
; ── 向导按钮与标题 ──
SetupAppTitle=安装程序
SetupWindowTitle=安装 %1
UninstallAppTitle=卸载
UninstallAppFullTitle=卸载 %1
ButtonNext=下一步(&N) >
ButtonBack=< 上一步(&B)
ButtonInstall=开始安装(&I)
ButtonFinish=完成(&F)
ButtonCancel=取消
ButtonBrowse=浏览(&B)...
ButtonYes=是(&Y)
ButtonNo=否(&N)
ButtonOK=确定
ExitSetupTitle=退出安装
ExitSetupMessage=安装还没完成。现在退出，落剪不会被安装。%n%n确定要退出吗？
ConfirmUninstall=确定要卸载 %1 吗？%n%n你的项目、素材和成片不会被删除。
UninstalledAll=%1 已卸载完成。%n%n项目数据仍保留在原处，需要时手动删除即可。
UninstalledMost=%1 卸载完成。%n%n少数文件删不掉（可能正被占用），可以手动清理。

; ── ① 欢迎页 ──
WelcomeLabel1=欢迎安装 [name]
WelcomeLabel2=这是给口播创作者用的剪辑工作台：%n%n  填一条抖音链接  ->  蒸馏文案 / 反拆画面  ->  AI 编排  ->  渲染成片%n%n装完之后只要做三件事：填 API key、挂素材目录、跑一条片子。%n%n点「下一步」开始。

; ── ② 安装位置 ──
WizardSelectDir=选择安装位置
SelectDirDesc=落剪的程序文件装到哪里？
SelectDirLabel3=安装程序会把落剪装到下面的文件夹。%n%n程序和你自己的片子是分开放的：程序装这里，片子在下一步选的地方。这样以后升级、卸载都不会碰到你的素材。
SelectDirBrowseLabel=点「浏览」换一个位置，或直接点「下一步」。
DiskSpaceMBLabel=至少需要 [mb] MB 磁盘空间。

; ── ④ 附加任务 ──
WizardSelectTasks=选择附加任务
SelectTasksDesc=还要做哪些事？
SelectTasksLabel2=勾选你想让安装程序顺手做完的事，之后都能改：

; ── ⑤ 准备安装 ──
WizardReady=准备就绪
ReadyLabel1=安装程序已经准备好，马上开始装 [name]。
ReadyLabel2a=点「开始安装」写入文件；想改哪一步就点「上一步」。
ReadyLabel2b=点「开始安装」写入文件。
PreparingDesc=正在准备安装 [name]。
ReadyMemoDir=安装位置：
ReadyMemoGroup=开始菜单文件夹：
ReadyMemoTasks=附加任务：

; ── ⑥ 安装中 ──
WizardInstalling=正在安装
InstallingLabel=正在往你的电脑里写文件，这一步要几分钟（体积大，别急着关窗口）。
StatusExtractFiles=正在释放：%1
StatusCreateIcons=正在创建快捷方式…
StatusCreateRegistryEntries=正在写注册表…

; ── ⑦ 完成 ──
FinishedHeadingLabel=[name] 装好了
FinishedLabel=点「完成」关掉安装程序。%n%n第一次打开建议先做三步：%n    1. 顶栏「设置」-> 填火山方舟 API key%n    2. 左侧「素材」-> 挂载你的素材文件夹%n    3. 新建任务，丢一条抖音链接进去试跑
ClickFinish=点「完成」退出安装程序。

; ── 附加任务文案 ──
; ★ 必须放 [CustomMessages]（Inno 自带的 CreateDesktopIcon 就在 Default.isl 的
;   [CustomMessages] 段里）。写在 [Messages] 里会被判为未知消息名、
;   静默忽略，界面上照样显示英文 "Create a desktop shortcut"。
[CustomMessages]
CreateDesktopIcon=在桌面放一个「落剪」图标

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "附加任务："; Flags: checkedonce
Name: "quicklaunch"; Description: "在开始菜单顶部显示（常用）"; GroupDescription: "附加任务："; Flags: unchecked

[Files]
; 整个 dist 目录原样搬（内嵌 runtime / 源码 / bin / 前端 / 模板）
; Excludes 是兜底：build_app.ps1 直接拷源码时会把 __pycache__、*.bak、*.bad 带进来，
; 这些文件发到用户机器上没有意义（.bad 还是坏文件的备份），一律不进包
; ★ Excludes 里必须挡掉 key：用户在 dist 里测过、粘过 key 之后，
;   下次重跑打包会把 config\keys\*.key 和 config\ark.key 一起打进安装包 ——
;   那等于把自己的 API key 发给所有下载的人。这条是保险丝，别删。
Source: "{#DistDir}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs; Excludes: "__pycache__\*,*.pyc,*.bak,*.bad,keys\*,*.key"

; 安装说明（装完在开始菜单能看到）
Source: "README_首次使用.txt"; DestDir: "{app}"; Flags: ignoreversion

[Icons]
; 快捷方式指向 pythonw.exe（无控制台黑框），工作目录必须是 {app}，
; 否则 -m workbench.desktop 找不到包。图标用落剪自己的 .ico。
Name: "{group}\{#AppName}"; Filename: "{app}\{#AppExe}"; Parameters: "{#AppArgs}"; WorkingDir: "{app}"; IconFilename: "{app}\workbench\web\logo.ico"; Comment: "{#AppNameSub}"
Name: "{group}\首次使用说明"; Filename: "{app}\README_首次使用.txt"
Name: "{group}\卸载{#AppName}"; Filename: "{uninstallexe}"
Name: "{autodesktop}\{#AppName}"; Filename: "{app}\{#AppExe}"; Parameters: "{#AppArgs}"; WorkingDir: "{app}"; IconFilename: "{app}\workbench\web\logo.ico"; Tasks: desktopicon
Name: "{userprograms}\{#AppName}"; Filename: "{app}\{#AppExe}"; Parameters: "{#AppArgs}"; WorkingDir: "{app}"; IconFilename: "{app}\workbench\web\logo.ico"; Tasks: quicklaunch

[Run]
; 完成页勾选项：立即启动
Filename: "{app}\{#AppExe}"; Parameters: "{#AppArgs}"; WorkingDir: "{app}"; Description: "立即打开落剪"; Flags: nowait postinstall skipifsilent
Filename: "{app}\README_首次使用.txt"; Description: "看首次使用说明"; Flags: postinstall shellexec skipifsilent unchecked

[Registry]
; 记住用户选的数据目录，重装/升级时直接沿用
Root: HKCU; Subkey: "Software\LuoJian"; ValueType: string; ValueName: "DataDir"; ValueData: "{code:GetDataDir}"; Flags: uninsdeletevalue
Root: HKCU; Subkey: "Software\LuoJian"; ValueType: string; ValueName: "InstallDir"; ValueData: "{app}"; Flags: uninsdeletevalue
Root: HKCU; Subkey: "Software\LuoJian"; ValueType: string; ValueName: "Version"; ValueData: "{#AppVer}"; Flags: uninsdeletevalue

[UninstallDelete]
; 只清程序目录里的运行残留，绝不动用户数据目录
Type: filesandordirs; Name: "{app}\workbench\data\_snapshots"
Type: files;          Name: "{app}\_srv.log"
Type: dirifempty;     Name: "{app}"

[Code]
var
  DataDirPage: TInputDirWizardPage;
  WebView2Missing: Boolean;

{ ── JSON 字符串转义：反斜杠必须写成两个。
    不用 StringChange/StringChangeEx —— 这两个在不同 Inno 版本里一个是函数、
    一个是 var 参数的过程，签名不一致会直接 Type mismatch（本次就踩了）。 ── }
function JsonEsc(const S: String): String;
var
  I: Integer;
  C: Char;
begin
  Result := '';
  for I := 1 to Length(S) do
  begin
    C := S[I];
    if C = #92 then
      Result := Result + #92#92
    else
      Result := Result + C;
  end;
end;

{ ── 数据目录：默认 文档\落剪项目，重装时读上次的选择 ── }
function GetDataDir(Param: String): String;
begin
  if Assigned(DataDirPage) then
    Result := DataDirPage.Values[0]
  else
    Result := ExpandConstant('{userdocs}\落剪项目');
end;

procedure InitializeWizard;
var
  Prev: String;
begin
  DataDirPage := CreateInputDirPage(wpSelectTasks,
    '选择项目文件夹',
    '你的片子和素材放在哪里？',
    '落剪会在这里建任务、存素材索引、放成片。' + #13#10 +
    '它和程序目录是分开的：以后升级或卸载程序，这里的片子一个都不会少。',
    False, '');
  DataDirPage.Add('项目文件夹：');

  { 重装时沿用上次的选择，别让用户每次重新想 }
  if RegQueryStringValue(HKCU, 'Software\LuoJian', 'DataDir', Prev) and (Prev <> '') then
    DataDirPage.Values[0] := Prev
  else
    DataDirPage.Values[0] := ExpandConstant('{userdocs}\落剪项目');

  { WebView2 检查：Win10 1803 以下 / 精简版系统可能没有，
    没有的话窗口会一片空白，用户会以为装坏了。先记下来，装完提示。 }
  WebView2Missing := not (
    RegKeyExists(HKLM, 'SOFTWARE\WOW6432Node\Microsoft\EdgeUpdate\Clients\{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}') or
    RegKeyExists(HKLM, 'SOFTWARE\Microsoft\EdgeUpdate\Clients\{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}') or
    RegKeyExists(HKCU, 'SOFTWARE\Microsoft\EdgeUpdate\Clients\{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}')
  );
end;

{ 数据目录不允许为空、不允许塞进程序目录（升级会误删） }
function NextButtonClick(CurPageID: Integer): Boolean;
var
  D, A: String;
begin
  Result := True;
  if (CurPageID = DataDirPage.ID) then
  begin
    D := DataDirPage.Values[0];
    if Trim(D) = '' then
    begin
      MsgBox('请选一个项目文件夹。', mbError, MB_OK);
      Result := False;
      Exit;
    end;
    A := ExpandConstant('{app}');
    if (Length(D) > Length(A)) and (CompareText(Copy(D, 1, Length(A)), A) = 0) then
    begin
      MsgBox('项目文件夹不能放在程序目录里面。' + #13#10 +
             '程序升级时会覆盖这个目录，片子有丢的风险，请换一个位置。', mbError, MB_OK);
      Result := False;
      Exit;
    end;
  end;
end;

{ 装完把数据目录落成一个文件，软件启动时读它（比读注册表直观，用户也能改） }
procedure WritePathConfig;
var
  P, D, S: String;
begin
  D := DataDirPage.Values[0];
  ForceDirectories(D);
  P := ExpandConstant('{app}\config\paths.json');
  ForceDirectories(ExtractFileDir(P));
  S := '{' + #13#10 +
       '  "data_dir": "' + JsonEsc(D) + '",' + #13#10 +
       '  "created_by": "installer",' + #13#10 +
       '  "version": "{#AppVer}"' + #13#10 +
       '}' + #13#10;
  SaveStringToFile(P, S, False);
end;

procedure CurStepChanged(CurStep: TSetupStep);
begin
  if CurStep = ssPostInstall then
  begin
    WritePathConfig;
    if WebView2Missing then
      MsgBox('检测到这台电脑没有 WebView2 运行时。' + #13#10 + #13#10 +
             '落剪的窗口靠它渲染，缺了会打开一片空白。' + #13#10 +
             '请到微软官网搜「WebView2 Runtime」装一次（约 2MB），再打开落剪。',
             mbInformation, MB_OK);
  end;
end;

{ 卸载「前」问一句：数据要不要留。默认留。 }
function InitializeUninstall(): Boolean;
begin
  Result := True;
  if MsgBox('要连项目数据一起删掉吗？' + #13#10 + #13#10 +
            '选「是」= 只删程序，你的任务、素材、成片都保留（推荐）' + #13#10 +
            '选「否」= 什么都不删，只退出卸载' + #13#10 + #13#10 +
            '点「是」继续卸载程序。', mbConfirmation, MB_YESNO) = IDNO then
    Result := False;
end;
