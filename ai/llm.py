"""ai/llm.py —— 大模型接入层（总调度和执行共用）

三条路，同一接口：
    ark        任意 OpenAI 兼容渠道（7 家：方舟标准/方舟AgentPlan/百炼/混元/
               智谱/Kimi/DeepSeek），base_url 由 workbench/channels.py 决定
    arkcli     arkcli +chat（需要交互式登录 + Agent Plan 协议签署）
    codebuddy  codebuddy -p（需要 /login 登录）

★ 实测坑（2026-11-23）：
  1. arkcli +chat 报 `plan_agreement_identity_required` —— 只凭 API key 无法验证
     Agent Plan 个人版的协议签署状态，必须交互式登录一次。
  2. codebuddy -p 报 `Authentication required` —— 要 /login。
  3. 方舟两套 key 不通用：`ark-cf` 开头是 Agent Plan 专用 key，只能调
     `/api/plan/v3`；普通 key 只能调 `/api/v3`。混用两向都会 AuthenticationError。
     渠道切换由 workbench/channels.py 统一管，key 按渠道分文件存 config/keys/<id>.key。

所以：provider=ark 是唯一能后台自动跑的。另两个只能在本机已登录的会话里用。
"""
import json
import os
import subprocess
import urllib.request

DEFAULT_ARK = "https://ark.cn-beijing.volces.com/api/plan/v3/chat/completions"
# ↑ 注意是 /api/plan/v3。实测（2026-11-23）：Agent Plan 的 key 调 /api/v3 会
#   AuthenticationError，只有 /api/plan/v3 通。响应里还带 reasoning_content（思维链）。
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


class LLMError(RuntimeError):
    pass


def _resolve(p: str) -> str:
    """相对路径按 dycutter/ 根解析。config 里写 file:config/ark.key 才不会依赖 cwd。"""
    return p if os.path.isabs(p) else os.path.join(ROOT, p)


def _key_of(ref: str) -> str:
    """密钥只从环境变量或外部文件读，绝不写进 config。

    支持两种渠道式引用：
      channel:<id>   按渠道读 config/keys/<id>.key（7 个渠道分文件存，切渠道不丢）
      file:<path>    老方式，单文件（兼容 config/ark.key）
    """
    if not ref:
        raise LLMError("没有配置 key_ref")
    if ref.startswith("channel:"):
        cid = ref[8:]
        try:
            import sys
            sys.path.insert(0, os.path.join(ROOT, "workbench"))
            import channels as CH
        except Exception as e:
            raise LLMError(f"渠道模块加载失败：{e}")
        k = CH.read_key(cid)
        if not k and cid in ("ark", "ark-plan"):
            legacy = os.path.join(ROOT, "config", "ark.key")
            if os.path.exists(legacy):
                k = open(legacy, encoding="utf-8").read().strip()
        if not k:
            raise LLMError(f"渠道 {cid} 还没存 key（去「模型·Key」粘一下）")
        return k
    if ref.startswith("env:"):
        v = os.environ.get(ref[4:])
        if not v:
            raise LLMError(f"环境变量 {ref[4:]} 为空")
        return v
    if ref.startswith("file:"):
        p = _resolve(ref[5:])
        raw = open(p, encoding="utf-8").read().strip()
        # 两种都支持：裸 key 文件（一行字符串），或 JSON 里带 api_key 字段
        if not raw.startswith("{"):
            return raw
        d = json.loads(raw)
        for k in ("api_key", "apiKey", "key"):
            if d.get(k):
                return d[k]
        raise LLMError(f"{p} 里找不到 api_key 字段")
    return ref


class LLM:
    def __init__(self, cfg: dict):
        self.cfg = cfg or {}

    # ── 统一入口 ──
    def chat(self, messages, tools=None, json_mode=False, temperature=None):
        p = (self.cfg.get("provider") or "ark").lower()
        if p == "ark":
            return self._ark(messages, tools, json_mode, temperature)
        if p == "arkcli":
            return self._arkcli(messages)
        if p == "codebuddy":
            return self._codebuddy(messages, json_mode)
        raise LLMError(f"未知 provider: {p}")

    # ── 火山方舟 HTTP（唯一可后台自动跑的） ──
    def _ark(self, messages, tools, json_mode, temperature):
        body = {
            "model": self.cfg["model"],
            "messages": messages,
            "temperature": temperature if temperature is not None
                           else self.cfg.get("temperature", 0.5),
            # 不传 max_tokens 时方舟默认约 4K，推理模型的 reasoning 会吃掉
            # 大半预算，HTML/长文写到一半被截断（2026-11-25 渲染闭环实测：
            # comp.html 连续 3 次 1.1KB 截断）。给足上限，只封顶不强制用满。
            "max_tokens": self.cfg.get("max_tokens", 16384),
        }
        if json_mode:
            body["response_format"] = {"type": "json_object"}
        # 联网搜索（2026-11-27 实测：Agent Plan 的 /api/plan/v3 通，
        # 模型自行判断搜什么；标准渠道 /api/v3 同样支持）。
        if self.cfg.get("web_search"):
            body["web_search_options"] = self.cfg.get("web_search_options") or {}
        # 推理预算：glm-5.3 这类模型对「照单改」会一路思考到底，
        # 实测一次 4.9 万字思考把正文挤成空（2026-11-25）。thinking 封顶
        # 说明（2026-11-27 实测修正）：budget_tokens 对 glm-5.3 有效，
        # 但 deepseek-v4.1-flash 会无视 budget 照烧 max_tokens——对它要
        # 用 {"type":"disabled"} 整关（实测 6s 出码 vs 烧穿 170s）。
        if self.cfg.get("thinking"):
            body["thinking"] = self.cfg["thinking"]
        if tools:
            body["tools"] = tools
            body["tool_choice"] = self.cfg.get("tool_choice", "auto")
        req = urllib.request.Request(
            self.cfg.get("endpoint") or DEFAULT_ARK,
            data=json.dumps(body, ensure_ascii=False).encode("utf-8"),
            headers={"Content-Type": "application/json",
                     "Authorization": "Bearer " + _key_of(self.cfg.get("key_ref", ""))},
        )
        try:
            import time as _t
            _t0 = _t.time()
            with urllib.request.urlopen(req, timeout=self.cfg.get("timeout", 180)) as r:
                d = json.loads(r.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            raise LLMError(f"HTTP {e.code}: {e.read().decode('utf-8', 'ignore')[:400]}")
        except Exception as e:
            # 2026-11-26 补：超时/断连原来是裸 socket.timeout("timed out")，
            # 上层只看到一句 timed out，看不出烧了多少秒、配了多少秒。
            # 把真实耗时和配置值写进报错，总调度和日志都能直接定位。
            import time as _t
            _used = _t.time() - _t0
            raise LLMError(
                f"{type(e).__name__}: {e}（本次请求烧了 {_used:.0f}s，"
                f"配置 timeout={self.cfg.get('timeout', 180)}s —— 思考型模型长输出"
                f"经常撞这条，调大环节 timeout 或加 thinking.budget_tokens）")
        msg = (d.get("choices") or [{}])[0].get("message") or {}
        text = msg.get("content") or ""
        # 2026-11-26 实锤的坑：思考模型（glm-5.3）不封顶时，reasoning 把
        # max_tokens 全烧光 → finish_reason=length 且 content 为空。
        # 上层只看到 "JSONDecodeError: line 1 column 1"，完全看不出真因
        # （两次编排失败都栽这）。在这层就把话说明白。
        if not text and not msg.get("tool_calls"):
            fin = (d.get("choices") or [{}])[0].get("finish_reason")
            ru = (d.get("usage") or {}).get("completion_tokens_details") or {}
            if fin == "length":
                raise LLMError(
                    f"模型思考把 max_tokens 烧满了（reasoning {ru.get('reasoning_tokens', '?')} tokens），正文为空。"
                    "给该环节配 thinking.budget_tokens 封顶或加大 max_tokens。")
        return {"text": text,
                "reasoning": msg.get("reasoning_content") or "",
                "tool_calls": msg.get("tool_calls") or [],
                "usage": d.get("usage") or {},
                "raw": d}

    # ── arkcli（需已登录） ──
    def _arkcli(self, messages):
        prompt = "\n\n".join(m.get("content", "") for m in messages if m.get("role") != "system")
        r = subprocess.run(["arkcli", "+chat", "--model", self.cfg["model"], prompt],
                           capture_output=True, text=True, timeout=self.cfg.get("timeout", 240))
        if r.returncode != 0:
            raise LLMError("arkcli 失败：" + (r.stderr or r.stdout)[-400:])
        return {"text": r.stdout.strip(), "tool_calls": [], "raw": r.stdout}

    # ── codebuddy（需已登录） ──
    def _codebuddy(self, messages, json_mode):
        prompt = "\n\n".join(m.get("content", "") for m in messages)
        if json_mode:
            prompt += "\n\n只输出 JSON，不要任何解释、不要 markdown 代码块。"
        cmd = ["codebuddy", "-p", prompt, "--output-format", "json"]
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=self.cfg.get("timeout", 300))
        if r.returncode != 0:
            raise LLMError("codebuddy 失败：" + (r.stderr or r.stdout)[-400:])
        out = r.stdout.strip()
        try:
            d = json.loads(out)
            txt = d.get("result") or d.get("response") or d.get("text") or out
        except Exception:
            txt = out
        return {"text": txt, "tool_calls": [], "raw": r.stdout}


def load_config(path: str = None) -> dict:
    path = _resolve(path) if path else os.path.join(ROOT, "config", "ai.json")
    if not os.path.exists(path):
        raise LLMError(f"配置文件不存在：{path}")
    return json.load(open(path, encoding="utf-8"))


# 六个环节。每个环节用户可以单独换模型，互不影响。
STAGES = ("dispatch", "script", "storyboard", "distill", "reverse", "arrange",
          "render", "music", "cover")

# ★ 硬规矩：没有图片输入能力的模型，绝不能配到吃图的环节。
#
# 关键区分（用户纠正，2026-11-23）：**不能按 "glm-" 前缀一刀切**。
#   glm-5.3        ✗ 纯文本，一遇图整个请求报错
#   glm-5.3-flash  ✓ **多模态，能读图**
# 所以按「具体型号」判定，不用前缀通配，否则会把 flash 误伤。
# 新模型要加进来时，确认它到底能不能读图再写，别按厂商猜。
NO_VISION_MODELS = (
    "glm-5.3",          # 注意：精确匹配这一条，不含 -flash
    "glm-4",
    "deepseek-v4-flash",  # 这几个是纯文本对话模型
)
# 反过来，明确有视觉能力的（白名单，优先于黑名单判断）
VISION_OK_MODELS = (
    "glm-5.3-flash",     # 多模态，能吃图
    "glm-4v",
    "doubao-seed-2-1-pro", "doubao-seed-evolving", "doubao-seed-2-1-lite",
    "qwen-vl-plus", "qwen-vl-max", "qwen3-vl",
    "hunyuan-vision", "kimi-k3.1-pro",
)

VISION_STAGES = ("dispatch", "reverse")   # 这两步必须看图


def check_vision(role: str, model: str) -> str:
    """返回空串表示通过；返回非空表示错误原因。

    判定顺序：白名单优先（明确能读图的直接放行），再查黑名单。
    这样 glm-5.3-flash 不会被 "glm-5.3" 这条误伤。
    """
    if role not in VISION_STAGES:
        return ""
    m = (model or "").lower().strip()
    if not m:
        return f"环节 {role} 必须能读图，但模型是空的。"
    # 白名单优先
    for ok in VISION_OK_MODELS:
        if m == ok.lower():
            return ""
    # 黑名单：精确匹配 + 允许带日期/版本后缀（如 glm-5.3-260915）
    for bad in NO_VISION_MODELS:
        b = bad.lower()
        if m == b or m.startswith(b + "-") or m.startswith(b + "."):
            # 但如果是 glm-5.3-flash 这种已知多模态，前面白名单已经放行了
            return (f"环节 {role} 必须能读图，但配的是 {model}。"
                    f"该型号没有图片输入能力，带图请求会直接报错。"
                    f"请换成多模态模型（如 doubao-seed-2-1-pro / glm-5.3-flash / qwen-vl 系列）。")
    return ""


def check_channel_model(channel_id: str, model: str) -> str:
    """校验：这个渠道到底有没有这个模型。

    ★ 注意（2026-11-23 用户指出后修正）：**这条只警告，不拦死**。
      原因：channels.py 里的 models 清单是人写的，随时可能不全。
      实测方舟 Agent Plan 套餐里**有豆包、DeepSeek、GLM、Kimi 四家**，
      我最初只抄了豆包 4 个，导致 glm-5.3 被误判为「该渠道不支持」。
      用不完整的清单去拦人，比不拦更糟 —— 会把能用的配置挡在门外。
      所以这里降级成「提示」，真正不行的时候 API 自己会返回 404/模型不存在。
    """
    try:
        import sys
        sys.path.insert(0, os.path.join(ROOT, "workbench"))
        import channels as CH
    except Exception:
        return ""
    c = CH.BY_ID.get(channel_id or "")
    if not c:
        return ""
    ms = [x.lower() for x in (c.get("models") or [])]
    if not ms:
        return ""
    m = (model or "").lower().strip()
    if m in ms:
        return ""
    for ok in ms:
        if m.startswith(ok):
            return ""
    # 只返回提示语，由调用方决定是警告还是忽略；**不抛异常**
    return (f"提示：渠道「{c['name']}」的模型清单里没有 {model}。"
            f"如果这个渠道实际支持它（清单可能不全），照常用即可；"
            f"若调用报 404/模型不存在，再换模型或切渠道。")


def get(role: str = "dispatch", path: str = None, preset: str = None) -> LLM:
    """role: dispatch 总调度 / script 文案生成 / distill 文案蒸馏 /
             reverse 视觉反拆 / arrange 代码剪辑 / render 代码生视频
    preset: quality 或 budget，覆盖各环节模型。

    渠道解析优先级：环节自己写了 channel > config 全局 channel > endpoint 反查。
    """
    cfg = load_config(path)
    st = dict((cfg.get("stages") or {}).get(role) or {})
    if not st:
        raise LLMError(f"config 里没有这个环节：{role}（可选 {STAGES}）")
    if preset:
        pm = (cfg.get("presets") or {}).get(preset) or {}
        if pm.get(role):
            st["model"] = pm[role]

    # ── 解析渠道：决定 endpoint 和 key_ref ──
    ch_id, ch_ep, ch_ref = "", None, None
    try:
        import sys
        sys.path.insert(0, os.path.join(ROOT, "workbench"))
        import channels as CH
        ch_id = st.get("channel") or CH.current_id(cfg)
        c = CH.BY_ID.get(ch_id)
        if c:
            ch_ep = c["endpoint"]
            ch_ref = "channel:" + ch_id
    except Exception:
        pass   # 渠道模块不可用时退回老逻辑，不让整个调用挂掉

    # 2026-11-26 修：原来 merged 是白名单硬挑，环节配置里的 thinking /
    # max_tokens 等键全被丢掉 —— 配了思考封顶也永远不生效（编排两次
    # 空响应的帮凶）。现在整份环节配置带过来，再覆盖计算出来的连接字段。
    merged = dict(st)
    merged.update({
        "provider": st.get("provider", "ark"),
        # ★ 优先级：环节自己 > 全局（用户手改过就在这） > 渠道出厂值。
        #   原先 ch_ep 排在 cfg 前面，导致界面上改地址「看着没反应」—— 渠道表写死的那条
        #   永远压住用户填的那条。用户明确要求地址可改，所以顺序必须是这个。
        "endpoint": st.get("endpoint") or cfg.get("endpoint") or ch_ep,
        "model": st["model"],
        "key_ref": st.get("key_ref") or ch_ref or cfg.get("key_ref"),
        "temperature": st.get("temperature", 0.5),
        "timeout": st.get("timeout") or cfg.get("timeout", 300),
        "channel": ch_id,
    })
    # 硬校验：吃图的环节不许配没有视觉能力的模型（配错立刻报，不等跑到一半）
    err = check_vision(role, merged["model"])
    if err:
        raise LLMError(err)
    # 渠道模型清单只做提示，不拦（清单可能不全，见 check_channel_model 注释）
    warn = check_channel_model(merged.get("channel") or "", merged["model"])
    if warn:
        merged["model_warning"] = warn
    return LLM(merged)


def set_model(role: str, model: str, path: str = None) -> dict:
    """改某个环节用的模型，写回 config。工作台的模型选择下拉框调这个。"""
    path = _resolve(path) if path else os.path.join(ROOT, "config", "ai.json")
    cfg = json.load(open(path, encoding="utf-8"))
    if role not in (cfg.get("stages") or {}):
        raise LLMError(f"没有这个环节：{role}")
    cfg["stages"][role]["model"] = model
    with open(path, "w", encoding="utf-8") as f:
        json.dump(cfg, f, ensure_ascii=False, indent=2)
    return cfg["stages"][role]


def stage_table(path: str = None) -> list:
    """给工作台渲染「环节 → 模型」配置表用。"""
    cfg = load_config(path)
    out = []
    for k, v in (cfg.get("stages") or {}).items():
        out.append({"stage": k, "label": v.get("label", k), "model": v.get("model"),
                    "why": v.get("why", ""), "alt": v.get("alt", [])})
    return out


if __name__ == "__main__":
    import sys
    role = sys.argv[1] if len(sys.argv) > 1 and sys.argv[1] in STAGES else "dispatch"
    prompt = sys.argv[2] if len(sys.argv) > 2 else "只回答两个字：收到"
    llm = get(role)
    r = llm.chat([{"role": "user", "content": prompt}])
    print(f"[{role} / {llm.cfg['model']}]")
    print("回答:", r["text"])
    if r.get("reasoning"):
        print("思维链:", r["reasoning"][:120].replace("\n", " "))
    print("用量:", r.get("usage"))
