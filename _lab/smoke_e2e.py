# -*- coding: utf-8 -*-
"""全链路冒烟（2026-11-26）：从初稿到成片，Brain 自己走完
write_script → arrange → make_voiceover → render → check_cut。

目的：他要在桌面工作台窗口实测「从初稿跑全流程」，这轮先把坑踩完。
验证点：①deepseek-v4-pro 首上 script 主岗的中文表达 ②新补的 make_voiceover
工具能否被 dispatch 正确调度 ③渲染出片 ④自检过关。

用法：python -m _lab.smoke_e2e "<主题>" [秒数]
"""
import json
import os
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from ai.brain import Brain  # noqa: E402

TASKS = os.path.join(ROOT, "_tasks")


def new_task(title):
    tid = "task_smoke_" + time.strftime("%Y%m%d_%H%M%S")
    p = os.path.join(TASKS, tid)
    os.makedirs(p, exist_ok=True)
    json.dump({"id": tid, "title": title, "path": p, "created": tid,
               "status": "draft"},
              open(os.path.join(p, "task.json"), "w", encoding="utf-8"),
              ensure_ascii=False, indent=1)
    return tid, p


def main():
    topic = sys.argv[1] if len(sys.argv) > 1 else \
        "3个新手也能上手的手机拍摄技巧，讲给想做短视频的普通人听"
    target = sys.argv[2] if len(sys.argv) > 2 else "30"
    tid, proj = new_task("冒烟·全链路")
    print("任务目录:", proj)
    b = Brain(proj)
    prompt = ("帮我做一条大约%s秒的口播视频，主题：%s。"
              "没有真人素材也没有音频，直接从写稿到出成片。" % (target, topic))
    t0 = time.time()
    for ev in b.run(prompt):
        k = ev.get("kind")
        if k == "say":
            print("[说]", (ev.get("text") or "")[:300])
        elif k == "tool":
            print("[工具]", ev.get("name"), json.dumps(
                {a: v for a, v in (ev.get("args") or {}).items()
                 if a != "corpus"}, ensure_ascii=False)[:150])
        elif k == "step":
            print("[步骤]", json.dumps(ev, ensure_ascii=False)[:200])
        elif k == "log":
            print("  ..", json.dumps(ev, ensure_ascii=False)[:150])
        elif k == "final":
            print("[完]", json.dumps(ev, ensure_ascii=False)[:400])
        else:
            print("[%s]" % k, json.dumps(ev, ensure_ascii=False)[:150])
    print("--- 用时 %.0fs" % (time.time() - t0))
    for f in ("script.json", "cut.json", "voice/voiceover.mp3", "out.mp4"):
        fp = os.path.join(proj, f)
        print(("✓" if os.path.exists(fp) else "✗"), f,
              os.path.getsize(fp) if os.path.exists(fp) else "")


if __name__ == "__main__":
    main()
