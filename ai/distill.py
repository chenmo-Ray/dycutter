# -*- coding: utf-8 -*-
"""
ai/distill.py —— 文案蒸馏：从对标视频转写稿里归纳「怎么写才像这种片子」

这一步干什么：
    输入：对标视频的转写稿（几万字，有时带时间戳）
    输出：一份可复用的写作规则（markdown），落到 rules/ 下，并归到一个风格里
    它不生成片子。它只在「投喂新对标片」时跑一次，产出后面反复用。

★ 提示词设计原则（2026-11-23 定的，别改回去）
    不写「第一步想什么、第二步想什么」这种死流程。
    只做三件事：
      1) 把需求说清楚（你是谁、给什么料、要什么结果）
      2) 给输出骨架（固定的 markdown 小节名），让它知道结构长什么样
      3) 明确禁止：不许编造、不许套模板、要引用原文证据
    过程交给模型。写死步骤只会让它遇到新片子不会拐弯。

用法：
    python -m ai.distill --task <任务目录>            # 用任务的 transcript.md
    python -m ai.distill --file <转写稿路径> --name <风格名>
    python -m ai.distill --dir  <对标样本根目录>       # 批量：每个样本目录蒸馏一份规则
"""
import argparse
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

# 两种调用方式都要能用：
#   · 被 server 当模块加载 → 走 `from ai import llm`
#   · `python ai/distill.py` 直接跑 → 只能 `import llm`
# 早先只写了裸 import，结果界面点「蒸馏文案」直接
# ModuleNotFoundError: No module named 'llm'（2026-11-24 用户截图报的）。
try:
    from ai import llm
except ImportError:          # 直接跑脚本时
    import llm


# 输出骨架：只规定结构，不规定思考步骤
OUT_SKELETON = """# 写作规则：{name}

## 一、这个片子靠什么抓人
（3-5 条，每条一句话。说具体的做法，不说「要幽默」「要有共鸣」这种空话。
  每条后面用「证据：」跟一句原文引用。）

## 二、结构骨架
（把片子拆成 4-8 个功能段落，每段写它的作用 + 大约占多大比例。
  格式：`1. 开场钩子（占比约10%）——干什么用的`）

## 三、句子层面的习惯
（句子平均多长、爱不爱反问、爱不爱列数字、爱不爱用第二人称「你」、
  有没有口头禅、有没有固定句式。全部要能从原文举出例子。）

## 四、绝对不做的
（这个片子里明显回避的东西。比如不喊口号、不用感叹号、不堆形容词。）

## 五、可复用的句式模板
（5-8 条，直接能套用的句子骨架，用 {{}} 标出可替换部分。
  例：`很多人以为{{某件事}}，其实是{{真相}}。`）
"""

SYSTEM = """你是一个口播文案的结构分析员。用户给你一份对标视频的转写稿，
你要做的是从里面**归纳出可复用的写作规则**，让别人照着这份规则能写出类似风格的口播稿。

三条铁律：
1. 所有结论必须有原文依据。凡是举不出例子的判断，不要写。
2. 不要写空话。「要抓人」「要有节奏」「要有共鸣」这类词一律不许出现——
   要写就写「每 3 句必出现一个数字」这种能执行的。
3. 不要在稿子外面加你自己的审美偏好。这份规则是给这个风格用的，不是给你用的。

输出格式必须严格照用户给的 markdown 骨架，小节名一个字都不要改。"""


def _read(p):
    with open(p, encoding="utf-8", errors="replace") as f:
        return f.read()


def distill(text, name="未命名风格", style_desc="", llm_obj=None):
    """跑一次蒸馏，返回 markdown 文本。"""
    l = llm_obj or llm.get("distill")
    user = f"""风格名：{name}
{('使用者对这个风格的说明：' + style_desc) if style_desc else ''}

下面是这个风格的对标视频转写稿。请归纳写作规则。

【转写稿开始】
{text}
【转写稿结束】

按这个骨架输出，小节名不许改：

{OUT_SKELETON.format(name=name)}
"""
    r = l.chat([
        {"role": "system", "content": SYSTEM},
        {"role": "user", "content": user},
    ])
    return (r.get("text") or "").strip()


def _slug(name):
    """文件名安全化：中文保留，去掉路径符号。"""
    s = re.sub(r"[\\/:*?\"<>|\s]+", "_", (name or "").strip())
    return (s or "style")[:40]


def save_rule(md, name, out_dir=None):
    """写进 rules/，返回落盘路径。同名自动加后缀，绝不覆盖旧规则。"""
    out_dir = out_dir or os.path.join(
        os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "rules")
    os.makedirs(out_dir, exist_ok=True)
    base = "rule_" + _slug(name)
    fp = os.path.join(out_dir, base + ".md")
    n = 1
    while os.path.exists(fp):
        fp = os.path.join(out_dir, f"{base}_{n}.md")
        n += 1
    with open(fp, "w", encoding="utf-8") as f:
        f.write(md if md.endswith("\n") else md + "\n")
    return fp


def register_style(name, desc, rule_path, source="", mount=True):
    """登记成一个风格。单条蒸馏默认挂载（刚蒸馏完就是要用的）；
    批量不挂（11 条各挂一次，最后只会剩最后一条挂着）。

    ★ 同时必须同步进文案规则库（script_lib）：写稿 AI（tools.write_script）
      只吃 script_lib 里挂载的规则，风格里的 rules 字段**没人读内容**——
      只登记风格等于规则躺在库房里（2026-11-25 补的第二处孤岛）。
    """
    try:
        from workbench import store as S
    except Exception:
        return None
    rel = os.path.relpath(rule_path, os.path.dirname(os.path.dirname(
        os.path.abspath(__file__)))).replace(os.sep, "/")
    it = S.upsert_style("", {
        "name": name, "desc": desc or "（蒸馏产出，未写说明）",
        "source": source or ("蒸馏自 " + os.path.basename(rule_path)),
        "rules": [rel], "codes": [],
    })
    if mount:
        S.toggle_style_mount(it["id"], True)
    try:
        S.upsert_script_rule("", {
            "name": name, "desc": desc or "",
            "rule_file": _read(rule_path),          # 存全文，写稿时直接进 prompt
            "source": source or ("蒸馏自 " + os.path.basename(rule_path)),
            "mounted": bool(mount),
        })
    except Exception as e:
        print(f"  ⚠ script_lib 登记失败（风格库已入库）：{e}")
    return it


def _pick_transcript(sample_dir):
    """样本目录里挑转写稿：优先带时间戳的（结构占比要靠秒数算），
    其次纯文本，最后任务的 transcript.md。返回 (路径, 原因) 或 (None, 原因)。"""
    for fn, why in (("transcript_timestamped.txt", "带时间戳"),
                    ("transcript_plain.txt", "纯文本"),
                    ("transcript.md", "任务稿")):
        fp = os.path.join(sample_dir, fn)
        if os.path.exists(fp) and os.path.getsize(fp) > 200:
            return fp, why
    return None, "没有可用转写稿（或太短）"


def run_batch(root, desc=""):
    """批量蒸馏：root 下每个含转写稿的样本目录各出一份规则。
    返回 [(目录名, 结果或错误)]。"""
    import glob as _g
    dirs = sorted({os.path.dirname(p) for p in
                   _g.glob(os.path.join(root, "*", "*.mp4")) +
                   _g.glob(os.path.join(root, "*", "*.mov"))})
    if not dirs:
        dirs = sorted(p for p in _g.glob(os.path.join(root, "*"))
                      if os.path.isdir(p))
    out = []
    for i, d in enumerate(dirs, 1):
        name = os.path.basename(d.rstrip("\\/"))
        print(f"\n===== [{i}/{len(dirs)}] {name} =====", flush=True)
        src, why = _pick_transcript(d)
        if not src:
            print(f"  跳过：{why}")
            out.append((name, f"跳过：{why}"))
            continue
        try:
            text = _read(src)
            print(f"  源={os.path.basename(src)}（{why}，{len(text)} 字）")
            md = distill(text, name, desc)
            if not md:
                raise RuntimeError("模型返回空内容")
            fp = save_rule(md, name)
            print(f"  规则已写：{fp}")
            register_style(name, desc, fp, f"蒸馏自 {os.path.basename(src)}",
                           mount=False)
            print("  已登记（未挂载）")
            out.append((name, fp))
        except Exception as e:
            print(f"  ✗ 失败：{e}")
            out.append((name, f"失败：{e}"))
    ok = [n for n, r in out if not str(r).startswith(("失败", "跳过"))]
    print(f"\n===== 批量蒸馏完成：成功 {len(ok)}/{len(out)} =====")
    for n, r in out:
        print(f"  {n}: {r}")
    return out


def main():
    ap = argparse.ArgumentParser(description="文案蒸馏：转写稿 → 写作规则")
    ap.add_argument("--task", default="", help="任务目录（自动找 transcript.md）")
    ap.add_argument("--file", default="", help="直接给转写稿文件")
    ap.add_argument("--dir", default="",
                    help="批量模式：每个含转写稿的样本目录各蒸馏一份规则")
    ap.add_argument("--name", default="", help="风格名")
    ap.add_argument("--desc", default="", help="风格一句话说明")
    ap.add_argument("--out", default="", help="规则输出目录（默认 rules/）")
    a = ap.parse_args()

    if a.dir:
        run_batch(a.dir, a.desc)
        return

    if a.file:
        src = a.file
    elif a.task:
        src = ""
        for n in ("transcript.md", "script_input.md", "brief.md"):
            fp = os.path.join(a.task, n)
            if os.path.exists(fp):
                src = fp
                break
        if not src:
            raise SystemExit("任务目录里找不到 transcript.md / script_input.md / brief.md")
    else:
        raise SystemExit("要么给 --file，要么给 --task")

    text = _read(src)
    if len(text) < 200:
        raise SystemExit(f"转写稿太短（{len(text)} 字），蒸馏没有意义")

    name = a.name or os.path.splitext(os.path.basename(src))[0]
    print(f"蒸馏中… 源={src}（{len(text)} 字）风格={name}")
    md = distill(text, name, a.desc)
    if not md:
        raise SystemExit("模型返回空内容")

    fp = save_rule(md, name, a.out or None)
    print(f"规则已写：{fp}")
    st = register_style(name, a.desc, fp, "蒸馏自 " + os.path.basename(src))
    if st:
        print(f"已登记为风格：{st['name']}（{st['id']}）并自动挂载")


if __name__ == "__main__":
    main()
