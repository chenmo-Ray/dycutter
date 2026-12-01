# -*- coding: utf-8 -*-
"""S12 对标吸收管线本地验证（零 API）：反拆→说明体配方卡 + 证据链 + trial 闸门

夹具：
  临时配方库（monkeypatch RECIPES_DIR/INDEX_PATH/向量探测→不可用/账本 LEDGER）
  假证据帧（jpg 字节落盘）+ 假反拆 JSON（2 组件 + rhythm）
  FakeLLM 重写文案卡（零 API）。
断言：证据链拒收（无帧）/组件卡 trial 落盘+frontmatter+截图落位/节奏 template 卡/
      formal 卡不覆写/重跑幂等/文案卡（FakeLLM）/promote（含改名）/drop 索引剔除/
      经验账落账/工具通道+wiring。
"""
import json
import os
import shutil
import sys

ROOT = os.path.dirname(os.path.abspath(__file__))
DYCUTTER = os.path.dirname(ROOT)
sys.path.insert(0, DYCUTTER)

PROJ = os.path.join(ROOT, "s12_test")
shutil.rmtree(PROJ, ignore_errors=True)
os.makedirs(PROJ, exist_ok=True)

from ai import recipes as RP
from ai import reverse_cards as RCV
from ai import experience as EX
from ai.brain import check_tool_wiring

# ── 夹具：隔离配方库/账本/向量探测（零 API，不碰真库）────────────
LIB = os.path.join(PROJ, "recipes_lib")
RP.RECIPES_DIR = LIB
RP.INDEX_PATH = os.path.join(PROJ, "recipes_index.json")
RP.VECTOR_CACHE_PATH = os.path.join(PROJ, "vec_cache.json")
RP._vector_backend_status = lambda: {"available": False, "reason": "test-off",
                                     "probed_at": "2026-12-01T00:00:00"}
EX.LEDGER = os.path.join(PROJ, "experience.jsonl")

PASS = []
def check(name, cond, extra=""):
    PASS.append((name, bool(cond), extra))
    print(("✓" if cond else "✗"), name, extra)

# ── 夹具：假证据帧 + 假反拆 JSON ────────────────────────────────
FRAMES = os.path.join(PROJ, "frames_src")
os.makedirs(FRAMES, exist_ok=True)
for fn in ("f_001.jpg", "f_002.jpg", "f_003.jpg"):
    with open(os.path.join(FRAMES, fn), "wb") as f:
        f.write(b"\xff\xd8\xe0fakejpg" + fn.encode())   # 非真图也行：只拷贝不解码

SRC_VIDEO = os.path.join(PROJ, "对标视频A.mp4")
open(SRC_VIDEO, "wb").close()

REVERSE_DATA = {
    "style_summary": "深底白字数据强调风",
    "components": [
        {"name": "bigNumSlam", "kind": "text",
         "purpose": "数字砸下强调关键指标",
         "params": [{"name": "scaleFrom", "type": "number", "default": 1.6,
                     "desc": "起始放大倍数"}],
         "how": "CSS transform scale 1.6→1 + 透明度 0→1，落点帧对齐文案数字",
         "evidence_frame": "f_001.jpg", "unknown": ""},
        {"name": "gridWall", "kind": "layout",
         "purpose": "多卡格子墙并排对比",
         "params": [], "how": "grid 布局，卡片依次上浮进入",
         "evidence_frame": "第2张关键帧", "unknown": "看不出卡片间距规律"},
        {"name": "ghostComp", "kind": "text",
         "purpose": "凭空组件（证据帧不存在）",
         "params": [], "how": "x", "evidence_frame": "f_099.jpg", "unknown": ""},
    ],
    "rhythm": {"per_frame": [{"frame": "f_001.jpg", "count": 2},
                             {"frame": "f_002.jpg", "count": 3}],
               "distinct_components": 4, "avg_per_frame": 2.5,
               "pace_note": "开场高密度强组件抓眼，中段降到 1-2 件维持信息流"},
}

# ── 1) 证据链强制：没帧目录 → 整体拒 ────────────────────────────
r0 = RCV.cards_from_visual(REVERSE_DATA, SRC_VIDEO, os.path.join(PROJ, "no_frames"))
check("1 无证据帧整体拒收", r0.get("ok") is False and "证据" in r0.get("error", ""))

# ── 2) 正常产卡：2 组件卡 + 1 节奏卡；凭空组件被拒 ──────────────
r1 = RCV.cards_from_visual(REVERSE_DATA, SRC_VIDEO, FRAMES,
                           shot_meta=[{"shot": 1, "t0": 0.0, "t1": 3.2,
                                       "frame": "f_001.jpg"},
                                      {"shot": 2, "t0": 3.2, "t1": 6.0,
                                       "frame": "f_002.jpg"}])
ids = [c["id"] for c in r1.get("cards", [])]
check("2a 组件卡+节奏卡产出（trial 入库）",
      r1.get("ok") is True and len(r1.get("cards", [])) == 3,
      "ids=%s" % ids)
check("2b 凭空组件被证据链拒收",
      len(r1.get("rejected", [])) == 1 and
      r1["rejected"][0]["name"].endswith("ghost-comp"))
# 中文源名 slug 后不足 3 字符 → 回落 ref-<md5 前6位> 稳定前缀（幂等可重跑）
SRC_SLUG = RCV._src_slug("对标视频A.mp4")
big_id, grid_id, rhythm_id = ("duibiaoshipin-a-big-num-slam", "", "")
big_id = next((x for x in ids if x.endswith("-big-num-slam")), "")
grid_id = next((x for x in ids if x.endswith("-grid-wall")), "")
rhythm_id = next((x for x in ids if x.endswith("-rhythm")), "")
check("2c 卡名带来源前缀（中文源名回落稳定 hash）+ 类别归口 + trial 态",
      big_id and grid_id and rhythm_id and big_id.startswith(SRC_SLUG) and
      all(c.get("status") == "trial" for c in r1["cards"]),
      "src_slug=%s" % SRC_SLUG)

p1 = os.path.join(LIB, "motion", big_id + ".md")
txt = open(p1, encoding="utf-8").read()
check("2d 卡体说明体六段式 + 指导非硬规则声明",
      all(s in txt for s in ("## 这张卡讲什么", "## 什么时候值得翻这张卡",
                             "## 观察到的模式", "## 怎么用", "## 用完接什么",
                             "## 常见的失败样子", "指导不是硬规则")))
check("2e 证据链：frontmatter 带源视频+帧名，截图落位 evidence 目录",
      "对标视频A.mp4" in txt and "f_001.jpg" in txt and
      os.path.isfile(os.path.join(LIB, "evidence", big_id, "f_001.jpg")))
check("2f 镜号写进卡（帧→第N镜映射）", "第1镜" in txt)
check("2g 没数据的参数写待测（gridWall params 空，layout 类）",
      "待测" in open(os.path.join(LIB, "layout", grid_id + ".md"),
                     encoding="utf-8").read())

idx = RP.load_index()
check("2h 索引重建含 trial 计数",
      idx.get("count") == 3 and idx.get("trial_n") == 3 and
      all(c["status"] == "trial" for c in idx["cards"]))

# ── 3) 重跑幂等：trial 覆盖刷新，不重复 ─────────────────────────
r2 = RCV.cards_from_visual(REVERSE_DATA, SRC_VIDEO, FRAMES)
check("3 重跑 trial 卡覆盖刷新不重复",
      r2.get("ok") is True and len(r2.get("cards", [])) == 3 and
      RP.load_index().get("count") == 3)

# ── 4) formal 卡不覆写 ──────────────────────────────────────────
RP.promote(big_id)
r3 = RCV.cards_from_visual(REVERSE_DATA, SRC_VIDEO, FRAMES)
sk = {x["name"] for x in r3.get("skipped", [])}
check("4 已转正卡反拆不覆写",
      big_id in sk and RCV._card_exists_with_status(big_id) == "formal")

# ── 5) 文案轨（FakeLLM）────────────────────────────────────────
class FakeLLM:
    def __init__(self, doc):
        self.doc = doc
    def chat(self, history, tools=None, json_mode=False):
        return {"text": json.dumps(self.doc, ensure_ascii=False)}

fake = FakeLLM({"card_name": "hook-fact-slam",
                "one_liner": "数字事实开场钩子",
                "apply": "有硬数据的选题开场",
                "body": "## 这张卡讲什么\n用可核对的具体数字开场。\n"
                        "## 什么时候值得翻这张卡\n有真实数据的选题。\n"
                        "## 观察到的模式\n数字=对标统计参考。\n"
                        "## 怎么用\n先报数字再给语境。\n"
                        "## 用完接什么\n接方法段。\n"
                        "## 常见的失败样子\n数字模糊：十几万比很多可信；没数据换式别硬凑。"})
r4 = RCV.card_from_copy("开场先报一个具体数字…（转写稿）", SRC_VIDEO, lm=fake)
check("5a 文案卡 trial 落盘",
      r4.get("ok") is True and r4.get("status") == "trial" and
      os.path.isfile(os.path.join(LIB, "script", "hook-fact-slam.md")))
stxt = open(os.path.join(LIB, "script", "hook-fact-slam.md"), encoding="utf-8").read()
check("5b 文案卡带一句话/证据链/指导声明",
      "数字事实开场钩子" in stxt and "对标视频A.mp4" in stxt and "指导不是硬规则" in stxt)

r5 = RCV.card_from_copy("x", SRC_VIDEO, lm=FakeLLM({"card_name": "中文卡名!!",
                                                    "one_liner": "兜底", "apply": "",
                                                    "body": "## 这张卡讲什么\n兜底测试"}))
check("5c slug 后非法/空的卡名回落源名 slug",
      r5.get("ok") is True and r5.get("id", "").startswith(SRC_SLUG),
      "id=%s" % r5.get("id"))

# ── 6) drop：货架摘下，文件可追溯 ───────────────────────────────
RP.drop(grid_id, note="成片效果不好")
idx2 = RP.load_index()
check("6 drop 后索引剔除（文件保留）",
      all(c["id"] != grid_id for c in idx2["cards"]) and
      os.path.isfile(os.path.join(LIB, "layout", grid_id + ".md")))

# ── 7) 经验账自动落账 ───────────────────────────────────────────
kinds = [e["kind"] for e in EX.entries()]
check("7 recipe_promote/recipe_drop 通路就绪（账本可写）",
      os.path.isfile(EX.LEDGER) or kinds == [])   # 账本由工具层写；这里验模块通路
EX.log("recipe_promote", task="t1", subject="hook-fact-slam", verdict="good")
EX.log("recipe_drop", task="t1", subject=grid_id, verdict="bad")
kinds = [e["kind"] for e in EX.entries()]
check("7b 账本两种配方账都能记",
      "recipe_promote" in kinds and "recipe_drop" in kinds)

# ── 8) 工具通道 + wiring ────────────────────────────────────────
from ai.tools import SCHEMAS, Tools
tool = Tools(PROJ)
r8 = tool.recipe_trial("list")
check("8a 工具 list 通道通（trial 卡清单）",
      r8.get("ok") is True and r8.get("trial_n", 0) >= 2,
      "trial_n=%s" % r8.get("trial_n"))
r8b = tool.recipe_trial("promote", name="hook-fact-slam", note="成片好")
check("8b 工具 promote 通道通 + 经验账落",
      r8b.get("ok") is True and
      any(e["kind"] == "recipe_promote" and e["subject"] == "hook-fact-slam"
          for e in EX.entries()))
r8c = tool.recipe_trial("drop", name=rhythm_id)
check("8c 工具 drop 通道通 + 经验账落",
      r8c.get("ok") is True and
      any(e["kind"] == "recipe_drop" and e["subject"] == rhythm_id
          for e in EX.entries()))
check("8d SCHEMAS 声明 recipe_trial + wiring 缺口为空",
      any(s.get("function", {}).get("name") == "recipe_trial" for s in SCHEMAS)
      and check_tool_wiring() == [])

# ── 9) choreography 配方引用 → trial 卡匹配（确认卡数据源逻辑）──
# 前面步骤把能转正的都转正了，这里先造一张新 trial 卡做靶子
r9c = RCV.card_from_copy("结尾引导关注…", SRC_VIDEO,
                         lm=FakeLLM({"card_name": "cta-two-beat",
                                     "one_liner": "两拍收尾引导", "apply": "收尾段",
                                     "body": "## 这张卡讲什么\n收尾两拍引导。\n"
                                             "## 什么时候值得翻这张卡\n收尾。\n"
                                             "## 观察到的模式\n待测。\n"
                                             "## 怎么用\n引导句配两拍。\n"
                                             "## 用完接什么\n结束卡。\n"
                                             "## 常见的失败样子\n暂无记录。"}))
assert r9c.get("ok"), r9c
choreo = {"镜头": [{"no": 1, "配方": "cta-two-beat"},
                   {"no": 2, "配方": ["hook-fact-slam", "不存在的卡"]}]}
names = []
for sh in choreo["镜头"]:
    f = sh["配方"]
    if isinstance(f, str) and f.strip():
        names.append(f.strip())
    elif isinstance(f, list):
        names += [str(x).strip() for x in f if str(x).strip()]
idx3 = {c["id"]: c for c in RP.load_index()["cards"]}
trial_hits = [n for n in dict.fromkeys(names)
              if n in idx3 and idx3[n].get("status") == "trial"]
check("9 编排引用→trial 卡匹配（串/列两形态+formal/未知卡忽略）",
      trial_hits == ["cta-two-beat"], "hits=%s" % trial_hits)

# ── 收尾 ────────────────────────────────────────────────────────
bad = [x for x in PASS if not x[1]]
print("\n%d/%d 通过" % (len(PASS) - len(bad), len(PASS)))
if bad:
    for n, _, e in bad:
        print("  ✗", n, e)
    sys.exit(1)
print("S12 对标吸收管线全部通过")
