"""ai/asr.py —— 对话语音输入（豆包流式语音识别 2.0 / Agent Plan）

为什么有这个文件：
  2026-11-26 他拍板「对话语音输入直接开发一档」：对话框加录音按钮，
  浏览器 MediaRecorder 录音直传 /api/asr，这里转文字回填输入框。
  选型：火山方舟 Agent Plan 的豆包流式语音识别 2.0 —— 和 TTS、大模型
  共用同一把 key（channels ark-plan / config/ark.key），不新增凭证。

★ 接口真相（2026-11-26 按官方 Agent Plan 文档实抄，别凭记忆改）：
  - 端点：wss://openspeech.bytedance.com/api/v3/plan/sauc/bigmodel_nostream
    （单流·准确率优先；实时出字的双流接口 bigmodel_async 缓做，教程场景用不上）
  - 鉴权头：X-Api-Key（与大模型同一把）+ X-Api-Resource-Id = volc.seedasr.sauc.duration
  - 二进制帧协议（帧体必须带 4 字节 seq，这是它和 TTS 协议最大的差别）：
      full request  = header(4B, flags=POS_SEQUENCE) + seq(4B) + size(4B) + gzip(JSON)
      audio packet  = header(4B, flags=POS_SEQUENCE) + seq(4B) + size(4B) + gzip(音频)
      最后一包 audio: flags=NEG_WITH_SEQUENCE(0b0011) 且 seq 取负
  - header 4 字节：[版本|头长] [类型|flags] [序列化|压缩] [保留0]
      CLIENT_FULL_REQUEST=0b0001  CLIENT_AUDIO_ONLY_REQUEST=0b0010
      JSON=0b0001  GZIP=0b0001
  - 响应解析：flags&0x01 → 前4B是seq；flags&0x02 → is_last；SERVER_ERROR
    (0b1111) 前4B是错误码。文本在 payload_msg["result"]["text"]。
  - 音频要求：wav / 16000Hz / 单声道 / s16le。浏览器给的是 webm/opus，
    服务端用 ffmpeg 管道转，不让前端干这事。

计费：按时长走 Agent Plan 套餐（AFP 抵扣），聊天级几秒一次可忽略，
但也不许拿它批量转长音频——那是 voiceover/录音文件识别的活。
"""

import gzip
import json
import os
import struct
import subprocess
import uuid

from websockets.sync.client import connect

# Agent Plan 的 ASR 走 openspeech sauc 协议，别改成 ark chat 域名（同 TTS 的教训）
ASR_URL = "wss://openspeech.bytedance.com/api/v3/plan/sauc/bigmodel_nostream"
RESOURCE_ID = "volc.seedasr.sauc.duration"

SAMPLE_RATE = 16000          # 协议要求 16k
SEGMENT_BYTES = 64000        # 每包约 2 秒原始 PCM（16k*2B），一口气全发也行，分包只是稳
MAX_SECONDS = 120            # 聊天输入上限 2 分钟，再长该走录音文件识别不是聊天

# ── 协议常量（照官方示例抄，一个位都不许改） ──
V1 = 0b0001
CLIENT_FULL_REQUEST = 0b0001
CLIENT_AUDIO_ONLY_REQUEST = 0b0010
SERVER_FULL_RESPONSE = 0b1001
SERVER_ERROR_RESPONSE = 0b1111
POS_SEQUENCE = 0b0001
NEG_WITH_SEQUENCE = 0b0011
SER_JSON = 0b0001
CMP_GZIP = 0b0001


class ASRError(RuntimeError):
    pass


def _key() -> str:
    """与 TTS 同源：优先渠道文件 ark-plan，其次老 ark.key。"""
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


def _to_wav(raw: bytes) -> bytes:
    """任意浏览器音频（webm/opus、mp3、ogg…）→ 16k 单声道 s16le wav，全程管道不落盘。"""
    r = subprocess.run(
        ["ffmpeg", "-v", "quiet", "-y", "-i", "pipe:0",
         "-acodec", "pcm_s16le", "-ac", "1", "-ar", str(SAMPLE_RATE), "-f", "wav", "pipe:1"],
        input=raw, capture_output=True)
    if r.returncode != 0 or not r.stdout:
        raise ASRError("音频转码失败：" + r.stderr[-300:].decode("utf-8", "replace"))
    return r.stdout


def _wav_seconds(wav: bytes) -> float:
    """按 16k*s16le*1ch 粗算时长，只做上限守门，不求精确。"""
    return max(0.0, (len(wav) - 44) / (SAMPLE_RATE * 2))


def _header(msg_type: int, flags: int) -> bytes:
    return bytes([
        (V1 << 4) | 1,                      # 版本 + header size=1（即 4 字节）
        (msg_type << 4) | flags,
        (SER_JSON << 4) | CMP_GZIP,
        0x00,
    ])


def _full_request(seq: int, audio_desc: dict) -> bytes:
    payload = {
        "user": {"uid": "dycutter_chat"},
        "audio": audio_desc,                 # {"format":"wav","codec":"raw","rate":16000,"bits":16,"channel":1}
        "request": {
            "model_name": "bigmodel",
            "enable_itn": True,              # 数字/金额转阿拉伯形式，聊天指令更要
            "enable_punc": True,
            "enable_ddc": True,              # 顺滑：去掉"呃、就是说"这类口水词
            "show_utterances": True,             # S2 时间线要逐句起止时间（2026-11-30）
            "enable_nonstream": False,
        },
    }
    gz = gzip.compress(json.dumps(payload).encode("utf-8"))
    return (_header(CLIENT_FULL_REQUEST, POS_SEQUENCE)
            + struct.pack(">i", seq) + struct.pack(">I", len(gz)) + gz)


def _audio_packet(seq: int, seg: bytes, is_last: bool) -> bytes:
    gz = gzip.compress(seg)
    flags = NEG_WITH_SEQUENCE if is_last else POS_SEQUENCE
    return (_header(CLIENT_AUDIO_ONLY_REQUEST, flags)
            + struct.pack(">i", -seq if is_last else seq)
            + struct.pack(">I", len(gz)) + gz)


def _parse_response(msg: bytes) -> dict:
    """按官方解析顺序：flags 决定 seq/is_last/event，错误帧多一个 4B code。"""
    hs = msg[0] & 0x0F
    mtype = msg[1] >> 4
    flags = msg[1] & 0x0F
    ser = msg[2] >> 4
    cmp_ = msg[2] & 0x0F
    out = {"is_last": bool(flags & 0x02), "code": 0, "msg": None}
    p = msg[hs * 4:]
    if flags & 0x01:
        p = p[4:]                            # payload_sequence，没用，跳过
    if mtype == SERVER_ERROR_RESPONSE:
        out["code"] = struct.unpack(">i", p[:4])[0]
        p = p[8:]
    elif mtype == SERVER_FULL_RESPONSE:
        p = p[4:]                            # payload_size
    if not p:
        return out
    if cmp_ == CMP_GZIP:
        p = gzip.decompress(p)
    if ser == SER_JSON:
        out["msg"] = json.loads(p.decode("utf-8", "replace"))
    return out


def transcribe(audio: bytes) -> dict:
    """录音字节 → 文字。返回 {ok, text, seconds} 或 {ok, error}。"""
    key = _key()
    if not key:
        return {"ok": False, "error": "没有 key：先在设置里配好方舟 Agent Plan 的 key（和大模型同一把）"}
    if not audio:
        return {"ok": False, "error": "没有收到音频"}

    wav = _to_wav(audio)
    secs = _wav_seconds(wav)
    if secs < 0.4:
        return {"ok": False, "error": "录音太短（不足半秒）"}
    if secs > MAX_SECONDS + 5:
        return {"ok": False, "error": "超过 %d 秒上限，请分几段说" % MAX_SECONDS}

    reqid = str(uuid.uuid4())
    headers = {
        "X-Api-Key": key,
        "X-Api-Resource-Id": RESOURCE_ID,
        "X-Api-Request-Id": reqid,
        "X-Api-Connect-Id": reqid,
        "X-Api-Sequence": "-1",
    }
    audio_desc = {"format": "wav", "codec": "raw",
                  "rate": SAMPLE_RATE, "bits": 16, "channel": 1}

    texts = []
    utt_map = {}  # start_time -> {text,start_time,end_time,...}（流式响应同句重复推，按起点去重）
    try:
        with connect(ASR_URL, additional_headers=headers,
                     open_timeout=15, close_timeout=5, max_size=16 * 1024 * 1024) as ws:
            ws.send(_full_request(1, audio_desc))
            segs = [wav[i:i + SEGMENT_BYTES] for i in range(0, len(wav), SEGMENT_BYTES)]
            # 序号必须接着 full request 的 1 连续递增（实测：从 1 重开会被
            # 服务端拒 45000000 autoAssignedSequence mismatch）
            for i, seg in enumerate(segs):
                ws.send(_audio_packet(i + 2, seg, is_last=(i == len(segs) - 1)))
            while True:
                r = _parse_response(ws.recv(timeout=60))
                if r["code"] != 0:
                    detail = json.dumps(r.get("msg"), ensure_ascii=False)[:300] if r["msg"] else ""
                    raise ASRError("ASR 错误码 %d %s" % (r["code"], detail))
                m = r.get("msg") or {}
                t = ((m.get("result") or {}).get("text")) or m.get("text") or ""
                if t:
                    texts.append(t)
                for u in ((m.get("result") or {}).get("utterances") or []):
                    if u.get("start_time") is not None:
                        utt_map[u["start_time"]] = u
                if r["is_last"]:
                    break
    except ASRError:
        raise
    except Exception as e:
        raise ASRError("ASR 连接失败：%s" % e)

    text = "".join(texts).strip()
    if not text:
        return {"ok": False, "error": "没识别出内容（可能全是静音）", "seconds": round(secs, 1)}
    utts = [{"text": u.get("text", ""),
             "t0": round(u["start_time"] / 1000.0, 3),
             "t1": round(u["end_time"] / 1000.0, 3) if u.get("end_time") is not None else None}
            for u in sorted(utt_map.values(), key=lambda x: x["start_time"])]
    return {"ok": True, "text": text, "seconds": round(secs, 1), "utterances": utts}


# ── CLI 自测：python -m ai.asr 录音文件 ──
# 最实用的测法是 TTS↔ASR 对打：python -m ai.asr --echo 一句话
if __name__ == "__main__":
    import argparse
    import sys
    ap = argparse.ArgumentParser(description="豆包语音识别自测")
    ap.add_argument("audio", nargs="?", help="音频文件路径（任意格式）")
    ap.add_argument("--echo", help="先用 TTS 合成这句话再识别回来（端到端对打）")
    a = ap.parse_args()
    if a.echo:
        sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        from ai import tts as T
        tmp = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "_t", "asr_echo.mp3")
        r = T.synth(a.echo, tmp)
        print("TTS ok:", r["path"], r["bytes"], "bytes")
        audio = open(tmp, "rb").read()
    elif a.audio:
        audio = open(a.audio, "rb").read()
    else:
        ap.error("给一个音频文件，或 --echo 一句话做端到端对打")
    print(json.dumps(transcribe(audio), ensure_ascii=False, indent=1))
