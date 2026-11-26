"""workbench/skill_gate.py —— 落剪用哪些技能、不用哪些

为什么要有这个文件：
  本机 ~/.workbuddy/skills 里的技能是**跨项目共用**的，里面混着做小程序的、
  做 UI 设计的、逆向工程的。这些对落剪（口播剪辑工作台）毫无用处。
  但**不能删**——用户别的项目还要用。所以做法是「白名单」：
  落剪只认这 15 个相关的，其余一律不显示、不参与流程。

判定原则（三条，任一命中即纳入）：
  1. 吃素材：能把视频/音频/字幕变成文字或结构（转写、采集、解析）
  2. 供选题：能从公众号/热榜拿到选题与文案线索
  3. 保出片：合规扫描、发布、联网基础能力

反过来，命中下面任一条就是「不对口」：
  - 做的是小程序/APP/网页界面（落剪没有界面可做）
  - 做的是逆向/破解/反编译（与剪辑生产无关）
"""
import json
import os

SKILLS_DIR = os.path.join(os.path.expanduser("~"), ".workbuddy", "skills")

# ═══════════════ 纳入：对口落剪 ═══════════════
KEEP = {
    # ── ① 吃素材（对标片 → 文字/画面）──
    "douyin-jiexi": {
        "stage": "listen",
        "why": "发一条抖音分享链接，自动下载 + 口播转写 + 画面拆帧。落剪要的「投喂对标片」这一步它一条命令就能干完，是最关键的一个。",
        "provides": ["视频下载", "口播转写", "关键帧抽取"],
    },
    "douyin-video-fetch": {
        "stage": "listen",
        "why": "按博主主页批量采集作品，建自己的对标样本库。",
        "provides": ["批量采集", "博主主页解析"],
    },
    "douyin-video-transcript": {
        "stage": "listen",
        "why": "抖音口播转文字，带时间戳，直接喂给蒸馏环节写文案规则。",
        "provides": ["语音转文字", "时间戳"],
    },
    "douyin-live-review": {
        "stage": "check",
        "why": "直播话术复盘：逐字稿与后台数据按时间轴对齐，找成交塌在哪一层。落剪「数据复盘」面板的思路来源。",
        "provides": ["话术复盘", "数据对齐"],
    },
    "aipdd-cut-video__skillhub": {
        "stage": "arrange",
        "why": "通用视频剪辑技能包，含文案提取与剪辑编排，可作为编排环节的参考实现。",
        "provides": ["剪辑编排", "文案提取"],
    },
    # ── ② 供选题（公众号/热榜 → 选题与文案）──
    "aiskill-wechat-search-pro": {
        "stage": "think",
        "why": "公众号文章搜索带真实阅读/点赞/在看数据，判断选题热度靠它。",
        "provides": ["选题检索", "真实互动数据"],
    },
    "gzh-hot-article-search": {
        "stage": "think",
        "why": "按关键词搜爆款文章，找对标选题。",
        "provides": ["爆款检索"],
    },
    "wechat-10w-viral": {
        "stage": "think",
        "why": "每日 10 万+ 爆文榜，选题灵感来源。",
        "provides": ["爆文榜单"],
    },
    "wechat-article-search": {
        "stage": "think",
        "why": "公众号文章检索，按关键词返回标题/概要/时间/来源。",
        "provides": ["文章检索"],
    },
    "wechat-search": {
        "stage": "think",
        "why": "公众号热门文章查询，与上一条互为备份。",
        "provides": ["热门查询"],
    },
    # ── ③ 保出片（合规 + 发布 + 联网底座）──
    "wechat-prohibited-word": {
        "stage": "check",
        "why": "违禁词与敏感表述扫描，出片前过一遍，避免限流删文。内建 11 类目 230+ 词条，纯本地不联网。",
        "provides": ["违禁词扫描", "合规替换建议"],
    },
    "wechat-publisher-pro": {
        "stage": "assemble",
        "why": "把成稿一键发到公众号草稿箱，发布环节省手工。",
        "provides": ["草稿箱发布"],
    },
    "agent-browser-workspace": {
        "stage": "think",
        "why": "浏览器自动化采集，抓对标数据、平台榜单这类没有 API 的页面。",
        "provides": ["网页采集", "自动化"],
    },
    "web-access": {
        "stage": "think",
        "why": "统一联网入口（搜索/抓取/登录后操作）。落剪任何要联网的环节都过它。",
        "provides": ["联网搜索", "网页抓取"],
    },
}

# ═══════════════ 排除：与落剪无关 ═══════════════
# 只标不删。用户别的项目还要用这些。
EXCLUDE = {
    "appointment-booking-builder": "生成微信小程序预约系统。落剪是桌面端剪辑工具，没有小程序要写。",
    "miniprogram-from-link": "把链接变成微信小程序。与剪辑生产无关。",
    "premium-ui-design": "UI 界面设计。落剪界面已定稿，不靠它。",
    "unslop": "改造「AI 味」的网页 UI。同上，没有界面要改。",
    "leanrea": "逆向已发布软件。属于安全研究，不是剪辑生产。",
    "reverse-engineer-anything": "逆向原生/托管/固件/浏览器扩展。同上，与剪辑无关。",
}


def scan() -> dict:
    """扫本机技能目录，按白名单分成 keep / exclude / unknown 三类。

    unknown（不在白名单也不在排除表）单独列出来，让用户自己决定——
    不替用户做主，也不假装它就是相关的。
    """
    found = []
    if os.path.isdir(SKILLS_DIR):
        for name in sorted(os.listdir(SKILLS_DIR)):
            if name.startswith("."):
                continue
            fp = os.path.join(SKILLS_DIR, name)
            if os.path.isdir(fp):
                found.append(name)

    keep, exclude, unknown = [], [], []
    for name in found:
        if name in KEEP:
            item = {"id": name, "name": name, "path": os.path.join(SKILLS_DIR, name),
                    "enabled": True, "kind": "user", "relevant": True}
            item.update(KEEP[name])
            # 描述若是空壳就补一句实话
            item.setdefault("desc", "对口落剪 · " + "、".join(KEEP[name]["provides"]))
            keep.append(item)
        elif name in EXCLUDE:
            exclude.append({"id": name, "why": EXCLUDE[name]})
        else:
            unknown.append({"id": name, "path": os.path.join(SKILLS_DIR, name),
                            "note": "不在白名单也不在排除表，需要人判断"})

    return {
        "keep": keep,
        "exclude": exclude,
        "unknown": unknown,
        "dir": SKILLS_DIR,
        "total": len(found),
    }


def relevant_only() -> list:
    """给能力面板用：只返回对口落剪的技能。"""
    return scan()["keep"]


if __name__ == "__main__":
    r = scan()
    print(f"本机 {r['total']} 个技能 → 对口 {len(r['keep'])} / 刻意排除 {len(r['exclude'])} / 待判断 {len(r['unknown'])}")
    print("\n对口落剪（会出现在能力面板）：")
    for x in r["keep"]:
        print(f"  [{x['stage']:8}] {x['id']}")
    print("\n刻意排除（保留文件，落剪不显示）：")
    for x in r["exclude"]:
        print(f"  {x['id']}")
    if r["unknown"]:
        print("\n待你判断：")
        for x in r["unknown"]:
            print(f"  {x['id']}")
