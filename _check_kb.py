"""2026-11-24 离线验证「库 → 编排」是否真接上了。

★ 不调真实 LLM（省 token）：把 llm.chat 换成一个假函数，
   它把收到的 prompt 存下来、返回一份**故意掺了坏零件 id** 的 cut.json。
   这样一次能验三件事：
     ① 零件库/风格库/文案规则库的清单真的进了提示词
     ② 模型编出来的假 id 会被剔除（而不是默默写进 cut.json）
     ③ 版式类零件会把 form 校正过来（选了 pip 就不可能还是 full）
"""
import json
import os
import shutil
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "workbench"))

from ai import knowledge as KB
from ai.tools import Tools
from ai import llm as L


def main():
    tmp = tempfile.mkdtemp(prefix="kbtest_")
    try:
        # 造一个最小项目：只有 script.json
        script = {"title": "测试稿", "segments": [
            {"role": "hook", "text": "开场有一句话", "headline": "3 个技巧",
             "kicker": "k", "accent": "a"},
            {"role": "feature", "text": "第二段", "headline": "第二屏",
             "kicker": "k2", "accent": "b"},
        ]}
        with open(os.path.join(tmp, "script.json"), "w", encoding="utf-8") as f:
            json.dump(script, f, ensure_ascii=False)

        seen = {}

        class FakeLLM:
            def chat(self, messages, json_mode=False, **kw):
                seen["prompt"] = messages[0]["content"]
                # 故意：一个真 id、一个库里没有的假 id、一个版式 id
                doc = {"total": 20.0, "chapters": [], "segments": [
                    {"i": 1, "cut_in": 0.0, "cut_out": 10.0, "role": "hook",
                     "shot": "talking", "form": "full",
                     "parts": ["mt_enter_up", "fake_ghost_part"],
                     "text": "开场", "headline": "3 个技巧", "kicker": "k",
                     "accent": "a"},
                    {"i": 2, "cut_in": 10.0, "cut_out": 20.0, "role": "feature",
                     "shot": "talking", "form": "full",
                     "parts": ["ly_portrait_pip", "mt_number_roll",
                               "mt_enter_up", "mt_hold_long", "mt_transition_wipe"],
                     "text": "第二段", "headline": "第二屏", "kicker": "k2",
                     "accent": "b"},
                ]}
                return {"text": json.dumps(doc, ensure_ascii=False), "usage": {}}

        orig = L.get
        L.get = lambda role, *a, **k: FakeLLM()
        try:
            t = Tools(tmp, emit=lambda kind, data=None: None)
            r = t.arrange("按默认规则排", target_sec=20.0)
        finally:
            L.get = orig

        print("=== 编排返回 ===")
        print(json.dumps(r, ensure_ascii=False, indent=1))

        p = seen.get("prompt") or ""
        print("\n=== 提示词是否带库（逐项检查）===")
        checks = [
            ("零件库标题", "## 零件库" in p),
            ("真零件 id", "mt_enter_up=上浮淡入" in p),
            ("parts 字段说明", 'parts 字段填 1~3 个 id' in p),
            ("形态枚举还在", "full  = 人像全屏" in p),
            ("不许编 id 的警告", "不许编不存在的 id" in p),
        ]
        for name, ok in checks:
            print(("  ✓ " if ok else "  ✗ ") + name)
        print(f"  提示词长度 {len(p)} 字")

        cutp = os.path.join(tmp, "cut.json")
        cut = json.load(open(cutp, encoding="utf-8"))
        print("\n=== 落盘的 parts（应当只剩真 id、且不超过 3 个）===")
        for s in cut["segments"]:
            print(f"  段{s['i']} form={s.get('form')} parts={s.get('parts')}")

        bad = r.get("parts_dropped") or []
        print("\n=== 被剔除的假 id ===")
        print("  " + ("、".join(bad) if bad else "（没有，说明没生效！）"))
        print("\n=== 断言 ===")
        ok1 = bad == ["fake_ghost_part"]
        ok2 = len(cut["segments"][1]["parts"]) == 3
        ok3 = cut["segments"][1]["form"] == "pip"   # 版式零件校正了 form
        ok4 = cut["segments"][0]["form"] == "full"
        print(f"  剔除假 id …… {'PASS' if ok1 else 'FAIL'}")
        print(f"  零件上限 3 …… {'PASS' if ok2 else 'FAIL'}")
        print(f"  版式校正 pip … {'PASS' if ok3 else 'FAIL'}")
        print(f"  full 未被误改 … {'PASS' if ok4 else 'FAIL'}")
        print(f"\n  结果：{'全部通过' if all([ok1, ok2, ok3, ok4]) else '有失败项'}")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    main()
