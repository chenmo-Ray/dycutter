# -*- coding: utf-8 -*-
"""_check_ffbin.py —— 验证「包内 ffmpeg 优先」

模拟用户机器没装 ffmpeg：把 PATH 里所有带 ffmpeg 的目录删掉，
然后看软件还能不能找到并真的跑起来。这是打包后最容易炸的一处。
"""
import os
import shutil
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, ROOT)

import ffbin  # noqa: E402

print("=" * 68)
print("① 当前定位")
w = ffbin.where()
for k, v in w.items():
    print(f"   {k:10} = {v}")
p, first, src = ffbin.version()
print(f"   版本 = {first[:70]}")
print(f"   来源 = {src}")

print("\n② 把 PATH 里的 ffmpeg 全删掉（模拟用户没装）")
old = os.environ.get("PATH", "")
parts = [x for x in old.split(os.pathsep) if x]
kept = [x for x in parts if "ffmpeg" not in x.lower()]
os.environ["PATH"] = os.pathsep.join(kept)
print(f"   PATH 条目 {len(parts)} → {len(kept)}（删掉 {len(parts)-len(kept)} 条）")
print(f"   系统里还能 which 到吗：{shutil.which('ffmpeg') or '不能（正确）'}")

print("\n③ 删掉 PATH 后重新定位")
w2 = ffbin.where()
for k, v in w2.items():
    print(f"   {k:10} = {v}")
assert w2["ffmpegFrom"] == "bundled", f"应该走包内，实际 {w2['ffmpegFrom']}"
assert w2["ffprobeFrom"] == "bundled", f"应该走包内，实际 {w2['ffprobeFrom']}"
print("   ✓ 两个都走包内 bin/")

print("\n④ 真跑一次：抽一帧 + 读时长（不能只看路径，得看能不能执行）")
ff = ffbin.ffmpeg_path()
fp = ffbin.ffprobe_path()
tmp = tempfile.mkdtemp(prefix="ffbin_check_")
png = os.path.join(tmp, "one.png")
r1 = subprocess.run([ff, "-v", "error", "-y", "-f", "lavfi", "-i",
                     "testsrc=size=320x180:rate=10:duration=1", "-frames:v", "1", png],
                    capture_output=True, text=True, errors="replace")
ok1 = os.path.isfile(png) and os.path.getsize(png) > 1000
print(f"   抽帧：rc={r1.returncode} 产物={os.path.getsize(png) if os.path.isfile(png) else 0} 字节 → {'PASS' if ok1 else 'FAIL'}")
if not ok1:
    print("   stderr:", (r1.stderr or "")[-400:])

r2 = subprocess.run([fp, "-v", "error", "-show_entries", "format=duration",
                     "-of", "default=nw=1:nk=1", png],
                    capture_output=True, text=True, errors="replace")
print(f"   ffprobe：rc={r2.returncode} out={(r2.stdout or '').strip()[:40]!r}")

print("\n⑤ ensure_path() 之后，老代码的裸调用也该命中包内")
ffbin.ensure_path()
hit = shutil.which("ffmpeg")
print(f"   shutil.which('ffmpeg') = {hit}")
ok5 = hit and os.path.normcase(os.path.abspath(hit)) == os.path.normcase(ffbin.ffmpeg_path())
print(f"   {'PASS 指向包内' if ok5 else 'FAIL 不是包内'}")

print("\n⑥ feed_ref.ffmpeg() 也得指到包内")
try:
    from workbench import feed_ref
    got = feed_ref.ffmpeg()
    ok6 = os.path.normcase(os.path.abspath(got)) == os.path.normcase(ffbin.ffmpeg_path())
    print(f"   feed_ref.ffmpeg() = {got} → {'PASS' if ok6 else 'FAIL'}")
except Exception as e:                              # noqa: BLE001
    ok6 = False
    print("   FAIL 调用异常：", e)

print("\n" + "=" * 68)
alls = ok1 and ok5 and (w2["ffmpegFrom"] == "bundled") and ok6
print("总判定：", "全部通过" if alls else "有失败项，见上")
sys.exit(0 if alls else 1)
