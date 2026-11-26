# -*- coding: utf-8 -*-
"""
migrate_copy_to_scriptlib.py —— 把零件库里的「文案零件」迁到独立的文案规则库

★ 架构修正（2026-11-23 用户定）：
   蒸馏出的文案规则不属于剪辑风格库。
   它服务「脚本文案生成」，不是「画面怎么剪」。
   两条路线独立迭代：
     · 文案规则库 ← 持续投喂对标视频文案 + 账号数据反馈
     · 剪辑风格库 ← 持续投喂对标视频关键帧 + 反拆

用法：python -m workbench.migrate_copy_to_scriptlib [--force]
"""
import argparse
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from workbench import store as S

# 文案零件 → 文案规则。按赛道归类，留空表示通用
NICHE = {
    "cp_hook_number": "通用",
    "cp_hook_counter": "通用",
    "cp_hook_question": "通用",
    "cp_struct_problem": "通用",
    "cp_rhythm_short": "通用",
    "cp_ending_close": "通用",
}


def main():
    ap = argparse.ArgumentParser(description="文案零件迁到文案规则库")
    ap.add_argument("--force", action="store_true", help="覆盖已有规则")
    a = ap.parse_args()

    parts = S.get_parts()
    copy_parts = [x for x in parts["items"] if x.get("kind") == "copy"]
    if not copy_parts:
        print("零件库里没有文案类零件，无需迁移")
        return

    lib = S.get_script_lib()
    existing = {x.get("id"): x for x in lib["items"]}
    added = skipped = 0

    for p in copy_parts:
        rid = "sr_" + p["id"].replace("cp_", "")
        if rid in existing and not a.force:
            skipped += 1
            continue
        S.upsert_script_rule(rid, {
            "name": p.get("name") or p["id"],
            "niche": NICHE.get(p["id"], "通用"),
            "desc": p.get("desc") or "",
            "rule_file": p.get("code") or "",
            "source": p.get("source") or "",
            "mounted": True,
        })
        added += 1

    # 从零件库里摘掉文案类（它们已经归文案库管了）
    parts["items"] = [x for x in parts["items"] if x.get("kind") != "copy"]
    S.save_parts(parts)

    lib = S.get_script_lib()
    print(f"文案规则库：新增 {added}，跳过 {skipped}，共 {len(lib['items'])} 条")
    print(f"零件库：已移除文案零件，剩 {len(parts['items'])} 个（动效+版式）")


if __name__ == "__main__":
    main()
