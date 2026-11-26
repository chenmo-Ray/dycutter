import io

P = "D:/WorkBuddy工作空间/AI个人知识库/快速变现方式/02_工具/dycutter/workbench/web/app.js"
s = io.open(P, encoding="utf-8").read()

# 1) 绑定产物面板按钮（原 btnTmProducts 未绑）
OLD = '''    $("btnRender").onclick = () => actStart2("render");'''
NEW = '''    if ($("btnTmProducts")) {
      $("btnTmProducts").onclick = () => toggleProductPanel();
    }
    $("btnRender").onclick = () => actStart2("render");'''
assert OLD in s, "btnRender 绑定未匹配"
s = s.replace(OLD, NEW, 1)

# 2) loadWork 时同步产物标签（进任务工作区就刷新）
OLD2 = '''    paintDash();   // 第一屏数据大屏跟着一起刷'''
NEW2 = '''    paintDash();   // 概览数据大屏跟着一起刷
    if ($("tmTitle")) $("tmTitle").textContent = (ST.project && ST.project.title) || "任务";
    syncProductTabs().catch(() => {});'''
if OLD2 in s:
    s = s.replace(OLD2, NEW2, 1)
else:
    # 兜底：找 loadWork 里 paintHeader 后
    OLD2b = '''    paintHeader();
    paintDash();'''
    if OLD2b in s:
        s = s.replace(OLD2b, '''    paintHeader();
    paintDash();
    if ($("tmTitle")) $("tmTitle").textContent = (ST.project && ST.project.title) || "任务";
    syncProductTabs().catch(() => {});''', 1)
        print("通过兜底插入")
    else:
        print("警告：loadWork 同步点未找到")

# 3) 切换任务后也要刷产物
OLD3 = '''      await loadTasks();
      await loadWork();
      if (ST.panel === "material") await loadMaterial();'''
NEW3 = '''      await loadTasks();
      await loadWork();
      syncProductTabs().catch(() => {});
      if (ST.panel === "material") await loadMaterial();'''
if OLD3 in s:
    s = s.replace(OLD3, NEW3, 1)

io.open(P, "w", encoding="utf-8").write(s)
print("产物面板绑定已补")
