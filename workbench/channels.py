"""workbench/channels.py —— 模型渠道（7 个）的单一数据源

为什么要这个文件：
  之前 config/ai.json 里写死一个 endpoint + 一个 key 文件（ark.key），
  等于把工作台钉在火山方舟一个渠道上。用户实际会在 7 个渠道之间切换，
  每家的 base_url、key 页面、key 格式、模型名、坑都不一样。

设计原则：
  1. 渠道元数据（endpoint/取 key 地址/模型/坑）全部写死在这张表里，
     用户不需要记，界面上选一下自动填。
  2. key 按渠道分开存 config/keys/<id>.key，切渠道不丢 key。
  3. 七家全部是 OpenAI 兼容的 /chat/completions，所以调用代码只有一份。
     火山方舟 Agent Plan 是例外：必须 /api/plan/v3，且 key 是 ark-cf 开头。

★ 实测坑（2026-11-23，已写进 notes 字段，界面会显示）：
  - 方舟标准 key 调 /api/plan/v3 会 401；Agent Plan key（ark-cf…）调 /api/v3 也会 401。
    两套 key 不通用，这是最容易踩的一脚。
  - 阿里云百炼各地域的 endpoint 与 key 互相不通用，不能跨地域混用。
  - 智谱 key 是「id.secret」两段点号，整串都要，只复制一段必失败。
  - 腾讯混元已逐步迁到 TokenHub，新开通只能在 TokenHub 建 key。
  - DeepSeek 的 /v1 与版本无关，加不加 /v1 都能通。
"""
import json
import os

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
CFG = os.path.join(ROOT, "config")
KEYDIR = os.path.join(CFG, "keys")


# ═══════════════════════════ 七个渠道 ═══════════════════════════
# endpoint 一律写 **完整的 chat/completions 地址**，因为 llm.py 直接 POST 它，
# 不做字符串拼接——少一层拼接就少一处「base url 多写/少写一个斜杠」的故障。
CHANNELS = [
    {
        "id": "ark-plan",
        "name": "火山方舟 · Agent Plan",
        "short": "方舟AgentPlan",
        "group": "字节",
        "endpoint": "https://ark.cn-beijing.volces.com/api/plan/v3/chat/completions",
        "key_page": "https://console.volcengine.com/ark",
        "key_page_label": "方舟控制台 → Agent Plan → API Key",
        "key_format": "ark-cf 开头",
        # ★ 按用户提供的「方式二：配置 model name」截图（2026-11-23 22:01）逐条抄录。
        #   这一张才是**能填进代码的 model name**，共 12 个手动配置项：
        #   doubao-seed-evolving / doubao-seed-2-1-pro / doubao-seed-2-1-lite
        #   doubao-seed-2-0-mini / kimi-k3.1-pro / kimi-k2.8-preview
        #   deepseek-v4.1-flash / deepseek-v4.1-flash-economy / deepseek-v4-flash
        #   deepseek-v4-pro / glm-5.3 / glm-5.3-flash
        #
        # ★★ 重要区分（用户指正）：
        #   `ark-code-latest` **不是模型名字**，它是「自动切换配置模型」的调度标识
        #   （控制台「方式一：在控制台选择」那条路才用）。手动配置必须填上列具体 model name。
        #   所以它不该进 available_models —— 早先我抄进去是错的，已移除。
        "models": [
            "doubao-seed-evolving",
            "doubao-seed-2-1-pro",
            "doubao-seed-2-1-lite",
            "doubao-seed-2-0-mini",
            "kimi-k3.1-pro",
            "kimi-k2.8-preview",
            "deepseek-v4.1-flash",
            "deepseek-v4.1-flash-economy",
            "deepseek-v4-flash",
            "deepseek-v4-pro",
            "glm-5.3",
            "glm-5.3-flash",
        ],
        "notes": [
            "Agent Plan 套餐的 key 是 ark-cf 开头，必须调 /api/plan/v3；调 /api/v3 会 401。",
            "标准推理的 key 反过来也不能调 /api/plan/v3。两套 key 不通用，别混。",
            "套餐内含 豆包 / DeepSeek / GLM / Kimi 四家（控制台「配置 model name」页实测）。",
            "★ Plan key 前缀不一定是 ark-cf：2026-11-25 实测一把 ark- 开头 46 位的 key"
            "调 /api/plan/v3 通、调 /api/v3 401。判定标准以实测为准，别只看前缀。",
            "**ark-code-latest 不是模型名**，它是「自动切换配置模型」的调度标识，只能走控制台「方式一」；"
            "填进代码/API 的 model 字段必须用上面 models 里的具体 name。",
            "GLM-5.3-Flash 控制台标注「当前火爆，如遇卡顿建议切换其他模型」——高峰期别死磕。",
            "Kimi-K3 标注「即将下线」，别新配到它上面。",
            "DeepSeek-V4.1-Flash-Economy 与标准版采用完全相同模型权重，能力与效果一致，纯省钱。",
            "响应里带 reasoning_content（思维链），工作台会单独存，不混进正文。",
        ],
        "vision": True,
    },
    {
        "id": "ark",
        "name": "火山方舟 · 标准推理",
        "short": "方舟标准",
        "group": "字节",
        "endpoint": "https://ark.cn-beijing.volces.com/api/v3/chat/completions",
        "key_page": "https://console.volcengine.com/ark",
        "key_page_label": "方舟控制台 → API Key 管理 → 创建",
        "key_format": "普通 API Key",
        "models": ["doubao-seed-2-1-pro", "doubao-seed-2-1-lite",
                   "doubao-seed-2-0-mini", "doubao-pro-32k"],
        "notes": [
            "按量付费的标准推理 key，走 /api/v3。",
            "model 字段要填 Model ID 或推理接入点 ID（ep-xxxx），不是产品页上的展示名。",
            "若报 404，多半是模型没开通，去「开通管理」点开通。",
        ],
        "vision": True,
    },
    {
        "id": "dashscope",
        "name": "阿里云百炼（通义千问）",
        "short": "百炼",
        "group": "阿里",
        "endpoint": "https://dashscope.aliyuncs.com/compatible-mode/v1/chat/completions",
        "key_page": "https://bailian.console.aliyun.com",
        "key_page_label": "百炼控制台 → 右上 API-KEY → 创建",
        "key_format": "sk- 开头",
        "models": ["qwen-plus", "qwen-max", "qwen3-8b", "qwen-vl-plus", "deepseek-r1"],
        "notes": [
            "华北2（北京）地域用这个 endpoint；其他地域 domain 不同，key 也不能跨地域用。",
            "国际版是 dashscope-intl.aliyuncs.com，与本条不通用。",
            "视觉理解走 qwen-vl-plus / qwen-vl-max，反拆环节要选带 vl 的。",
        ],
        "vision": True,
    },
    {
        "id": "hunyuan",
        "name": "腾讯云 · 混元 TokenHub",
        "short": "混元",
        "group": "腾讯",
        "endpoint": "https://api.hunyuan.cloud.tencent.com/v1/chat/completions",
        "key_page": "https://console.cloud.tencent.com/hunyuan",
        "key_page_label": "腾讯云 TokenHub 控制台 → API Key",
        "key_format": "sk- 开头",
        "models": ["hy4-flash", "hy4", "hunyuan-vision"],
        "notes": [
            "混元已逐步迁到 TokenHub，新开通请到 TokenHub 建 key，老平台的 key 可能不再增发。",
            "接口默认 5 个并发，主子账号共享；并发超了要排队，不是报错。",
            "模型调用名以 TokenHub 模型广场为准，别凭记忆拼。",
        ],
        "vision": True,
    },
    {
        "id": "zhipu",
        "name": "智谱 Z.AI（GLM）",
        "short": "智谱",
        "group": "智谱",
        "endpoint": "https://open.bigmodel.cn/api/paas/v4/chat/completions",
        "key_page": "https://open.bigmodel.cn/usercenter/apikeys",
        "key_page_label": "开放平台 → API Keys → 创建",
        "key_format": "id.secret 两段点号，整串都要",
        "models": ["glm-5.3", "glm-5.3-flash", "glm-4.7-flash", "glm-4v"],
        "notes": [
            "key 是「id.secret」两段点号连接，只复制一段必然鉴权失败。",
            "通用 Key 走 /api/paas/v4；Coding 套餐 Key 走别的端点，混用会报权限错误。",
            "模型名对不上会返回 1211「模型不存在」，大小写和连字符都要一致。",
        ],
        "vision": True,
    },
    {
        "id": "moonshot",
        "name": "月之暗面 Kimi",
        "short": "Kimi",
        "group": "月之暗面",
        "endpoint": "https://api.moonshot.cn/v1/chat/completions",
        "key_page": "https://platform.moonshot.cn/console/api-keys",
        "key_page_label": "Kimi 开放平台 → API Keys → 新建",
        "key_format": "sk- 开头",
        "models": ["kimi-k3.1-pro", "kimi-k3.1-pro-highspeed", "moonshot-v1-8k"],
        "notes": [
            "K3.1 Pro 支持 1M 上下文与原生视觉，长转写稿蒸馏首选这家。",
            "高速版 kimi-k3.1-pro-highspeed 能力相同、速度 2~3 倍，适合批量跑。",
        ],
        "vision": True,
    },
    {
        "id": "deepseek",
        "name": "深度求索 DeepSeek",
        "short": "DeepSeek",
        "group": "深度求索",
        "endpoint": "https://api.deepseek.com/chat/completions",
        "key_page": "https://platform.deepseek.com/api_keys",
        "key_page_label": "开放平台 → API keys → Create new",
        "key_format": "sk- 开头",
        "models": ["deepseek-flash", "deepseek-v4-pro", "deepseek-v4.1-flash"],
        "notes": [
            "加不加 /v1 都能通，/v1 与模型版本无关（官方原文）。",
            "deepseek-chat / deepseek-reasoner 是旧名，新项目请用 deepseek-flash。",
            "余额为 0 时会报 402，看起来像鉴权失败，先查余额。",
        ],
        "vision": True,
    },
]

BY_ID = {c["id"]: c for c in CHANNELS}


# ═══════════════════════════ key 存取 ═══════════════════════════
def key_path(cid: str) -> str:
    return os.path.join(KEYDIR, cid + ".key")


def read_key(cid: str) -> str:
    p = key_path(cid)
    if not os.path.exists(p):
        return ""
    return open(p, encoding="utf-8").read().strip()


def write_key(cid: str, key: str) -> dict:
    """写 key 前备份旧文件。key 只进文件，永不回显内容。"""
    os.makedirs(KEYDIR, exist_ok=True)
    p = key_path(cid)
    if os.path.exists(p):
        old = open(p, encoding="utf-8").read().strip()
        if old:
            with open(p + ".bak", "w", encoding="utf-8") as f:
                f.write(old)
    with open(p, "w", encoding="utf-8") as f:
        f.write(key.strip())
    return {"ok": True, "masked": mask(key)}


def mask(key: str) -> str:
    if not key:
        return ""
    if len(key) <= 8:
        return "•" * len(key)
    return key[:4] + "…" + key[-4:]


# ═══════════════════════════ 当前渠道 ═══════════════════════════
def _read_cfg() -> dict:
    p = os.path.join(CFG, "ai.json")
    if not os.path.exists(p):
        return {}
    try:
        return json.load(open(p, encoding="utf-8"))
    except Exception:
        return {}


def current_id(cfg: dict = None) -> str:
    cfg = cfg if cfg is not None else _read_cfg()
    cid = cfg.get("channel") or ""
    if cid in BY_ID:
        return cid
    # 没写 channel 的老配置：按 endpoint 反查，查不到就落到 ark-plan
    ep = cfg.get("endpoint") or ""
    for c in CHANNELS:
        if ep and ep == c["endpoint"]:
            return c["id"]
    return "ark-plan"


def set_current(cid: str) -> dict:
    """切渠道：只有 endpoint 跟着变，各环节选的模型不动（用户自己再调）。"""
    if cid not in BY_ID:
        raise ValueError("没有这个渠道：" + cid)
    p = os.path.join(CFG, "ai.json")
    cfg = _read_cfg()
    cfg["channel"] = cid
    cfg["endpoint"] = BY_ID[cid]["endpoint"]
    os.makedirs(CFG, exist_ok=True)
    with open(p, "w", encoding="utf-8") as f:
        json.dump(cfg, f, ensure_ascii=False, indent=2)
    return cfg


def norm_endpoint(url: str) -> str:
    """把用户填的地址补成「可以直接 POST」的完整地址。

    ★ 官方文档给的是 base（例：https://ark.cn-beijing.volces.com/api/plan/v3），
      OpenAI SDK 会自动拼 /chat/completions；但本项目是 urllib 直接 POST，
      没人替我们拼，所以这里必须补 —— 少一段就是 404。
    """
    u = (url or "").strip()
    if not u:
        raise ValueError("地址不能为空")
    if not u.lower().startswith(("http://", "https://")):
        raise ValueError("地址要以 http:// 或 https:// 开头")
    u = u.rstrip("/")
    low = u.lower()
    if low.endswith("/chat/completions"):
        return u
    # 只写到 /chat 的，补完就是对的（…/v1/chat → …/v1/chat/completions）
    if low.endswith("/chat"):
        return u + "/completions"
    # 中间已经有 /chat/ 却不在结尾，说明地址写岔了，宁可报错也不猜
    if "/chat/" in low:
        raise ValueError("地址不完整，应以 /chat/completions 结尾")
    return u + "/chat/completions"


def set_endpoint(cid: str, url: str) -> dict:
    """用户手改当前渠道的地址（换地域 / 走代理 / 官方改了域名都用这条）。"""
    if cid not in BY_ID:
        raise ValueError("没有这个渠道：" + cid)
    full = norm_endpoint(url)
    p = os.path.join(CFG, "ai.json")
    cfg = _read_cfg()
    cfg["channel"] = cid
    cfg["endpoint"] = full
    # ★ 环节里若单独写过 endpoint，优先级高于全局；不清掉的话用户改了「看着没反应」
    for st in (cfg.get("stages") or {}).values():
        if isinstance(st, dict):
            st.pop("endpoint", None)
    os.makedirs(CFG, exist_ok=True)
    with open(p, "w", encoding="utf-8") as f:
        json.dump(cfg, f, ensure_ascii=False, indent=2)
    return {"ok": True, "id": cid, "endpoint": full,
            "default": BY_ID[cid]["endpoint"],
            "is_default": full == BY_ID[cid]["endpoint"]}


def endpoint_of(cid: str) -> dict:
    """当前实际生效的地址 + 该渠道的出厂默认值（界面拿来显示/复位）。"""
    cfg = _read_cfg()
    cur = current_id(cfg)
    cid = cid or cur
    dft = (BY_ID.get(cid) or {}).get("endpoint", "")
    eff = cfg.get("endpoint") or dft
    return {"id": cid, "endpoint": eff, "default": dft,
            "is_default": bool(eff and eff == dft)}


def payload() -> dict:
    """给界面渲染渠道选择器 + 每个渠道的 key 状态。"""
    cur = current_id()
    cfg = _read_cfg()
    eff = cfg.get("endpoint") or ""
    out = []
    for c in CHANNELS:
        k = read_key(c["id"])
        item = dict(c)
        item["has_key"] = bool(k)
        item["masked"] = mask(k)
        item["is_current"] = (c["id"] == cur)
        # 卡片上要显示**实际生效**的地址：用户手改过就用改过的，否则用出厂值
        item["default_endpoint"] = c["endpoint"]
        if c["id"] == cur and eff:
            item["endpoint"] = eff
        item["ep_custom"] = bool(c["id"] == cur and eff and eff != c["endpoint"])
        # 老 key 文件（config/ark.key）也算方舟两套里的一条，别让用户以为丢了
        if not k and c["id"] in ("ark", "ark-plan"):
            legacy = os.path.join(CFG, "ark.key")
            if os.path.exists(legacy):
                lk = open(legacy, encoding="utf-8").read().strip()
                if lk:
                    item["has_key"] = True
                    item["masked"] = mask(lk)
                    item["legacy"] = True
        out.append(item)
    return {"current": cur, "channels": out, "keydir": KEYDIR}


# ═══════════════════════════ 连通性测试 ═══════════════════════════
def test(cid: str, model: str = "") -> dict:
    """发一条最短请求，只验证「key + endpoint + 模型名」这三样匹配与否。

    不做任何业务调用、不动 config，测完就丢。
    """
    import urllib.error
    import urllib.request

    c = BY_ID.get(cid)
    if not c:
        return {"ok": False, "error": "没有这个渠道：" + cid}
    key = read_key(cid)
    if not key and cid in ("ark", "ark-plan"):
        legacy = os.path.join(CFG, "ark.key")
        if os.path.exists(legacy):
            key = open(legacy, encoding="utf-8").read().strip()
    if not key:
        return {"ok": False, "error": "这个渠道还没存 key，先粘贴再测"}

    model = (model or (c["models"] or ["x"])[0]).strip()
    # ★ 测的必须是「实际生效」的地址。但 endpoint_of 返回的是**当前渠道**的全局
    #   endpoint——套到别的渠道上会出现「拿 A 渠道的地址测 B 渠道的 key」这种
    #   假阳性（2026-11-25 实锤：全局残留 deepseek 地址导致方舟两渠道全测 401）。
    #   所以：测当前渠道用实际生效地址，测其他渠道一律用出厂地址。
    if cid == current_id():
        ep = endpoint_of(cid)["endpoint"] or c["endpoint"]
    else:
        ep = c["endpoint"]
    body = {
        "model": model,
        "messages": [{"role": "user", "content": "只回答两个字：收到"}],
        "temperature": 0,
        "max_tokens": 16,
    }
    req = urllib.request.Request(
        ep,
        data=json.dumps(body, ensure_ascii=False).encode("utf-8"),
        headers={"Content-Type": "application/json",
                 "Authorization": "Bearer " + key},
    )
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            d = json.loads(r.read().decode("utf-8", "ignore"))
        msg = ((d.get("choices") or [{}])[0].get("message") or {})
        return {"ok": True, "model": model, "endpoint": ep,
                "reply": (msg.get("content") or "")[:80],
                "usage": d.get("usage") or {},
                "reasoning_len": len(msg.get("reasoning_content") or "")}
    except urllib.error.HTTPError as e:
        raw = e.read().decode("utf-8", "ignore")[:400]
        return {"ok": False, "model": model, "endpoint": ep, "status": e.code, "error": raw,
                "hint": _hint(e.code, raw, cid)}
    except Exception as e:
        return {"ok": False, "model": model, "error": str(e)[:200],
                "hint": "连不上：检查网络/代理，或 endpoint 写错。"}


def _hint(code: int, raw: str, cid: str) -> str:
    """把各家五花八门的报错翻成一句人话。这是这个模块最实用的部分。"""
    r = raw.lower()
    if code == 401 or "invalid api key" in r or "authentication" in r:
        if cid in ("ark", "ark-plan"):
            return ("方舟两套 key 不通用：ark-cf 开头的是 Agent Plan key，"
                    "必须选「方舟 Agent Plan」；普通 key 要选「方舟标准推理」。"
                    "先确认渠道选对了，再看 key 是不是过期。")
        if cid == "zhipu":
            return "智谱 key 是「id.secret」两段点号，要整串粘贴，只复制一段必失败。"
        return "key 不对或已失效：去控制台确认 key 完整复制（没有空格换行），或重建一个。"
    if code == 402:
        return "余额不足（DeepSeek 常见）：先充值再调。"
    if code == 404 or "model" in r and ("not exist" in r or "not found" in r):
        return ("模型名对不上：去控制台抄准确的 Model ID。"
                "方舟要用 Model ID 或 ep-xxxx 接入点 ID，不是展示名。")
    if code == 403:
        return "key 没权限：可能套餐/业务空间/地域不匹配（百炼各地域 key 不通用）。"
    if code == 429:
        return "触发限流或并发上限（混元默认 5 并发）：降低频率或等一会儿。"
    if code == 400:
        return "请求被拒：多半是模型名不对或参数不支持，看下面原文。"
    return "看下面原始报错。"


if __name__ == "__main__":
    import sys
    if len(sys.argv) > 1 and sys.argv[1] == "list":
        for c in CHANNELS:
            print(f"{c['id']:12} {c['name']:22} {c['endpoint']}")
    elif len(sys.argv) > 1:
        print(json.dumps(test(sys.argv[1], sys.argv[2] if len(sys.argv) > 2 else ""),
                         ensure_ascii=False, indent=2))
