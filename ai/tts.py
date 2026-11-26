"""ai/tts.py —— 配音（豆包语音合成 2.0 / Agent Plan）

为什么要这个文件：
  第三种视频形态（用户只给终稿文案、不给任何音视频）必须自己配音。
  选型结论（2026-11-23 用户拍定「走 API」）：本机 GTX 1060 只有 3GB 显存，
  IndexTTS2 / GPT-SoVITS / CosyVoice2 都要 4-12GB，本地跑不动。
  所以走火山方舟 Agent Plan 的豆包语音合成 —— **和大模型共用同一个 key**，
  用户明确要求「直接配置这个和大模型的 key 一致」。

★ 接口真相（2026-11-23 实测，别按 OpenAI /audio/speech 猜）：
  - 地址：https://openspeech.bytedance.com/api/v3/plan/tts/unidirectional
  - 鉴权：X-Api-Key = 方舟 Agent Plan key（ark-cf…），和 chat 用的是同一个
  - 资源头：X-Api-Resource-Id = seed-tts-2.0
  - 请求体 {"req_params": {text, speaker, audio_params{format,sample_rate}}}
  - **响应是 NDJSON 分块流**，不是一次性 JSON：
      每行 {"code":0,"message":"","data":"<base64 音频分片>"}
      中间可能夹一行带 sentence 的元信息（data=null）
      最后一行 {"code":20000000} 才算结束
    → 必须把所有 data 分片按顺序拼起来才是完整音频。
    **HTTP 200 不等于成功**：code 非 0 或没收到 20000000 就是截断，不能当成功写出。

计费：按字符（每个字符/标点/空格都算），2511 价约 ¥3/万字符。
所以合成前要报字数、让用户知道花多少，别偷偷批量跑。
"""

import base64
import json
import os
import urllib.error
import urllib.request

# Agent Plan 语音走 openspeech，不是 ark 的 chat 域名 —— 这两个是不同服务，
# 只是**共用同一把 key**。写成常量免得以后又有人「顺手」改成 ark 域名。
TTS_URL = "https://openspeech.bytedance.com/api/v3/plan/tts/unidirectional"
RESOURCE_ID = "seed-tts-2.0"

# 官方 2.0 音色（1.0 的 *_moon_* / *_mars_* 不能用在 2.0 上，会报错）
# 只列实测可用的几个常用中文音色，够选就行；要更多去控制台看。
VOICES = [
    {"id": "zh_female_vv_uranus_bigtts", "name": "Vivi 2.0 · 女声", "note": "默认，通用口播"},
    {"id": "zh_male_m191_uranus_bigtts", "name": "云舟 2.0 · 男声", "note": "偏稳重，适合知识讲解"},
    {"id": "zh_female_shuangkuaisisi_uranus_bigtts", "name": "爽快思思 2.0 · 女声", "note": "语速利落，适合快节奏"},
]
DEFAULT_VOICE = VOICES[0]["id"]

# 单次请求上限 4096 字符（官方限制，超了要自己分段）
MAX_CHARS_PER_REQ = 4000


class TTSError(RuntimeError):
    pass


def _key() -> str:
    """复用大模型那把 key。优先渠道文件，其次老 ark.key。"""
    try:
        import channels as CH
        k = CH.read_key("ark-plan")
        if k:
            return k
    except Exception:
        pass
    p = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                     "config", "ark.key")
    if os.path.exists(p):
        return open(p, encoding="utf-8").read().strip()
    return ""


def _split_text(text: str, limit: int = MAX_CHARS_PER_REQ):
    """按标点切成不超过上限的段。不切在字中间，免得语义断裂听着怪。"""
    text = (text or "").strip()
    if not text:
        return []
    if len(text) <= limit:
        return [text]
    out, cur = [], ""
    for ch in text:
        cur += ch
        if len(cur) >= limit or (len(cur) >= limit - 80 and ch in "。！？；\n"):
            out.append(cur.strip())
            cur = ""
    if cur.strip():
        out.append(cur.strip())
    return out


def synth(text: str, out_path: str, voice: str = "", speed: float = 1.0,
          sample_rate: int = 24000) -> dict:
    """把一段文本合成一个音频文件。返回 {ok, path, chars, bytes, segs}。

    分段合成后按顺序拼接（用 ffmpeg concat，无损，不重编码）。
    """
    pieces = _split_text(text)
    if not pieces:
        raise TTSError("没有可合成的文本")

    key = _key()
    if not key:
        raise TTSError("没有 key：先在「设置」里配好方舟 Agent Plan 的 key（和大模型同一把）")

    voice = voice or DEFAULT_VOICE
    tmp_dir = os.path.dirname(os.path.abspath(out_path))
    os.makedirs(tmp_dir, exist_ok=True)

    part_files, total_bytes = [], 0
    for i, piece in enumerate(pieces):
        part = os.path.join(tmp_dir, f"_tts_part_{i:02d}.mp3")
        n = _synth_one(piece, part, key, voice, speed, sample_rate)
        total_bytes += n
        part_files.append(part)

    if len(part_files) == 1:
        os.replace(part_files[0], out_path)
    else:
        _concat(part_files, out_path)
        for p in part_files:
            try:
                os.remove(p)
            except Exception:
                pass

    return {"ok": True, "path": out_path, "chars": len("".join(pieces)),
            "bytes": total_bytes, "segs": len(pieces), "voice": voice}


def _synth_one(text: str, out_path: str, key: str, voice: str,
               speed: float, sample_rate: int) -> int:
    """合成单段。严格校验 NDJSON 的结束码，不许把截断当成功。"""
    body = {
        "req_params": {
            "text": text,
            "speaker": voice,
            "audio_params": {
                "format": "mp3",
                "sample_rate": int(sample_rate),
                # speed 官方范围 0.5~2.0，越界会被拒，这里夹一下
                "speech_rate": max(0.5, min(2.0, float(speed))),
            },
        }
    }
    req = urllib.request.Request(
        TTS_URL, data=json.dumps(body, ensure_ascii=False).encode("utf-8"),
        headers={
            "X-Api-Key": key,
            "X-Api-Resource-Id": RESOURCE_ID,
            "Content-Type": "application/json",
        }, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=120) as r:
            raw = r.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        detail = e.read()[:300].decode("utf-8", "replace")
        raise TTSError(f"TTS HTTP {e.code}：{_hint(e.code)} {detail}")
    except Exception as e:
        raise TTSError(f"TTS 请求失败：{e}")

    chunks, ended = [], False
    for line in raw.split("\n"):
        line = line.strip()
        if not line:
            continue
        try:
            d = json.loads(line)
        except Exception:
            continue
        code = d.get("code")
        if code == 20000000:          # 结束码，唯一可信的「成功」信号
            ended = True
            break
        if code not in (0, None):
            raise TTSError(f"TTS 业务错误 code={code}：{d.get('message')}")
        data = d.get("data")
        if isinstance(data, str) and data:
            chunks.append(data)

    if not chunks:
        raise TTSError("TTS 没返回音频（可能是文本为空或被风控）")
    if not ended:
        # 截断：宁可报错让用户重跑，也不要写一个半截音频进成片
        raise TTSError("TTS 音频流被截断（没收到结束码 20000000），请重试")

    audio = b"".join(base64.b64decode(c) for c in chunks)
    with open(out_path, "wb") as f:
        f.write(audio)
    return len(audio)


def _concat(parts, out_path):
    import subprocess
    listfile = out_path + "._list.txt"
    with open(listfile, "w", encoding="utf-8") as f:
        for p in parts:
            f.write("file '%s'\n" % os.path.abspath(p).replace("\\", "/"))
    r = subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "concat", "-safe", "0",
                        "-i", listfile, "-c", "copy", out_path],
                       capture_output=True, text=True)
    try:
        os.remove(listfile)
    except Exception:
        pass
    if r.returncode != 0:
        raise TTSError("TTS 分段拼接失败：" + r.stderr[-400:])


def _hint(code: int) -> str:
    return {
        401: "key 不对或没开通语音服务",
        403: "这个 key 没有语音权限（去方舟控制台开通 seed-tts-2.0）",
        429: "并发或额度超限",
        404: "资源 ID 或地址不对",
    }.get(code, "看返回详情")


def cost_estimate(chars: int) -> str:
    """按 ¥3/万字符估算，让用户知道这一版配音大概多少钱。"""
    yuan = chars / 10000.0 * 3.0
    return f"约 {chars} 字 → 约 ¥{yuan:.2f}"


# ── CLI：python -m ai.tts "文本" out.mp3 ──
if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser(description="豆包语音合成自测")
    ap.add_argument("text")
    ap.add_argument("out", nargs="?", default="_t/ttstest/cli.mp3")
    ap.add_argument("--voice", default=DEFAULT_VOICE)
    a = ap.parse_args()
    print(cost_estimate(len(a.text)))
    r = synth(a.text, a.out, voice=a.voice)
    print(json.dumps(r, ensure_ascii=False, indent=1))
