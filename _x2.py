import io

P = "D:/WorkBuddy工作空间/AI个人知识库/快速变现方式/02_工具/dycutter/workbench/web/index.html"
s = io.open(P, encoding="utf-8").read()

start = s.find('      <section class="panel" id="p-stats">')
end = s.find('      <!-- ── 规则·代码库 ── -->', start)
if end < 0:
    end = s.find('      <section class="panel" id="p-library">', start)
assert start > 0 and end > start, f"stats 面板定位失败 {start} {end}"

NEW = '''      <!-- ── 数据复盘：以「已发布视频表现」为核心，反哺生产流程 ── -->
      <section class="panel" id="p-stats">
        <div class="pHead">
          <h2>数据复盘</h2>
          <span class="pSub">发布后表现如何，反哺视频生产流程</span>
          <div class="spacer"></div>
          <button class="ghost" id="btnStatsReload">刷新</button>
          <button class="primary" id="btnReviewAdd">＋ 登记片子数据</button>
        </div>
        <div class="pBody revBody">
          <div class="revNote" id="revNote">载入中…</div>

          <!-- 表现最好 / 最差 -->
          <div class="revTwo">
            <div class="card">
              <div class="cardHead">表现最好 <span class="dim">按播放+完播+互动综合</span></div>
              <div id="revBest" class="revList"></div>
            </div>
            <div class="card">
              <div class="cardHead">表现最差 <span class="dim">要复盘为什么</span></div>
              <div id="revWorst" class="revList"></div>
            </div>
          </div>

          <!-- 规律：按风格/文案规则/时长分组看均值 -->
          <div class="card">
            <div class="cardHead">找规律 <span class="dim">按不同维度分组看平均表现</span></div>
            <div id="revPatterns" class="revPatterns"></div>
          </div>

          <!-- 评论与私信：挖选题和真实需求 -->
          <div class="card tall">
            <div class="cardHead">评论 / 私信 <span class="dim" id="cmCount"></span>
              <div class="spacer"></div>
              <button class="mini" id="btnCmAdd">＋ 记一条</button></div>
            <div class="cmHint">
              这是最直接的选题来源。把用户反复问的、反复抱怨的记下来，
              <b>下次写稿就照着回答</b>，比猜需求准得多。
            </div>
            <div id="cmList" class="cmList"></div>
          </div>
        </div>
      </section>

'''

s = s[:start] + NEW + s[end:]
io.open(P, "w", encoding="utf-8").write(s)
print("数据复盘面板已重构为内容复盘")
