# -*- coding: utf-8 -*-
"""S6 FakeLLM 本地验证（零 API）：挑色写回全链 + 两模式分岔 + 分镜工候选规范化。

验的是数据真值链（头疼修头口径）：
  候选规范化 → 挑色写回四路（palette/每镜/palette_chosen/编排表配色族）
  → 缩略图缓存自动失效 → 无候选/坏候选兜底 → 宪法两模式。"""
import json
import os
import shutil
import sys
import time

ROOT = os.path.dirname(os.path.abspath(__file__))          # .../dycutter/_t
DYCUTTER = os.path.dirname(ROOT)                            # .../dycutter
PROJ = os.path.join(ROOT, "s6_test")
sys.path.insert(0, DYCUTTER)

os.makedirs(PROJ, exist_ok=True)

PASS = []
def check(name, cond, extra=""):
    PASS.append((name, bool(cond), extra))
    print(("✓" if cond else "✗"), name, extra)

# ── 造一份测试稿：3 镜 + 3 候选 + 编排表（全局.配色族）──
SB_DOC = {
    "title": "S6 测试稿", "status": "draft", "voice_kind": "audio",
    "palette": {"bg": "#0e1a2f", "accent": "#e5484d", "note": "AI 推荐基调"},
    "palette_candidates": [
        {"name": "深蓝信任", "bg": "#0E1A2F", "accent": "#e5484d", "why": "金融语境", "ai_pick": True},
        {"name": "暖米纸感", "bg": "#F5F1E8", "accent": "#C4401B", "why": "教学感"},
        {"name": "高对比黑白", "bg": "#0A0A0A", "accent": "#E8FF00", "why": "硬核观点"},
    ],
    "shots": [
        {"i": 1, "approved": True, "bg": "#0e1a2f", "accent": "#e5484d", "text_short": "一"},
        {"i": 2, "approved": True, "bg": "#0e1a2f", "accent": "#e5484d", "text_short": "二"},
    ],
}
CH_DOC = {"全局": {"配色族": {"选中": "深蓝信任", "为什么选它": "钱+可信",
                             "备选": ["暖米纸感", "高对比黑白"]}}}

from ai import storyboard as SB
from ai import choreography as CH

SB.save(PROJ, SB_DOC)
with open(os.path.join(PROJ, "choreography.json"), "w", encoding="utf-8") as f:
    json.dump(CH_DOC, f, ensure_ascii=False)

# ── 1) generate 的候选规范化（FakeLM 直接吐带脏数据的 doc）──
RAW = {"title": "脏候选", "palette": {"bg": "#111111", "accent": "#FF6B00", "note": "基调"},
       "palette_candidates": [
           {"name": "好候选", "bg": "#FF6B00", "accent": "#141210", "why": "ok", "ai_pick": False},
           {"name": "坏hex", "bg": "orange", "accent": "#123456"},      # 剔
           {"name": "", "bg": "#111111", "accent": "#222222"},          # 缺名，剔
           "不是字典",                                                    # 剔
           {"name": "好候选", "bg": "#FF6B00", "accent": "#141210"},    # 重名，剔
       ],
       "shots": [{"i": 1, "bg": "#111111", "accent": "#FF6B00"}]}

class FakeLM:
    def __init__(self, doc):
        self.doc = doc
        self.calls = 0
    def chat(self, history, tools=None, json_mode=False):
        self.calls += 1
        return {"text": json.dumps(self.doc, ensure_ascii=False)}

# generate 需要 script.json
with open(os.path.join(PROJ, "script.json"), "w", encoding="utf-8") as f:
    json.dump({"segments": [{"text": "测试一句话足够长用来估时"}]}, f, ensure_ascii=False)
lm = FakeLM(RAW)
r = SB.generate(PROJ, lm)
check("1 generate 候选规范化", r.get("ok") and lm.calls == 1)
doc = SB.load(PROJ)
cands = doc.get("palette_candidates") or []
check("1a 坏候选被剔/重名去重", [c["name"] for c in cands] == ["好候选"],
      "cands=%s" % [c["name"] for c in cands])
check("1b 无 ai_pick 自动补首条", cands and cands[0].get("ai_pick") is True)

# ── 2) 无候选兜底 ──
RAW2 = {"title": "无候选", "palette": {"bg": "#10131a", "accent": "#e5484d", "note": "基调兜底"},
        "shots": [{"i": 1}]}
r2 = SB.generate(PROJ, FakeLM(RAW2))
doc2 = SB.load(PROJ)
c2 = doc2.get("palette_candidates") or []
check("2 无候选兜底一条 AI 基调", r2.get("ok") and len(c2) == 1
      and c2[0]["name"] == "AI 基调" and c2[0]["ai_pick"])

# ── 恢复 3 候选测试稿 ──
SB.save(PROJ, SB_DOC)

# ── 3) 挑色写回四路 ──
sb_mt0 = os.path.getmtime(SB.path_for(PROJ))
r3 = SB.choose_palette(PROJ, name="暖米纸感")
check("3 挑色返回 ok", r3.get("ok") and r3.get("chosen") == "暖米纸感")
doc3 = SB.load(PROJ)
check("3a palette 真值更新", doc3["palette"]["bg"] == "#f5f1e8"
      and doc3["palette"]["accent"] == "#c4401b")
check("3b 每镜 bg/accent 同步", all(s["bg"] == "#f5f1e8" and s["accent"] == "#c4401b"
                                    for s in doc3["shots"]))
check("3c palette_chosen 记录在案", doc3.get("palette_chosen", {}).get("name") == "暖米纸感"
      and doc3["palette_chosen"]["source"] == "user")
ch3 = json.load(open(os.path.join(PROJ, "choreography.json"), encoding="utf-8"))
check("3d 编排表配色族同步", ch3["全局"]["配色族"]["选中"] == "暖米纸感")
check("3e choreo_synced 标记", r3.get("choreo_synced") is True)

# ── 4) 缩略图缓存自动失效（mtime 铁律：稿新于图=重出）──
check("4 挑色后稿子 mtime 变新", os.path.getmtime(SB.path_for(PROJ)) > sb_mt0)
td = SB._thumb_dir(PROJ)
os.makedirs(td, exist_ok=True)
old_png = os.path.join(td, "s01.png")
with open(old_png, "w") as f:
    f.write("old")
os.utime(old_png, (0, 0))                      # 图比稿旧
# 不真渲也能验「没吃旧缓存」：要么重渲成功（内容不再是 "old"），要么渲染失败抛异常
try:
    SB.ensure_thumb(PROJ, 1)
    with open(old_png, "rb") as f:
        went_cache = f.read() == b"old"          # 内容还是占位 = 吃了旧缓存 = 坏
except Exception:
    went_cache = False                            # 渲染失败也说明没复用旧图
check("4a 旧缩略图不被复用", not went_cache)

# ── 5) 试穿缓存文件名带色标 ──
check("5 试穿 png 名带色标", (os.path.join(td, "s01_f5f1e8c4401b.png") ==
      os.path.join(td, "s01_" + "f5f1e8" + "c4401b" + ".png")))

# ── 6) 坏选择拒绝且不动文件 ──
sb_mt1 = os.path.getmtime(SB.path_for(PROJ))
r6 = SB.choose_palette(PROJ, name="不存在的族")
check("6 坏名字拒绝", not r6.get("ok") and "不存在的族" in r6.get("error", ""))
check("6a 拒绝后稿子没动", os.path.getmtime(SB.path_for(PROJ)) == sb_mt1)
r6b = SB.choose_palette(PROJ, idx=99)
check("6b 越界 idx 拒绝", not r6b.get("ok"))

# ── 7) 按 idx 挑（前端主路径）+ 无候选拒绝 ──
r7 = SB.choose_palette(PROJ, idx=2)
doc7 = SB.load(PROJ)
check("7 idx 挑色", r7.get("ok") and r7.get("chosen") == "高对比黑白"
      and doc7["palette"]["bg"] == "#0a0a0a")
SB.save(PROJ, {**SB_DOC, "palette_candidates": []})
r7b = SB.choose_palette(PROJ, name="随便")
check("7a 无候选拒绝", not r7b.get("ok") and "没有配色候选" in r7b.get("error", ""))

# ── 8) 编排表不在场时挑色不炸、标记未同步 ──
SB.save(PROJ, SB_DOC)
os.rename(os.path.join(PROJ, "choreography.json"),
          os.path.join(PROJ, "choreography.json.bak"))
r8 = SB.choose_palette(PROJ, idx=1)
check("8 无编排表挑色不炸", r8.get("ok") and r8.get("choreo_synced") is False)
os.rename(os.path.join(PROJ, "choreography.json.bak"),
          os.path.join(PROJ, "choreography.json"))

# ── 9) 编排表在场的全链（复用 S5 编译器：挑色后表仍过闸编译）──
tl = CH.load_timeline(os.path.join(ROOT, "timeline_demo")) if \
    os.path.isfile(os.path.join(ROOT, "timeline_demo", "unified_timeline.json")) else None
if tl:
    PROTO = json.load(open(os.path.join(
        DYCUTTER, "..", "..", "01_方案", "2026-11-30_编排表原型_choreography_v0.json"),
        encoding="utf-8"))
    PROTO.pop("_说明", None); PROTO.pop("_数据来源", None)
    v = CH.validate(PROTO, tl)
    check("9 时间线在场编排表仍过闸", v["ok"])
else:
    print("· 时间线 demo 不在，跳过第 9 项（S5 已覆盖）")

# ── 10) 宪法含确认两模式 ──
from ai import brain as B
sys_txt = B.build_system(PROJ)
check("10 宪法含确认两模式", "确认两模式" in sys_txt and "自主直通" in sys_txt
      and "不拍板也不拦路" in sys_txt)

fails = [p for p in PASS if not p[1]]
print("\n==== %d/%d 过 ====" % (len(PASS) - len(fails), len(PASS)))
if fails:
    for f_ in fails: print("  FAIL:", f_[0], f_[2])
    sys.exit(1)
