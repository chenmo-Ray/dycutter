# -*- coding: utf-8 -*-
"""S10 FakeLLM/零 LLM 本地验证（2026-12-01）：剪映草稿导出引擎两模式
+ 三级落点兜底 + trange 真值换算 + 工具接线 + check_cut 失败出口字段。
真验收=真草稿落盘结构核验（本脚本直接核验产物 JSON），打开剪映由他人工过目。"""
import json
import os
import shutil
import sys

ROOT = os.path.dirname(os.path.abspath(__file__))
DYCUTTER = os.path.dirname(ROOT)
sys.path.insert(0, DYCUTTER)

from ai import jianying as JY
from ai.tools import Tools

PASS = []
def check(name, cond, extra=""):
    PASS.append((name, bool(cond), extra))
    print(("✓" if cond else "✗"), name, extra)

GOOD = os.path.join(DYCUTTER, "_t", "s7_film")
TMP = os.path.join(DYCUTTER, "_t", "s10_tmp")
shutil.rmtree(TMP, ignore_errors=True)
shutil.copytree(GOOD, TMP, ignore=shutil.ignore_patterns(
    "_trash", "_jianying", "chk*", "_finalchk"))

# ── 1) SRT 真值换算 ──
sentences = [{"text": "第一句。", "t0": 0.12, "t1": 2.4},
             {"text": "第二句长一点的。", "t0": 3.0, "t1": 5.55}]
srt = os.path.join(TMP, "_t.srt")
n = JY.sentences_to_srt(sentences, srt)
body = open(srt, encoding="utf-8").read()
check("1a 句数", n == 2 and "00:00:00,120 --> 00:00:02,400" in body)
check("1b 毫秒进位正确", "00:00:05,550" in body)

# ── 2) 成片模式（film）：可编辑工程结构 ──
OUT = os.path.join(TMP, "_draft_out")
r = JY.export_film(TMP, draft_name="s10测试成片", with_srt=True,
                   draft_dir=OUT)
check("2a 导出成功", r.get("ok") and r.get("mode") == "film",
      str(r.get("error") or ""))
check("2b 时长=素材探测真值", abs(r.get("duration_sec", 0) - 8.833) < 0.05,
      "dur=%s" % r.get("duration_sec"))
dp = r.get("draft_dir", "")
d = json.load(open(os.path.join(dp, "draft_content.json"), encoding="utf-8"))
tracks = {t["type"]: t for t in d.get("tracks") or []}
vsegs = tracks.get("video", {}).get("segments") or []
check("2c 主轨按镜切段（resolved 3 窗）", len(vsegs) == 3,
      "n=%s" % len(vsegs))
ttr0 = vsegs[0].get("target_timerange") or {}
ttr1 = vsegs[1].get("target_timerange") or {}
check("2d 微秒真值：首段吸到 0、段间无缝",
      ttr0.get("start") == 0 and ttr1.get("start") == ttr0.get("duration"),
      "s0=%s d0=%s s1=%s" % (ttr0.get("start"), ttr0.get("duration"),
                             ttr1.get("start")))
check("2e 视频轨消音（声音走独立轨）",
      all((s.get("volume") or 0) == 0 for s in vsegs)
      and r.get("muted") is True)
tsegs = tracks.get("text", {}).get("segments") or []
check("2f 字幕轨 2 条（with_srt=True）", len(tsegs) == 2)
atracks = {t["name"]: t for t in d.get("tracks") or []
           if t["type"] == "audio"}
voice_n = len((atracks.get("原声") or {}).get("segments") or [])
bgm_n = len((atracks.get("BGM") or {}).get("segments") or [])
sfx_segs = (atracks.get("音效") or {}).get("segments") or []
check("2g 原声轨落地（上级目录音源能找到）", voice_n == 1,
      "voice_n=%s" % voice_n)
check("2h BGM 轨落地", bgm_n == 1)
check("2i 音效轨 3 事件（t=db→线性音量）", len(sfx_segs) == 3
      and abs(float(sfx_segs[0].get("volume") or 0)
              - 10 ** (-6 / 20)) < 1e-6,
      "n=%s v0=%s" % (len(sfx_segs), sfx_segs[:1] and sfx_segs[0].get("volume")))
sfx_t0 = (sfx_segs[0].get("target_timerange") or {}).get("start")
check("2j SFX 钉在 t=2.287s", sfx_t0 == 2287000, "t=%s" % sfx_t0)
mats = d.get("materials", {}).get("videos") or []
check("2k 素材路径绝对且指向真片", bool(mats) and
      os.path.isabs(mats[0].get("path", "")) and
      os.path.exists(mats[0].get("path", "")))
check("2l 落点=explicit + 说明书落地",
      r.get("where") == "explicit" and
      os.path.exists(os.path.join(dp, "_jianying_readme.md")) and
      "能改什么" in open(os.path.join(dp, "_jianying_readme.md"),
                        encoding="utf-8").read())

# ── 3) 非编排任务回落整条（不切）──
TMP2 = os.path.join(DYCUTTER, "_t", "s10_tmp2")
shutil.rmtree(TMP2, ignore_errors=True)
shutil.copytree(GOOD, TMP2, ignore=shutil.ignore_patterns(
    "_trash", "_jianying", "chk*", "_finalchk",
    "choreography_resolved.json", "cut.json"))
r_ns = JY.export_film(TMP2, draft_name="s10测试整条", draft_dir=OUT)
d2 = json.load(open(os.path.join(r_ns["draft_dir"], "draft_content.json"),
                    encoding="utf-8"))
t2 = {t["type"]: t for t in d2.get("tracks") or []}
v2 = (t2.get("video") or {}).get("segments") or []
check("3 无镜窗真值整条一段+保留原声",
      len(v2) == 1 and not r_ns.get("muted") and "text" not in t2
      and r_ns.get("srt_n") == 0)
shutil.rmtree(TMP2, ignore_errors=True)

# ── 4) 粗剪模式（roughcut）──
segs = [{"src_in": 0.5, "src_out": 3.2}, {"src_in": 4.0, "src_out": 6.5}]
r4 = JY.export_roughcut(TMP, os.path.join(GOOD, "film_s7_accept.mp4"),
                        segs, sentences=sentences, draft_name="s10测试粗剪",
                        draft_dir=OUT)
check("4a 粗剪导出成功", r4.get("ok") and r4.get("mode") == "roughcut")
check("4b 段数/时长对拼真值", r4.get("seg_n") == 2
      and abs(r4.get("duration_sec", 0) - (2.7 + 2.5)) < 0.05,
      "dur=%s" % r4.get("duration_sec"))
d4 = json.load(open(os.path.join(r4["draft_dir"], "draft_content.json"),
                    encoding="utf-8"))
t4 = {t["type"]: t for t in d4.get("tracks") or []}
v4 = t4.get("video", {}).get("segments") or []
check("4c 视频轨 2 段", len(v4) == 2)
# 第二段的 target 起点=第一段时长（2.7s=2700000µs，不重叠）
v4_t1 = (v4[1].get("target_timerange") or {})
check("4d 段间首尾对拼", v4_t1.get("start") == 2700000,
      "start=%s" % v4_t1.get("start"))
# source_timerange 用源坐标（4.0s 起）
v4_s1 = (v4[1].get("source_timerange") or {})
check("4e 源坐标不手估", v4_s1.get("start") == 4000000,
      "src_start=%s" % v4_s1.get("start"))

# ── 5) 防呆 ──
r5 = JY.export_roughcut(TMP, os.path.join(GOOD, "nope.mp4"), segs)
check("5a 源素材缺失如实拒", not r5.get("ok") and "不存在" in r5.get("error", ""))
r5b = JY.export_roughcut(TMP, os.path.join(GOOD, "film_s7_accept.mp4"),
                         [{"src_in": 8.5, "src_out": 12.0}])
check("5b 段越素材尾如实拒", not r5b.get("ok") and "越过素材尾" in r5b.get("error", ""))
r5c = JY.export_roughcut(TMP, os.path.join(GOOD, "film_s7_accept.mp4"), [])
check("5c 保留段为空如实拒", not r5c.get("ok"))
r5d = JY.export_film("_t/__s10_nosuch__")
check("5d 无成片如实拒", not r5d.get("ok"))
nm = JY._clean_draft_name('a/b\\c:d*e?"<>|')
check("5e 草稿名清洗", nm == "abcde" and "/" not in nm)

# ── 6) 工具接线 ──
tools = Tools(TMP)
r6 = tools.export_jianying("film", draft_name="s10工具通道")
check("6a 工具 film 通道通", r6.get("ok"), str(r6.get("error") or ""))
r6b = tools.export_jianying("roughcut")
check("6b 无粗剪真值如实拒（S11 未跑）", not r6b.get("ok")
      and "roughcut_plan" in r6b.get("error", ""))
r6c = Tools(TMP).check_cut()
check("6c 自检通过时无 fallback 字段", "fallback" not in r6c)
# 失败出口字段：造一个空段触发否决项
cut = json.load(open(os.path.join(TMP, "cut.json"), encoding="utf-8"))
if cut.get("segments"):
    cut["segments"][0]["cut_out"] = cut["segments"][0]["cut_in"] + 0.01
    json.dump(cut, open(os.path.join(TMP, "cut.json", ), "w",
                        encoding="utf-8"), ensure_ascii=False)
r6d = Tools(TMP).check_cut()
check("6d 失败时带 fallback=export_jianying",
      r6d["fails"] and r6d.get("fallback") == "export_jianying")

# ── 7) 接线自检 + 落点解析分支 ──
from ai.brain import check_tool_wiring
check("7a SCHEMAS↔分发链无缺口", check_tool_wiring() == [])
d7, how7 = JY.resolve_draft_dir(TMP, os.path.join(TMP, "_dd"))
check("7b 显式落点分支", how7 == "explicit" and os.path.isdir(d7))
check("7c 断链提示可读（本机实测）",
      JY.broken_symlink_hint() is None or "修法" in JY.broken_symlink_hint())

# ── 8) settings 键出厂默认（断 DEFAULT_SETTINGS，不随机器活配置漂——
#      本机 settings.json 已配真实草稿位置 D:\JianyingPro Drafts，属正确生产态）──
from workbench import store as S
check("8 jianying_draft_dir 出厂默认空（探测兜底）",
      S.DEFAULT_SETTINGS.get("jianying_draft_dir", "missing") == "")
check("8a 活配置探测链通（settings/probe/fallback 三选一）",
      JY.resolve_draft_dir(TMP)[1] in ("settings", "probe", "fallback"))

# ── 收尾 ──
shutil.rmtree(TMP, ignore_errors=True)
print("")
bad = [p for p in PASS if not p[1]]
print("==== %d/%d 过 ====" % (len(PASS) - len(bad), len(PASS)))
for n, _, e in bad:
    print("  ✗", n, e)
sys.exit(1 if bad else 0)
