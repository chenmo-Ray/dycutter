"""
design/retake.py —— 重说检测（retake detection）

这是「剪口播」真正的主菜，比删静音重要得多。

为什么必须有这一层（本条素材逼出来的实测）：
  1138 秒的保温杯口播，ASR 出 93 段，其中——
    「我儿子这个保温杯…」说了 4 遍
    「只要你的指纹不对，盖子打不开」说了 6 遍
    「指纹识别用的是智能门锁同款」说了 4 遍
    「而且他是这种吸管直引双口」说了 3 遍
    「密封性也是很好的」说了 4 遍
  静音压缩只能把 1138s 砍到 343s，但砍完这 343s 里仍有大量重复。
  观众听到第二遍相同的话就划走了 —— 这是完播率杀手，比画面不精美严重得多。

  真人拍口播的真实过程是：想到一句 → 说 → 觉得不顺 → 再说一遍。
  所以原始素材天然是「同一句的 N 个 take 排在一起」。
  剪辑师做的第一件事，就是从这 N 个 take 里挑最好的那条，其余全丢。

判据设计（三条，按优先级）：
  1) 碎片剔除：极短且不成句的（如单独一个「他」「我儿子」），直接丢。
     这是「说到一半断了重来」的残留，留着只会让人困惑。
  2) 相似聚类：归一化后做字符 bigram Jaccard，相似度 > 阈值且时间相邻 → 同组。
     用 Jaccard 而不是编辑距离，因为口播变体常是「加字/换词」，
     长度差异大，编辑距离会因长度惩罚误判。
  3) 组内择优：选「最接近组内共识」的那条（与其他成员相似度之和最大），
     并偏向**靠后**的 take（真人越说越顺，最后一遍通常最完整）。
     同分时取更长的那条（信息更全）。

产物：
  keep/drop 标记 + 每组的分组信息，落盘成 retake.json 供人工复核。
  绝不静默丢弃 —— 剪错一句比剪不干净更糟，所以要能一眼看清「为什么丢」。
"""

from __future__ import annotations

import re

# ─────────────────────── 参数（都可在调用处覆写） ───────────────────────

SIM_TH = 0.62        # 同组相似度阈值。0.62 是实测值：
                     # 低于它会把「功能A」和「功能B」误并（如"指纹识别"与"密码解锁"）；
                     # 高于它则同一句的轻微变体（多了个"的"）分不到一组。
NEAR_SEC = 90.0      # 时间邻近窗口：超过 90 秒的两句话，即使文本像也不是重说，
                     # 而是「前后呼应」（开头提一次、结尾再提一次），都要留。
MIN_CHARS = 6        # 少于 6 个字视为碎片。实测「他」「我儿子」「而且他是这种」都是断句残留。
FRAG_KEEP_CHARS = 12 # 碎片若含强信息（数字/型号/功效词）则保留

# 强信息词：出现则不许当碎片丢
_STRONG = re.compile(
    r"\d|316|304|秒|小时|度|毫升|ml|cm|指纹|保温|充电|续航|密封|吸管|直饮|小程序|模式|不锈钢"
)

# 归一化：去掉所有标点与空白，繁简高频字统一（ASR 在这条素材里混出了繁体）
_PUNC = re.compile(r"[^\w\u4e00-\u9fff]")
_T2S = str.maketrans(
    "個們來時後裡點說這對開關學給沒麼樣級別應該發現實這麼",
    "个们来时后里点说这对开关学给没么样级别应该发现实这么",
)


def norm(s: str) -> str:
    """归一化：繁转简 + 去标点空白 + 小写。"""
    return _PUNC.sub("", (s or "").translate(_T2S)).lower()


def bigrams(s: str) -> set:
    if len(s) < 2:
        return {s} if s else set()
    return {s[i:i + 2] for i in range(len(s) - 1)}


def sim(a: str, b: str) -> float:
    """字符 bigram Jaccard。对称、对增删词不敏感、无需对齐。"""
    A, B = bigrams(a), bigrams(b)
    if not A or not B:
        return 0.0
    return len(A & B) / len(A | B)


def is_fragment(text: str) -> bool:
    """是否是「说到一半断了」的碎片。"""
    n = len(norm(text))
    if n >= MIN_CHARS:
        return False
    # 短，但含强信息（数字/型号/功效）→ 不是碎片，是「就说了这么一句」
    return not _STRONG.search(text or "")


def _group(beats: list) -> list:
    """把 beat 按「文本相似 + 时间邻近」聚成组。返回组列表，每组是下标列表。"""
    keys = [norm(b.get("text", "")) for b in beats]
    n = len(beats)
    used = [False] * n
    groups = []

    for i in range(n):
        if used[i] or not keys[i]:
            continue
        g = [i]
        used[i] = True
        si = float(beats[i].get("start", 0))
        for j in range(i + 1, n):
            if used[j] or not keys[j]:
                continue
            sj = float(beats[j].get("start", 0))
            if abs(sj - si) > NEAR_SEC:
                continue
            if sim(keys[i], keys[j]) >= SIM_TH:
                g.append(j)
                used[j] = True
        groups.append(sorted(g))
    return groups


def _pick_best(idxs: list, beats: list) -> int:
    """组内择优：共识度最高 + 偏后 + 更长。

    idxs 与 beats 都使用**同一套全局下标**，返回的也是全局下标。
    （早期版本传的是子列表，导致下标映射错位、选错 take，已改掉。）
    """
    keys = {i: norm(beats[i].get("text", "")) for i in idxs}
    best, best_score = idxs[0], -1e9
    t_max = max(float(beats[i].get("start", 0)) for i in idxs) or 1.0
    for i in idxs:
        # 共识度：与其他成员的相似度均值（只有自己一组时按 1 算）
        others = [sim(keys[i], keys[j]) for j in idxs if j != i]
        consensus = sum(others) / len(others) if others else 1.0
        # 偏后：越晚说越顺（经验判据，权重刻意压低，避免压过文本质量）
        lateness = float(beats[i].get("start", 0)) / t_max
        # 长度：信息更全（对数压缩，防止一条长句吃掉所有分）
        length = len(keys[i])
        score = consensus * 3.0 + lateness * 0.35 + min(length, 80) / 80 * 0.5
        if score > best_score:
            best, best_score = i, score
    return best


def detect(beats: list, sim_th: float = SIM_TH, near_sec: float = NEAR_SEC) -> dict:
    """主入口。返回 {beats: [...带 keep/drop/group/reason], stats: {...}}。

    不修改入参；每条 beat 会多出四个字段：
      keep    True/False
      reason  'fragment' | 'retake' | 'dup-exact' | 'ok'
      group   组号（0 起），单条组也有号
      sim_to  被判定为重说时，与组内保留者的相似度
    """
    n = len(beats)
    out = [dict(b) for b in beats]
    for b in out:
        b["keep"] = True
        b["reason"] = "ok"
        b["group"] = -1
        b["sim_to"] = 0.0

    # 1) 碎片剔除
    for b in out:
        if is_fragment(b.get("text", "")) and len(norm(b.get("text", ""))) < MIN_CHARS:
            b["keep"] = False
            b["reason"] = "fragment"

    # 2) 聚类（只对还没被判碎片的）
    alive = [i for i in range(n) if out[i]["keep"]]
    groups_local = _group([out[i] for i in alive])
    groups = [[alive[k] for k in g] for g in groups_local]   # 换成全局下标

    dropped_dup = dropped_retake = 0
    for gi, idxs in enumerate(groups):
        for i in idxs:
            out[i]["group"] = gi
        if len(idxs) == 1:
            continue
        best = _pick_best(idxs, out)   # 全局下标，直接可用

        kb = norm(out[best].get("text", ""))
        for i in idxs:
            if i == best:
                continue
            s = sim(kb, norm(out[i].get("text", "")))
            out[i]["sim_to"] = round(s, 3)
            out[i]["keep"] = False
            # 完全一致 → dup-exact；有差异 → retake（同一个意思的另一遍）
            if s >= 0.97:
                out[i]["reason"] = "dup-exact"
                dropped_dup += 1
            else:
                out[i]["reason"] = "retake"
                dropped_retake += 1

    kept = [b for b in out if b["keep"]]
    return {
        "beats": out,
        "stats": {
            "total": n,
            "keep": len(kept),
            "drop_fragment": sum(1 for b in out if b["reason"] == "fragment"),
            "drop_retake": dropped_retake,
            "drop_dup": dropped_dup,
            "groups_multi": sum(1 for g in groups if len(g) > 1),
            "speech_s_before": round(sum(float(b.get("dur") or 0) for b in beats), 2),
            "speech_s_after": round(sum(float(b.get("dur") or 0) for b in kept), 2),
        },
    }


def apply(beats: list, **kw) -> list:
    """只要保留后的 beats（丢掉被删的），并把时间重新紧排。

    重新紧排是必须的：删掉中间若干 take 后，原时间轴会出现空洞。
    这里按「保留段的原始时长」累加重建，气口由调用方（timescale）统一处理。
    """
    r = detect(beats, **kw)
    kept = [b for b in r["beats"] if b["keep"]]
    t = 0.0
    for b in kept:
        d = float(b.get("dur") or 0)
        b["start"] = round(t, 3)
        t += d
    return kept


if __name__ == "__main__":
    import json
    import sys

    src = sys.argv[1] if len(sys.argv) > 1 else "_t/asr/segments.json"
    sys.path.insert(0, ".")
    from design import beats as B

    bs = B.beats_from_asr(B.load_asr_segments(src))
    r = detect(bs)
    print(json.dumps(r["stats"], ensure_ascii=False, indent=1))
    print()
    for i, b in enumerate(r["beats"]):
        mark = "  " if b["keep"] else "✂ "
        print("%s%3d %7.2f %-10s %s" % (
            mark, i, b["start"], b["reason"], (b.get("text") or "")[:44]))
