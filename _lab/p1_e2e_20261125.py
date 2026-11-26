"""P1 全流程实测驱动：挂载对（深底金格 st_1fa24074 + rule_06 sr_89fe8554）跑 write_script→arrange→TTS→ingest→render。

不走 Brain.dispatch（省 dispatch 轮次），直接调 Tools 同一批方法——
写稿/编排的 prompt 路径与对话层完全一致（knowledge.script_rules_prompt / style_prompt）。
"""
import json, os, subprocess, sys, time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))  # dycutter/
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "workbench"))

import ffbin; ffbin.ensure_path()
import store as S
from ai.tools import Tools, PY
from ai import voiceover as VO

SRC = ""  # 🔴 2026-11-25 纠偏：素材本体必须用户提供路径，对标库第三方视频禁止进渲染管线
TOPIC = "普通人怎么用 AI 把口播视频的剪辑成本打到接近零：从写稿、编排到出片的完整流程"

def sh(cmd, **kw):
    r = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8",
                       errors="ignore", **kw)
    return r

def main():
    # 1. 建任务
    t = S.create_task("P1实测·金格06", note="挂载对全流程实测 2026-11-25",
                      topic={"title": TOPIC}, route="clip")
    proj = t["path"]
    print("[task]", proj)

    # 2. 剪定版代理：整条素材、去音轨（音轨走 TTS，避免误判形态①）
    proxy = os.path.join(proj, "cut_proxy.mp4")
    r = sh(["ffmpeg", "-y", "-i", SRC, "-an", "-c:v", "libx264", "-preset", "veryfast",
            "-crf", "23", "-pix_fmt", "yuv420p", proxy])
    assert os.path.exists(proxy), r.stderr[-500:]
    print("[proxy] ok")

    # 3. 写稿（rule_06 全文在 prompt 里，2621 字）
    tools = Tools(proj)
    ev = []
    tools.emit = lambda k, d=None: ev.append((k, d))
    rs = tools.write_script(TOPIC, target_sec=90)
    print("[script]", "ok" if rs.get("ok") else rs)
    if not rs.get("ok"):
        print(json.dumps(rs, ensure_ascii=False)[:800]); return 1

    # 4. 编排（深底金格 style_block + 27 套菜单全喂）
    ra = tools.arrange(target_sec=91.9)
    print("[arrange]", "ok" if ra.get("ok") else ra)
    if not ra.get("ok"):
        print(json.dumps(ra, ensure_ascii=False)[:800]); return 1

    # 5. TTS 配音（按真实语速回写 cut.json 时间轴）
    cut = json.load(open(os.path.join(proj, "cut.json"), encoding="utf-8"))
    rv = VO.build(proj, cut.get("segments") or [], speed=1.0)
    print("[tts]", "total %.1fs" % rv.get("total", 0) if rv.get("ok") else rv)
    if not rv.get("ok"):
        print(json.dumps(rv, ensure_ascii=False)[:800]); return 1

    # 6. ingest：补抠像
    ri = tools.ingest()
    print("[ingest]", json.dumps(ri, ensure_ascii=False)[:300])

    # 7. 渲染
    voice = os.path.join(proj, "voice", "voiceover.mp3")
    cmd = [PY, "-m", "design.render", "--project", proj, "--voice", voice, "--style", "auto"]
    t0 = time.time()
    rr = sh(cmd, cwd=ROOT, timeout=1800)
    out = os.path.join(proj, "film.mp4")
    print("[render] rc=%s %.0fs" % (rr.returncode, time.time() - t0))
    for line in (rr.stdout or "").splitlines()[-15:]:
        print("  |", line)
    if rr.returncode != 0:
        for line in (rr.stderr or "").splitlines()[-15:]:
            print("  !", line)
    print("[out]", out, os.path.exists(out) and os.path.getsize(out))
    print("[dir]", proj)
    return 0 if os.path.exists(out) else 1

if __name__ == "__main__":
    sys.exit(main())
