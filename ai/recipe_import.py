# -*- coding: utf-8 -*-
"""ai/recipe_import.py — 开源配方库移植适配器（S4，2026-11-30 拍板口径）

拍板（逐字原文见 01_原始语料/快速变现方式/2026-11-30_视频配方全量移植_逐字原文.md）：
- video-shotcraft **全量移植**（含 camera/UI 截图运镜类——产品介绍/宣传片是正式赛道）；
- **直接复制不重写**：成熟卡本身通用，参数照抄可用；配方=指导 AI 不是限制 AI；
- 适配器只做格式适配，不伤卡内容。

适配内容（video-shotcraft 卡与我们 S3 store 同构，只差元数据）：
  1. 类目映射：原 10 类 → 我们的目录类（motion/transition/camera），
     原 类别 写进 frontmatter 保留检索粒度（如 motion·typography）；
  2. 元数据注入：状态=formal（成熟库直接复制）、证据来源=benchmark·video-shotcraft；
  3. demos 参考实现源码随卡迁移（阶段 4 worker 要读源码），
     卡内 demos/ 路径改写为 recipes/demos/；
  4. ATTRIBUTION/LICENSE 随迁（Apache-2.0 署名要求）。

用法：
  python -m ai.recipe_import --dry-run          # 预览：计数+第一张卡转换样例
  python -m ai.recipe_import --run              # 正式移植 + 重建索引
"""
import json
import os
import re
import sys
import datetime

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(ROOT, "..", "_research", "video-shotcraft")
SRC_SHOTS = os.path.join(SRC, "references", "shots")
SRC_DEMOS = os.path.join(SRC, "demos")
DST = os.path.join(ROOT, "workbench", "recipes")

# 原 10 类 → (我们的类, 保留的子类标签)。原语义一个不丢：目录类管消费口径，原类进检索文本。
CLASS_MAP = {
    "typography":  ("motion", "typography"),
    "data":        ("motion", "data"),
    "rhythm":      ("motion", "rhythm"),
    "effects":     ("motion", "effects"),
    "interaction": ("motion", "interaction"),
    "ui-entrance": ("motion", "ui"),
    "opening":     ("motion", "opening"),
    "outro":       ("motion", "outro"),
    "transition":  ("transition", "transition"),
    "camera":      ("camera", "camera"),
}


def _parse_fm(text):
    """原卡 frontmatter（name/一句话/适用/时长/能量/标签 可选）+ 正文。"""
    m = re.match(r"^---\s*\n(.*?)\n---\s*\n?(.*)$", text, re.S)
    if not m:
        return None, None
    fm = {}
    for line in m.group(1).splitlines():
        if ":" in line:
            k, _, v = line.partition(":")
            fm[k.strip()] = v.strip()
    return fm, m.group(2)


def convert_card(src_path, orig_class):
    """单卡适配：元数据注入 + demos 路径改写。返回 (卡文件名, 新文本, name)。"""
    with open(src_path, encoding="utf-8") as f:
        text = f.read()
    fm, body = _parse_fm(text)
    if not fm or not fm.get("name"):
        return None
    name = fm["name"]
    dst_cls, sub = CLASS_MAP[orig_class]
    orig_label = fm.pop("标签", None)  # 原库跨类标签（如 opening 卡标 typography），保留不丢
    tags = [sub] + ([orig_label] if orig_label else [])
    # demos 路径改写：卡内 "demos/<类>/<名>/" → "recipes/demos/<类>/<名>/"
    body = body.replace("demos/", "recipes/demos/")
    out_fm = [
        "---",
        f"name: {name}",
        f"类别: {dst_cls}·{sub}",
        f"一句话: {fm.get('一句话', '')}",
        f"适用: {fm.get('适用', '')}",
        f"时长: {fm.get('时长', '')}",
        f"能量: {fm.get('能量', '')}",
        f"标签: {'/'.join(tags)}",
        f"状态: formal",
        f"证据来源: benchmark·video-shotcraft/{orig_class}/{name}",
        f"移植时间: {datetime.datetime.now().isoformat(timespec='seconds')}",
        "---",
    ]
    return name, "\n".join(out_fm) + "\n\n" + body, dst_cls


def _copy_demos(orig_class, name):
    """卡对应的参考实现源码目录随迁（有才拷）。"""
    src = os.path.join(SRC_DEMOS, orig_class, name)
    if not os.path.isdir(src):
        return None
    dst = os.path.join(DST, "demos", orig_class, name)
    import shutil
    shutil.copytree(src, dst, dirs_exist_ok=True)
    return os.path.relpath(dst, ROOT)


def run(dry=True):
    """扫描原库全部卡，适配入库。dry=True 只报告不落盘。"""
    from ai import recipes as R
    report, sample, errors = {}, None, []
    for orig_class in sorted(os.listdir(SRC_SHOTS)):
        d = os.path.join(SRC_SHOTS, orig_class)
        if not os.path.isdir(d):
            continue
        for fn in sorted(os.listdir(d)):
            if not fn.endswith(".md") or fn == "ATTRIBUTION.md":
                continue
            src_path = os.path.join(d, fn)
            res = convert_card(src_path, orig_class)
            if res is None:
                errors.append(f"{orig_class}/{fn}: frontmatter 解析失败")
                continue
            name, text, dst_cls = res
            report[orig_class] = report.get(orig_class, 0) + 1
            if sample is None:
                sample = {"orig": f"{orig_class}/{fn}", "name": name,
                          "dst_cls": dst_cls, "text": text}
            if not dry:
                dst_dir = os.path.join(DST, dst_cls)
                os.makedirs(dst_dir, exist_ok=True)
                with open(os.path.join(dst_dir, name + ".md"), "w",
                          encoding="utf-8") as f:
                    f.write(text)
                _copy_demos(orig_class, name)
    if not dry:
        # Apache-2.0 署名随迁
        import shutil
        for f in ("ATTRIBUTION.md", "LICENSE", "README.md"):
            p = os.path.join(SRC, f)
            if os.path.exists(p):
                vd = os.path.join(DST, "vendor", "video-shotcraft")
                os.makedirs(vd, exist_ok=True)
                shutil.copy(p, vd)
        R.build_index()
    return report, sample, errors


if __name__ == "__main__":
    dry = "--run" not in sys.argv
    report, sample, errors = run(dry)
    total = sum(report.values())
    print(("【DRY-RUN 预览】" if dry else "【正式移植完成】") + f" 共 {total} 张卡")
    for k, v in report.items():
        print(f"  {k}: {v}")
    if errors:
        print("错误:")
        for e in errors:
            print(" ", e)
    if sample:
        print(f"\n—— 样例卡（{sample['orig']} → {sample['dst_cls']}/{sample['name']}.md）前 28 行 ——")
        for line in sample["text"].splitlines()[:28]:
            print(" ", line)
